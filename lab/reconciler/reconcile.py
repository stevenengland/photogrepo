#!/usr/bin/env python3
"""reconcile.py - lab prototype of the reconciler (throwaway code, stdlib only).

Reads the per-app write layers (overlay upper dirs) and turns them into changes of the
master repo. Must only run while the views are unmounted (apps stopped).

    reconcile.py plan  --repo DIR --upper APP=DIR [--upper APP=DIR ...] [--landing APP=DIR ...]
    reconcile.py apply --repo DIR --upper ... [--landing ...] [--max-deletes N] [--confirm-deletes]
    reconcile.py expect --repo DIR --upper DIR      print the listing the merged view must show

Repo layout:   <repo>/originals   lower layer of every view; only this tool writes here
               <repo>/trash       deleted originals, <date>/<relpath>
               <repo>/derived     working copies written by apps, <sha256>/<name>
               <repo>/meta        app sidecars, <app>/<relpath>
               <repo>/state       journal.jsonl, sha index, landing index

Provisional rules (see lab/HANDOFF.md, to be confirmed by the owner):
  delete            -> original moves to trash, whiteout removed
  new media file    -> ingested at the path the app chose, removed from the write layer
  new/changed sidecar -> stays in the write layer (the app keeps seeing it), copy to meta/
  no-op copy-up     -> removed from the write layer
  changed media     -> stays in the write layer, copy to derived/ with lineage in the journal
  rename            -> followed in the master
  landing dir (app-internal uploads) -> copied to originals/eingang/<app>/..., source stays
"""
import argparse, datetime, hashlib, json, os, shutil, stat, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from classify_upper import Classifier  # noqa: E402

SIDECAR_EXT = {".xmp", ".yml", ".yaml", ".json"}
NS = ("trusted.overlay.", "user.overlay.")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_sidecar(path):
    return os.path.splitext(path)[1].lower() in SIDECAR_EXT


class Repo:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.originals = os.path.join(self.root, "originals")
        self.state = os.path.join(self.root, "state")
        for d in ("originals", "trash", "derived", "meta", "state"):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        self.journal_path = os.path.join(self.state, "journal.jsonl")
        self.cycle = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def journal(self, app, action, path, **kw):
        rec = dict(ts=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), cycle=self.cycle, app=app, action=action, path=path)
        rec.update(kw)
        with open(self.journal_path, "a") as f:
            f.write(json.dumps(rec) + "\n"); f.flush(); os.fsync(f.fileno())
        return rec

    def copy_in(self, src, dst):
        """Copy src to dst inside the repo: temp name, fsync, verify hash, atomic rename. Never overwrites."""
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.lexists(dst):
            raise FileExistsError(dst)
        tmp = dst + ".pg-tmp"
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            shutil.copyfileobj(fi, fo, 1 << 20); fo.flush(); os.fsync(fo.fileno())
        st = os.stat(src); os.utime(tmp, ns=(st.st_atime_ns, st.st_mtime_ns)); os.chmod(tmp, 0o644)
        h = sha256(tmp)
        if h != sha256(src):
            os.unlink(tmp); raise IOError("hash mismatch after copy: " + src)
        os.rename(tmp, dst)
        return h

    def trash(self, rel):
        src = os.path.join(self.originals, rel)
        dst = os.path.join(self.root, "trash", self.cycle, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)          # same filesystem by construction
        return os.path.relpath(dst, self.root)


def rm_upper(upper, rel):
    p = os.path.join(upper, rel)
    if os.path.lexists(p):
        os.unlink(p)


def prune_empty_dirs(upper, lower):
    """Remove upper dirs that are empty and not opaque (they only existed as parents of entries we handled)."""
    for d, dirs, files in os.walk(upper, topdown=False):
        if d == upper or os.listdir(d):
            continue
        try:
            xa = os.listxattr(d)
        except OSError:
            xa = []
        if any(x == ns + "opaque" for ns in NS for x in xa):
            continue
        rel = os.path.relpath(d, upper)
        if os.path.isdir(os.path.join(lower, rel)):       # plain parent of handled entries
            os.rmdir(d)


def build_plan(repo, uppers, landings):
    plan = {"apps": {}, "conflicts": [], "deletes": 0}
    touched = {}                                         # path -> {app: type}
    for app, upper in uppers.items():
        res = Classifier(repo.originals, upper).run()
        plan["apps"][app] = {"upper": upper, "summary": res["summary"], "warnings": res["warnings"], "changes": res["changes"]}
        for c in res["changes"]:
            paths = [c["path"]]
            if c["type"] == "delete_dir":
                paths = [os.path.join(c["path"], r) for r in c["lower_files"]]
            elif c["type"] == "opaque_dir":
                paths = [os.path.join(c["path"], r) for r in c["hidden_lower_files"] if not os.path.lexists(os.path.join(upper, c["path"], r))]
            elif c["type"] == "rename":
                paths = [c["from"]]
            c["_paths"] = paths
            kind = "delete" if c["type"] in ("delete", "delete_dir", "opaque_dir") else c["type"]
            if kind == "delete":
                plan["deletes"] += len(paths)
            for p in paths:
                touched.setdefault(p, {})[app] = kind
    for p, by in sorted(touched.items()):
        kinds = set(by.values())
        if len(by) > 1 and "delete" in kinds and kinds & {"modified", "rename"}:
            plan["conflicts"].append({"path": p, "apps": by})
    plan["landing"] = {}
    for app, d in landings.items():
        idx_path = os.path.join(repo.state, "landing-%s.json" % app)
        idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
        new, gone = [], []
        seen = set()
        for dp, _, files in os.walk(d):
            for n in files:
                if n.startswith("."):
                    continue
                rel = os.path.relpath(os.path.join(dp, n), d); seen.add(rel)
                if rel not in idx:
                    new.append(rel)
        gone = [r for r in idx if r not in seen and not idx[r].get("gone")]
        plan["landing"][app] = {"dir": d, "new": sorted(new), "gone": sorted(gone)}
        plan["deletes"] += len(gone)
    return plan


def apply_plan(repo, plan, max_deletes, confirmed):
    out = {"applied": 0, "skipped": [], "blocked": None}
    if plan["deletes"] > max_deletes and not confirmed:
        out["blocked"] = "%d delete requests exceed the threshold of %d: nothing applied, confirmation needed" % (plan["deletes"], max_deletes)
        repo.journal("-", "blocked", "-", reason=out["blocked"])
        return out
    conflict_paths = {c["path"] for c in plan["conflicts"]}
    for c in plan["conflicts"]:
        repo.journal("-", "conflict", c["path"], apps=c["apps"])
    for app, a in plan["apps"].items():
        upper = a["upper"]
        for c in a["changes"]:
            t, path = c["type"], c["path"]
            if any(p in conflict_paths for p in c["_paths"]):
                out["skipped"].append((app, t, path, "conflict")); continue
            up = os.path.join(upper, path); orig = os.path.join(repo.originals, path)
            if t == "delete":
                if os.path.lexists(orig):
                    dst = repo.trash(path); repo.journal(app, "trash", path, sha256=c.get("lower_sha256"), to=dst)
                rm_upper(upper, path)
            elif t == "delete_dir":
                for r, h in sorted(c["lower_files"].items()):
                    p = os.path.join(path, r)
                    if os.path.lexists(os.path.join(repo.originals, p)):
                        dst = repo.trash(p); repo.journal(app, "trash", p, sha256=h, to=dst, via="directory whiteout")
                for d, _, _ in os.walk(orig, topdown=False):
                    if not os.listdir(d): os.rmdir(d)
                rm_upper(upper, path)
            elif t == "opaque_dir":
                for r, h in sorted(c["hidden_lower_files"].items()):
                    p = os.path.join(path, r)
                    if p in c["_paths"] and os.path.lexists(os.path.join(repo.originals, p)):
                        dst = repo.trash(p); repo.journal(app, "trash", p, sha256=h, to=dst, via="opaque directory")
                for ns in NS:
                    try: os.removexattr(up, ns + "opaque")
                    except OSError: pass
            elif t == "stale_whiteout":
                rm_upper(upper, path); repo.journal(app, "drop-stale-whiteout", path)
            elif t == "metadata_only":
                if c.get("kind") != "dir":
                    rm_upper(upper, path); repo.journal(app, "drop-noop-copy", path, sha256=c.get("sha256"), changed=c.get("changed"))
            elif t in ("new_file", "modified") and is_sidecar(path):
                dst = os.path.join(repo.root, "meta", app, path)
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(up, dst)
                repo.journal(app, "sidecar-to-meta", path, sha256=sha256(up), kept_in_write_layer=True, replaces_master_sidecar=(t == "modified"))
            elif t == "new_file":
                try:
                    h = repo.copy_in(up, orig)
                except FileExistsError:
                    out["skipped"].append((app, t, path, "name exists in master")); repo.journal(app, "skip", path, reason="name exists in master"); continue
                rm_upper(upper, path); repo.journal(app, "ingest", path, sha256=h, size=c["size"], source="write layer")
            elif t == "modified":
                dst = os.path.join(repo.root, "derived", c["upper_sha256"], os.path.basename(path))
                if not os.path.exists(dst):
                    repo.copy_in(up, dst)
                repo.journal(app, "derived", path, sha256=c["upper_sha256"], derived_from=c["lower_sha256"], kept_in_write_layer=True)
            elif t == "rename":
                src = os.path.join(repo.originals, c["from"])
                if os.path.lexists(orig) or not os.path.lexists(src):
                    out["skipped"].append((app, t, path, "target exists or source missing")); continue
                os.makedirs(os.path.dirname(orig), exist_ok=True); os.rename(src, orig)
                rm_upper(upper, path); rm_upper(upper, c["from"])
                repo.journal(app, "rename", path, **{"from": c["from"]}, sha256=c["sha256"])
            elif t == "rename_dir":
                out["skipped"].append((app, t, path, "directory rename: not implemented in the prototype")); continue
            elif t == "new_dir":
                continue
            else:
                out["skipped"].append((app, t, path, "unhandled")); continue
            out["applied"] += 1
        # sidecars in the write layer whose photo is gone from the master: move them out of the view
        for d, _, files in os.walk(upper):
            for n in files:
                rel = os.path.relpath(os.path.join(d, n), upper)
                if is_sidecar(rel):
                    base = rel[: -len(os.path.splitext(rel)[1])]
                    if not os.path.lexists(os.path.join(repo.originals, base)) and not os.path.lexists(os.path.join(upper, base)) \
                            and os.path.splitext(base)[1] and not os.path.lexists(os.path.join(repo.originals, rel)):
                        os.unlink(os.path.join(d, n)); repo.journal(app, "drop-orphan-sidecar", rel)
        # cleanup invariant: no opaque marker may survive a completed cycle (it would hide whatever the
        # master holds or later gets in that directory, e.g. the files just ingested from it)
        pending = [x for x in out["skipped"] if x[0] == app]
        for d, _, _ in os.walk(upper):
            for ns in NS:
                try:
                    if os.getxattr(d, ns + "opaque") == b"y" and not any(x[2].startswith(os.path.relpath(d, upper)) for x in pending):
                        os.removexattr(d, ns + "opaque"); repo.journal(app, "drop-opaque-marker", os.path.relpath(d, upper))
                except OSError:
                    pass
        prune_empty_dirs(upper, repo.originals)
    for app, l in plan["landing"].items():
        idx_path = os.path.join(repo.state, "landing-%s.json" % app)
        idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
        for rel in l["new"]:
            dst_rel = os.path.join("eingang", app, rel)
            h = repo.copy_in(os.path.join(l["dir"], rel), os.path.join(repo.originals, dst_rel))
            idx[rel] = {"sha256": h, "master": dst_rel}
            repo.journal(app, "ingest", dst_rel, sha256=h, source="landing"); out["applied"] += 1
        for rel in l["gone"]:
            m = idx[rel]["master"]
            if os.path.lexists(os.path.join(repo.originals, m)):
                dst = repo.trash(m); repo.journal(app, "trash", m, sha256=idx[rel]["sha256"], to=dst, via="removed from the app's own library")
            idx[rel]["gone"] = True; out["applied"] += 1
        json.dump(idx, open(idx_path + ".tmp", "w"), indent=1); os.replace(idx_path + ".tmp", idx_path)
    return out


def expected_listing(repo, upper):
    """Files the merged view must show = lower files not hidden by the write layer + files in the write layer."""
    c = Classifier(repo.originals, upper)
    hidden_files, hidden_dirs, opaque = set(), set(), set()
    upper_files = set()
    for d, dirs, files in os.walk(upper):
        rel_d = os.path.relpath(d, upper); rel_d = "" if rel_d == "." else rel_d
        # opaque markers are deliberately NOT honoured here: none may be left after a cycle, so a
        # leftover shows up as a difference between this listing and the real view
        for n in files + dirs:
            p = os.path.join(d, n); rel = os.path.join(rel_d, n); st = os.lstat(p)
            ov, _ = c.ovl_xattrs(p)
            if c.whiteout_kind(st, ov):
                hidden_files.add(rel); hidden_dirs.add(rel)
                if n in dirs: dirs.remove(n)
            elif stat.S_ISREG(st.st_mode):
                upper_files.add(rel)
    out = set(upper_files)
    for d, dirs, files in os.walk(repo.originals):
        rel_d = os.path.relpath(d, repo.originals); rel_d = "" if rel_d == "." else rel_d
        dirs[:] = [x for x in dirs if os.path.join(rel_d, x) not in hidden_dirs and os.path.join(rel_d, x) not in opaque]
        for n in files:
            rel = os.path.join(rel_d, n)
            if rel not in hidden_files:
                out.add(rel)
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "apply", "expect"])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--upper", action="append", default=[])
    ap.add_argument("--landing", action="append", default=[])
    ap.add_argument("--max-deletes", type=int, default=50)
    ap.add_argument("--confirm-deletes", action="store_true")
    a = ap.parse_args()
    repo = Repo(a.repo)
    if a.cmd == "expect":
        print("\n".join(expected_listing(repo, a.upper[0].split("=", 1)[-1]))); return 0
    uppers = dict(u.split("=", 1) for u in a.upper)
    landings = dict(u.split("=", 1) for u in a.landing)
    plan = build_plan(repo, uppers, landings)
    brief = {"deletes": plan["deletes"], "conflicts": plan["conflicts"],
             "apps": {k: {"summary": v["summary"], "warnings": v["warnings"]} for k, v in plan["apps"].items()},
             "landing": {k: {"new": len(v["new"]), "gone": len(v["gone"])} for k, v in plan["landing"].items()}}
    if a.cmd == "plan":
        for app, v in plan["apps"].items():
            for c in v["changes"]:
                print("%-10s %-14s %s%s" % (app, c["type"], c["path"], ("  <- " + c["from"]) if "from" in c else ""))
        for app, v in plan["landing"].items():
            for r in v["new"]: print("%-10s %-14s %s" % (app, "landing-new", r))
            for r in v["gone"]: print("%-10s %-14s %s" % (app, "landing-gone", r))
        print(json.dumps(brief)); return 0
    res = apply_plan(repo, plan, a.max_deletes, a.confirm_deletes)
    print(json.dumps({"plan": brief, "result": res}, indent=1))
    return 1 if res["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
