#!/usr/bin/env python3
"""classify_upper.py - turn the upper layer of an overlayfs mount into a list of intents.

    classify_upper.py --lower /path/to/master --upper /path/to/app-upper [--pretty]

Walks the upper layer (read-only, never modifies anything) and emits JSON with one entry
per change:

  delete          whiteout over a lower file
  delete_dir      whiteout over a lower directory (whole subtree deleted)
  opaque_dir      upper dir marked opaque over a lower dir (lower content hidden =
                  directory was deleted and re-created); hidden lower files are listed
  modified        regular file exists in lower, content hash differs
  metadata_only   regular file exists in lower, same content hash (chmod/utimes/xattr,
                  or a copy-up triggered by an O_RDWR open without a write)
  new_file        regular file with no visible lower counterpart
  new_dir         directory with no visible lower counterpart
  rename          whiteout + new file whose sha256 equals the lower file at the
                  whited-out path (paired, the delete/new_file entries are dropped)
  rename_dir      (a) dir carrying overlay.redirect (mount option redirect_dir=on), or
                  (b) whiteout over a lower dir + new dir with an identical file tree
                  (what `mv` produces after rename(2) returned EXDEV)
  stale_whiteout  whiteout for a name that is not visible in lower (no-op, but
                  dangerous: it would hide a file that later appears under that name)
  other           symlink / fifo / device etc. in upper

Whiteout representations handled (all observed on kernel 6.18):
  1. character device 0:0                         (classic, root and userxattr mounts)
  2. zero-size regular file with xattr {trusted,user}.overlay.whiteout
                                                  (xattr whiteout; the kernel honours it
                                                  when reading a layer)
Overlay xattrs are looked up in both namespaces: trusted.overlay.* (default) and
user.overlay.* (-o userxattr, the mode usable inside user namespaces / containers).
Reading trusted.* needs CAP_SYS_ADMIN; without it opaque/redirect markers of a default
mount are invisible and a warning is added to the output.

stdlib only.
"""
import argparse
import hashlib
import json
import os
import stat
import sys

NAMESPACES = ("trusted.overlay.", "user.overlay.")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Classifier:
    def __init__(self, lower, upper):
        self.lower = os.path.realpath(lower)
        self.upper = os.path.realpath(upper)
        self.changes = []
        self.warnings = []
        self.ns_seen = set()
        self.whiteout_kinds = set()
        self._sha_cache = {}
        self._xattr_warned = False

    # ---------------------------------------------------------------- helpers
    def sha(self, path):
        if path not in self._sha_cache:
            self._sha_cache[path] = sha256(path)
        return self._sha_cache[path]

    def ovl_xattrs(self, path):
        """Return ({short_name: bytes} of overlay xattrs, {name: bytes} of other user.* xattrs)."""
        ovl, user = {}, {}
        try:
            names = os.listxattr(path, follow_symlinks=False)
        except OSError as e:
            if not self._xattr_warned:
                self.warnings.append("listxattr failed (%s) - xattr based markers cannot be detected" % e.strerror)
                self._xattr_warned = True
            return ovl, user
        for n in names:
            try:
                v = os.getxattr(path, n, follow_symlinks=False)
            except OSError:
                continue
            for ns in NAMESPACES:
                if n.startswith(ns):
                    ovl[n[len(ns):]] = v
                    self.ns_seen.add(ns.rstrip("."))
                    break
            else:
                if n.startswith("user."):
                    user[n] = v
        return ovl, user

    def whiteout_kind(self, st, ovl):
        if stat.S_ISCHR(st.st_mode) and st.st_rdev == 0:
            return "chardev-0:0"
        if stat.S_ISREG(st.st_mode) and st.st_size == 0 and "whiteout" in ovl:
            return "xattr"
        return None

    def lower_files(self, ldir):
        """relpath -> sha256 for all regular files below a lower directory."""
        out = {}
        for d, dirs, files in os.walk(ldir):
            dirs.sort()
            for n in sorted(files):
                p = os.path.join(d, n)
                if os.path.isfile(p) and not os.path.islink(p):
                    out[os.path.relpath(p, ldir)] = self.sha(p)
        return out

    def add(self, _lp=None, **kw):
        """_lp: absolute lower path this entry refers to; stored as lower_path when it
        differs from the merged path (happens below a redirected = renamed directory)."""
        if _lp is not None:
            lrel = os.path.relpath(_lp, self.lower)
            if lrel != kw["path"]:
                kw["lower_path"] = lrel
        self.changes.append(kw)

    # ------------------------------------------------------------------- walk
    def walk(self, udir, rel, ldir):
        """udir: upper directory, rel: its path relative to the layer root,
        ldir: absolute path of the lower directory that is merged with it (None if the
        lower is not visible here: new dir, opaque dir, ...)."""
        try:
            entries = sorted(os.scandir(udir), key=lambda e: e.name)
        except OSError as e:
            self.warnings.append("cannot read %s: %s" % (udir, e.strerror))
            return
        for ent in entries:
            up = ent.path
            path = os.path.join(rel, ent.name) if rel else ent.name
            st = os.lstat(up)
            ovl, uxa = self.ovl_xattrs(up)
            lp = os.path.join(ldir, ent.name) if ldir else None
            lst = None
            if lp:
                try:
                    lst = os.lstat(lp)
                except OSError:
                    lst = None

            wk = self.whiteout_kind(st, ovl)
            if wk:
                self.whiteout_kinds.add(wk)
                if lst is None:
                    self.add(type="stale_whiteout", path=path, whiteout=wk)
                elif stat.S_ISDIR(lst.st_mode):
                    files = self.lower_files(lp)
                    self.add(lp, type="delete_dir", path=path, whiteout=wk, lower_files=files)
                else:
                    e = dict(type="delete", path=path, whiteout=wk)
                    if stat.S_ISREG(lst.st_mode):
                        e["lower_sha256"] = self.sha(lp)
                        e["size"] = lst.st_size
                    self.add(lp, **e)
                continue

            if stat.S_ISDIR(st.st_mode):
                opaque = ovl.get("opaque") == b"y"
                redirect = ovl.get("redirect")
                child_ldir = None
                if redirect is not None:
                    r = redirect.decode("utf-8", "surrogateescape")
                    src_rel = r.lstrip("/") if r.startswith("/") else os.path.join(rel, r)
                    src_abs = os.path.join(self.lower, src_rel)
                    self.add(type="rename_dir", path=path, **{"from": src_rel}, via="redirect-xattr",
                             source_exists_in_lower=os.path.isdir(src_abs))
                    child_ldir = src_abs if os.path.isdir(src_abs) and not opaque else None
                elif lst is not None and stat.S_ISDIR(lst.st_mode):
                    if opaque:
                        self.add(lp, type="opaque_dir", path=path, hidden_lower_files=self.lower_files(lp))
                    else:
                        diff = [k for k, a, b in (("mode", stat.S_IMODE(st.st_mode), stat.S_IMODE(lst.st_mode)),
                                                  ("uid", st.st_uid, lst.st_uid), ("gid", st.st_gid, lst.st_gid)) if a != b]
                        if diff:
                            self.add(lp, type="metadata_only", path=path, kind="dir", changed=diff)
                        child_ldir = lp
                else:
                    e = dict(type="new_dir", path=path)
                    if lst is not None:
                        e["replaces_lower_non_dir"] = True
                    self.add(**e)
                self.walk(up, path, child_ldir)
                continue

            if stat.S_ISREG(st.st_mode):
                has_origin = "origin" in ovl
                if lst is not None and stat.S_ISREG(lst.st_mode):
                    changed = [k for k, a, b in (("mode", stat.S_IMODE(st.st_mode), stat.S_IMODE(lst.st_mode)),
                                                 ("uid", st.st_uid, lst.st_uid), ("gid", st.st_gid, lst.st_gid),
                                                 ("mtime", st.st_mtime_ns, lst.st_mtime_ns)) if a != b]
                    try:
                        lxa = {n: os.getxattr(lp, n) for n in os.listxattr(lp) if n.startswith("user.") and not n.startswith("user.overlay.")}
                    except OSError:
                        lxa = {}
                    changed += ["xattr:" + n for n in sorted(set(uxa) | set(lxa)) if uxa.get(n) != lxa.get(n)]
                    if "metacopy" in ovl:
                        self.add(lp, type="metadata_only", path=path, changed=changed, metacopy=True, copied_up=has_origin)
                        continue
                    lsha, usha = self.sha(lp), self.sha(up)
                    if lsha == usha:
                        self.add(lp, type="metadata_only", path=path, changed=changed, sha256=usha, copied_up=has_origin)
                    else:
                        # copied_up=False means: no origin xattr -> the name was deleted and re-created
                        self.add(lp, type="modified", path=path, lower_sha256=lsha, upper_sha256=usha,
                                 lower_size=lst.st_size, upper_size=st.st_size, copied_up=has_origin,
                                 metadata_changed=changed)
                else:
                    e = dict(type="new_file", path=path, sha256=self.sha(up), size=st.st_size, copied_up=has_origin)
                    if lst is not None:
                        e["replaces_lower_non_file"] = True
                    self.add(**e)
                continue

            kind = "symlink" if stat.S_ISLNK(st.st_mode) else stat.filemode(st.st_mode)[0]
            self.add(type="other", path=path, kind=kind, exists_in_lower=lst is not None)

    # --------------------------------------------------------- rename pairing
    def pair_renames(self):
        ch = self.changes
        dropped = set()

        def under(p, d):
            return p == d or p.startswith(d + "/")

        # (0) redirect_dir=on rename: the whiteout left at the old name belongs to the rename
        for r in [c for c in ch if c["type"] == "rename_dir" and c.get("via") == "redirect-xattr"]:
            for d in ch:
                if d["type"] == "delete_dir" and d["path"] == r["from"]:
                    dropped.add(id(d))

        # (1) directory rename done by copy+delete (mv after EXDEV): whiteout over a
        #     lower dir + new dir whose file tree is identical (relpath -> sha256)
        new_dirs = [c for c in ch if c["type"] == "new_dir"]
        for d in [c for c in ch if c["type"] == "delete_dir" and c["lower_files"]]:
            for n in new_dirs:
                if id(n) in dropped:
                    continue
                tree = {os.path.relpath(c["path"], n["path"]): c["sha256"] for c in ch
                        if c["type"] == "new_file" and under(c["path"], n["path"])}
                if tree == d["lower_files"]:
                    for c in ch:
                        if c["type"] in ("new_file", "new_dir") and under(c["path"], n["path"]):
                            dropped.add(id(c))
                    dropped.add(id(d))
                    ch.append({"type": "rename_dir", "path": n["path"], "from": d.get("lower_path", d["path"]),
                               "via": "copy+whiteout (EXDEV fallback)", "files": len(tree)})
                    break

        # (2) file rename: whiteout + new file with the sha256 of the whited-out lower file
        deletes = [c for c in ch if c["type"] == "delete" and "lower_sha256" in c and id(c) not in dropped]
        for n in [c for c in ch if c["type"] == "new_file" and id(c) not in dropped]:
            cands = [d for d in deletes if id(d) not in dropped and d["lower_sha256"] == n["sha256"]]
            if not cands:
                continue
            # prefer same directory, then same basename, then first
            cands.sort(key=lambda d: (os.path.dirname(d["path"]) != os.path.dirname(n["path"]),
                                      os.path.basename(d["path"]) != os.path.basename(n["path"]), d["path"]))
            d = cands[0]
            dropped.update((id(d), id(n)))
            ch.append({"type": "rename", "path": n["path"], "from": d.get("lower_path", d["path"]), "sha256": n["sha256"],
                       "size": n["size"], "copied_up": n["copied_up"]})

        # (3) new file whose content equals a file inside a deleted/opaque lower dir:
        #     report as rename out of that dir; the delete_dir/opaque_dir entry stays.
        gone = {}
        for c in ch:
            if id(c) in dropped:
                continue
            files = c.get("lower_files") if c["type"] == "delete_dir" else c.get("hidden_lower_files") if c["type"] == "opaque_dir" else None
            for relp, h in (files or {}).items():
                gone.setdefault(h, []).append((os.path.join(c.get("lower_path", c["path"]), relp), c["path"]))
        used, moved = set(), {}
        for n in [c for c in ch if c["type"] == "new_file" and id(c) not in dropped]:
            for src, d in gone.get(n["sha256"], []):
                if src not in used:
                    used.add(src)
                    moved.setdefault(d, []).append(src)
                    dropped.add(id(n))
                    ch.append({"type": "rename", "path": n["path"], "from": src, "sha256": n["sha256"],
                               "size": n["size"], "copied_up": n["copied_up"], "source_in_deleted_dir": d})
                    break
        for c in ch:  # how much of a deleted/opaque dir is really gone?
            files = c.get("lower_files") if c["type"] == "delete_dir" else c.get("hidden_lower_files") if c["type"] == "opaque_dir" else None
            if files is not None and id(c) not in dropped:
                c["files_moved_elsewhere"] = sorted(moved.get(c["path"], []))
                c["files_really_deleted"] = len(files) - len(c["files_moved_elsewhere"])
        self.changes = sorted((c for c in ch if id(c) not in dropped), key=lambda c: (c["path"], c["type"]))

    def run(self):
        for p, name in ((self.lower, "lower"), (self.upper, "upper")):
            if not os.path.isdir(p):
                sys.exit("%s is not a directory: %s" % (name, p))
        root_ovl, _ = self.ovl_xattrs(self.upper)
        self.walk(self.upper, "", self.lower)
        self.pair_renames()
        if not self.ns_seen and os.geteuid() != 0:
            self.warnings.append("not running as root: trusted.overlay.* xattrs (opaque/redirect/metacopy) are not readable")
        summary = {}
        for c in self.changes:
            summary[c["type"]] = summary.get(c["type"], 0) + 1
        return {
            "lower": self.lower, "upper": self.upper,
            "overlay_xattr_namespaces_seen": sorted(self.ns_seen),
            "whiteout_representations_seen": sorted(self.whiteout_kinds),
            "upper_root_overlay_xattrs": sorted(root_ovl),
            "warnings": self.warnings, "summary": summary, "changes": self.changes,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--lower", required=True, help="lower layer = master repo (read-only)")
    ap.add_argument("--upper", required=True, help="upper layer = per-app write layer")
    ap.add_argument("--pretty", action="store_true", help="indent JSON")
    ap.add_argument("--short-hashes", action="store_true", help="truncate sha256 to 12 hex chars (for reports)")
    a = ap.parse_args()
    res = Classifier(a.lower, a.upper).run()
    if a.short_hashes:
        def cut(o):
            if isinstance(o, dict):
                return {k: (v[:12] if isinstance(v, str) and len(v) == 64 else cut(v)) for k, v in o.items()}
            if isinstance(o, list):
                return [cut(v) for v in o]
            return o
        res = cut(res)
    json.dump(res, sys.stdout, indent=2 if a.pretty else None, sort_keys=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
