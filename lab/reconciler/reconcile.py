#!/usr/bin/env python3
"""reconcile.py - lab prototype of the reconciler (throwaway code, stdlib only).

Reads the per-app write layers (overlay upper dirs) and turns them into changes of the
master repo. Must only run while the views are unmounted (apps stopped).

    reconcile.py plan  --repo DIR --upper APP=DIR [--upper APP=DIR ...] [--landing APP=DIR ...]
    reconcile.py apply --repo DIR --upper ... [--landing ...] [--max-deletes N] [--confirm-deletes]
                       [--on-conflict manual|keep|delete]
                       [--watch APP=DIR]   an app that keeps running: only looked at to find conflicts
    reconcile.py expect --repo DIR --upper [APP=]DIR  print the listing the merged view must show
    reconcile.py conflicts --repo DIR --upper ...     list open conflicts with everything needed to decide
    reconcile.py decide --repo DIR --upper ... --path P --state ID --take keep|delete|clear
                                                      record a decision; the next apply carries it out

Repo layout:   <repo>/originals   lower layer of every view; only this tool writes here
               <repo>/trash       deleted originals, <date>/<relpath>
               <repo>/derived     working copies written by apps, <sha256>/<name>
               <repo>/meta        app sidecars, <app>/<relpath>
               <repo>/state       journal.jsonl, landing index, decisions.json, held.json, open.json (who deleted
                                  what in open conflicts), seen-<app>.json (master listing, photos of sidecars)

Provisional rules (see lab/HANDOFF.md, to be confirmed by the owner):
  delete            -> original moves to trash, whiteout removed
  new media file    -> ingested at the path the app chose, removed from the write layer
  new/changed sidecar -> stays in the write layer (the app keeps seeing it), copy to meta/
  no-op copy-up     -> removed from the write layer
  changed media     -> stays in the write layer, copy to derived/ with lineage in the journal
  rename            -> followed in the master
  photo renamed in the master -> the app's sidecar moves along in its write layer (found by content)
  landing dir (app-internal uploads) -> copied to originals/eingang/<app>/..., source stays

Conflict = one app deleted a file that another app changed or renamed:
  manual (default)  -> nothing is touched, reported in every cycle until someone runs `decide`
  keep              -> the delete is dropped, the other app's change is processed as usual
  delete            -> original and changed version both go to trash/<cycle>/, the changed one as
                       <name>.changed-by-<app><ext>
A recorded decision goes before the policy and only counts for the exact state it was made for.

Order of `apply`, for all apps together: take away (deletes), then move (renames), then add (uploads, copies).
A marker in a write layer that hides or deletes a directory is gone before anything new arrives in that
directory, so a run that was interrupted never mistakes a file it added itself for one an app deleted.
Every change of the master is journaled before it is made.

Not supported: write layers of views mounted with redirect_dir=on. If one contains a redirect, the whole run is
refused for all apps.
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

    def trash(self, app, rel, **kw):
        dst = self.trash_path(rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        self.journal(app, "trash", rel, to=os.path.relpath(dst, self.root), **kw)
        os.rename(os.path.join(self.originals, rel), dst)          # same filesystem by construction

    def trash_path(self, rel):
        """Free name in this cycle's trash: rename() would silently replace an earlier version."""
        dst = base = os.path.join(self.root, "trash", self.cycle, rel); n = 1
        while os.path.lexists(dst):
            n += 1; dst = "%s.%d" % (base, n)
        return dst

    def interrupted(self):
        """Cycle id of the last apply if it never reached its end."""
        last = None
        if os.path.exists(self.journal_path):
            for line in open(self.journal_path):
                if '"action": "apply-' in line:
                    j = json.loads(line); last = j["cycle"] if j["action"] == "apply-start" else None
        return last

    def load(self, name):
        p = os.path.join(self.state, name)
        return json.load(open(p)) if os.path.exists(p) else {}

    def save(self, name, data):
        p = os.path.join(self.state, name)
        with open(p + ".tmp", "w") as f:
            json.dump(data, f, indent=1); f.flush(); os.fsync(f.fileno())
        os.replace(p + ".tmp", p)


def under(path, d):
    return path == d or path.startswith(d + "/")


def opaque_dirs(upper):
    for d, _, _ in os.walk(upper):
        for ns in NS:
            try:
                if os.getxattr(d, ns + "opaque") == b"y":
                    yield d, ns + "opaque"
            except OSError:
                pass


def redirects(upper):
    """Directories (or files) an app renamed under redirect_dir=on."""
    out = []
    for d, _, files in os.walk(upper):
        for p in [d] + [os.path.join(d, f) for f in files]:
            try:
                if any(n == ns + "redirect" for n in os.listxattr(p, follow_symlinks=False) for ns in NS):
                    out.append(os.path.relpath(p, upper))
            except OSError:
                pass
    return sorted(out)


def rm_upper(upper, rel):
    p = os.path.join(upper, rel)
    if os.path.lexists(p):
        os.unlink(p)


def rm_whiteout(upper, rel):
    """Remove the whiteout an app's move left at the old name; if the app put a new file there, that stays."""
    p = os.path.join(upper, rel)
    if os.path.lexists(p):
        cl = Classifier(upper, upper)
        if cl.whiteout_kind(os.lstat(p), cl.ovl_xattrs(p)[0]):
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


def build_plan(repo, uppers, landings, watch=()):
    plan = {"apps": {}, "conflicts": [], "deletes": 0, "redirects": {a: x for a, x in ((a, redirects(u)) for a, u in uppers.items()) if x}}
    if plan["redirects"]:
        return plan
    touched = {}                                         # path -> {app: type}
    opened = repo.load("open.json")
    for app, upper in uppers.items():
        cl = Classifier(repo.originals, upper)
        res = cl.run()
        res["changes"] = keep_deletes(split_rename_dirs(repo, cl, res["changes"]), {p for p, apps in opened.items() if app in apps})
        moved_away = {c["from"] for c in res["changes"] if c["type"] == "rename" and c["from"] != c["path"]}
        plan["apps"][app] = {"upper": upper, "summary": res["summary"], "warnings": res["warnings"], "changes": res["changes"], "watch": app in watch}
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
            c["_moved"] = moved_away & set(paths) if kind == "delete" else set()       # moved, not deleted
            if kind == "delete" and app not in watch:
                plan["deletes"] += len(paths) - len(c["_moved"])
            for p in paths:
                if kind == "delete" and app in touched.get(p, {}):
                    continue                             # moved out of a deleted directory: the rename counts
                touched.setdefault(p, {})[app] = kind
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
                if rel not in idx or idx[rel].get("gone"):
                    new.append(rel)
        gone = [r for r in idx if r not in seen and not idx[r].get("gone")]
        plan["landing"][app] = {"dir": d, "new": sorted(new), "gone": sorted(gone), "master": {r: idx[r]["master"] for r in gone}}
        plan["deletes"] += len(gone)
        for r in gone:
            touched.setdefault(idx[r]["master"], {}).setdefault(app, "delete")
    for p, by in sorted(touched.items()):
        kinds = set(by.values())
        if len(by) > 1 and "delete" in kinds and kinds & {"modified", "rename"}:
            plan["conflicts"].append(describe_conflict(repo, plan, p, by))
    return plan


def split_rename_dirs(repo, cl, changes):
    """A directory moved by copy and delete (what `mv` does after EXDEV) becomes one rename per file plus the
    deletion of the emptied directory: the same thing the classifier reports as soon as one file in it differs."""
    out = []
    for c in changes:
        if c["type"] != "rename_dir":
            out.append(c); continue
        files = cl.lower_files(os.path.join(repo.originals, c["from"]))
        out.append({"type": "delete_dir", "path": c["from"], "lower_files": files})
        out += [{"type": "rename", "path": os.path.join(c["path"], r), "from": os.path.join(c["from"], r), "sha256": h,
                 "size": os.path.getsize(os.path.join(cl.upper, c["path"], r))} for r, h in files.items()]
    return sorted(out, key=lambda c: (c["path"], c["type"]))


def keep_deletes(changes, deleted):
    """`deleted`: files of open conflicts this app deleted earlier. If it adds a file with the same content later, that
    looks like a rename of the deleted one. It is a new file, and the delete still waits for its decision."""
    out = []
    for c in changes:
        if c["type"] != "rename" or c["from"] not in deleted or c["path"] == c["from"]:
            out.append(c); continue
        out.append({"type": "new_file", "path": c["path"], "sha256": c["sha256"], "size": c["size"]})
        if not any(d["type"] in ("delete_dir", "opaque_dir") and under(c["from"], d["path"]) for d in changes):
            out.append({"type": "delete", "path": c["from"], "lower_sha256": c["sha256"], "size": c["size"]})
    return sorted(out, key=lambda c: (c["path"], c["type"]))


def describe_conflict(repo, plan, p, by):
    """What each app did to p, where the versions are, and an id of exactly this state."""
    def facts(path):
        st = os.lstat(path)
        return {"file": path, "size": st.st_size, "mtime": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).isoformat(timespec="seconds")}
    orig = os.path.join(repo.originals, p)
    c = {"path": p, "apps": by, "original": dict(facts(orig), sha256=sha256(orig)) if os.path.isfile(orig) else None, "details": {}}
    for app, kind in by.items():
        d = {"did": kind}
        for ch in plan["apps"].get(app, {"changes": []})["changes"]:
            if p in ch["_paths"] and (ch["type"] in ("modified", "rename")) == (kind != "delete"):
                d["did"] = ch["type"]; d["at"] = ch["path"]
                f = facts(os.path.join(plan["apps"][app]["upper"], ch["path"]))
                if kind == "delete":
                    d["when"] = f["mtime"]
                else:
                    d.update(f, sha256=ch.get("upper_sha256") or ch["sha256"])
        if "at" not in d:
            d["did"] = "removed from the app's own library"
        c["details"][app] = d
    ident = [p, (c["original"] or {}).get("sha256"), [[a, d["did"], d.get("at"), d.get("sha256")] for a, d in sorted(c["details"].items())]]
    c["state"] = hashlib.sha256(json.dumps(ident).encode()).hexdigest()[:12]
    return c


def resolve(repo, plan, policy):
    """Give every conflict a take (keep/delete/None = open) and mark the changes that have to wait."""
    decisions = repo.load("decisions.json")
    plan["outdated"] = []
    for c in plan["conflicts"]:
        d = decisions.get(c["path"])
        c["take"], c["by"] = (policy, "policy") if policy != "manual" else (None, None)
        if d and d["state"] == c["state"]:
            c["take"], c["by"] = d["take"], "decision of " + d["ts"]
        elif d:                                          # made for another state: never guess, not even by policy
            c["take"], c["by"] = None, None
            plan["outdated"].append(dict(d, path=c["path"], state_now=c["state"]))
    known = {c["path"] for c in plan["conflicts"]}
    plan["outdated"] += [dict(d, path=p, state_now=None) for p, d in sorted(decisions.items()) if p not in known]
    # A change waits if it touches an open conflict or lies in a re-created directory that waits. A conflict
    # is only carried out if every change that touches it can be, so repeat until nothing new has to wait.
    # Changes of a watched (running) app always wait, and with them what others did to the same files.
    waiting = {c["path"] for c in plan["conflicts"] if not c["take"]}
    for a in plan["apps"].values():
        for c in a["changes"] if a["watch"] else ():
            c["_wait"] = True; waiting |= set(c["_paths"]) | ({os.path.splitext(c["path"])[0]} if is_sidecar(c["path"]) else set())
    again = True
    while again:
        again = False
        for a in plan["apps"].values():
            held = [c["path"] for c in a["changes"] if c["type"] == "opaque_dir" and c.get("_wait")]
            for c in a["changes"]:
                if not c.get("_wait") and (waiting & set(c["_paths"]) or any(under(c["path"], h) for h in held)):
                    c["_wait"] = again = True
                    waiting |= known & set(c["_paths"])
    for c in plan["conflicts"]:
        c["waits"] = c["path"] in waiting


def apply_plan(repo, plan, max_deletes, confirmed):
    out = {"applied": 0, "skipped": [], "blocked": None}
    if plan["deletes"] > max_deletes and not confirmed:
        out["blocked"] = "%d delete requests exceed the threshold of %d: nothing applied, confirmation needed" % (plan["deletes"], max_deletes)
        repo.journal("-", "blocked", "-", reason=out["blocked"])
        repo.save("held.json", {app: [os.path.relpath(d, a["upper"]) for d, _ in opaque_dirs(a["upper"])] for app, a in plan["apps"].items()})
        return out
    active = {app: a for app, a in plan["apps"].items() if not a["watch"]}
    out["interrupted_before"] = repo.interrupted()
    repo.journal("-", "apply-start", "-", apps=sorted(active), **({"after_interrupted": out["interrupted_before"]} if out["interrupted_before"] else {}))
    if out["interrupted_before"]:                        # half-written copies of the interrupted run
        for d, _, files in os.walk(repo.originals):
            for n in files:
                if n.endswith(".pg-tmp"):
                    repo.journal("-", "drop-temp-file", os.path.relpath(os.path.join(d, n), repo.originals)); os.unlink(os.path.join(d, n))
    take, why = {}, {}                                   # conflict path -> keep|delete, -> journal fields
    for c in plan["conflicts"]:
        repo.journal("-", "conflict", c["path"], apps=c["apps"], state=c["state"], status="open" if c["waits"] else c["take"], by=c["by"])
        if not c["waits"]:
            take[c["path"]] = c["take"]; why[c["path"]] = {"conflict": c["take"], "by": c["by"]}
    for o in plan["outdated"]:
        repo.journal("-", "decision-outdated", o["path"], take=o["take"], made_for=o["state"], state_now=o["state_now"])

    def trash_or_keep(app, p, **kw):
        """One requested delete: carried out, or dropped if the conflict on it was settled that way."""
        if take.get(p) == "keep":
            repo.journal(app, "drop-delete", p, **why[p])
        elif os.path.lexists(os.path.join(repo.originals, p)):
            repo.trash(app, p, **kw, **why.get(p, {}))

    repo.save("open.json", {c["path"]: sorted(a for a, kind in c["apps"].items() if kind == "delete") for c in plan["conflicts"] if c["waits"]})
    sidecars = {app: Sidecars(repo, app, a["upper"]) for app, a in active.items()}
    held = repo.load("held.json")
    todo = []                                            # (app, upper, change) without what has to wait
    for app, a in active.items():
        held[app] = [c["path"] for c in a["changes"] if c["type"] == "opaque_dir" and c.get("_wait")]
        for c in a["changes"]:
            if c.get("_wait"):
                out["skipped"].append((app, c["type"], c["path"], "conflict"))
            else:
                todo.append((app, a["upper"], c))
    def is_held(app, rel): return any(under(rel, h) for h in held[app])
    def note(c): return why.get(c["_paths"][0], {}) if c["_paths"] else {}

    # 0. A new directory can carry an opaque marker (one the app created and then renamed does). It hides nothing
    #    yet, but would hide, and look like the deletion of, what arrives in the master below.
    for app, a in active.items():
        recreated = {c["path"] for c in a["changes"] if c["type"] == "opaque_dir"}
        for d, name in list(opaque_dirs(a["upper"])):
            rel = os.path.relpath(d, a["upper"])
            if rel not in recreated and not is_held(app, rel):
                repo.journal(app, "drop-opaque-marker", rel); os.removexattr(d, name)

    # 1. Conflicts settled as delete: the changed version goes first, what is left is a plain delete.
    for app, upper, c in todo:
        t, path = c["type"], c["path"]
        if t not in ("modified", "rename") or note(c).get("conflict") != "delete":
            continue
        if t == "modified":
            root, ext = os.path.splitext(path)
            dst = repo.trash_path("%s.changed-by-%s%s" % (root, app, ext))
            repo.journal(app, "trash-changed-version", path, sha256=c["upper_sha256"], to=os.path.relpath(dst, repo.root), changed_from=c["lower_sha256"], **note(c))
            repo.copy_in(os.path.join(upper, path), dst); rm_upper(upper, path)
        else:                                            # a renamed file has the content of the original
            repo.journal(app, "drop-rename", path, **{"from": c["from"]}, sha256=c["sha256"], **note(c))
            rm_upper(upper, path); rm_whiteout(upper, c["from"])
        c["_done"] = True; out["applied"] += 1

    # 2. Deletes. Files the app moved out of a deleted directory stay; the marker of such a directory goes in 4.
    late = []
    for app, upper, c in todo:
        t, path = c["type"], c["path"]
        orig = os.path.join(repo.originals, path)
        if t == "delete":
            trash_or_keep(app, path, sha256=c.get("lower_sha256")); rm_upper(upper, path)
        elif t == "stale_whiteout":
            repo.journal(app, "drop-stale-whiteout", path); rm_upper(upper, path)
        elif t in ("delete_dir", "opaque_dir"):
            for r, h in sorted(c["lower_files" if t == "delete_dir" else "hidden_lower_files"].items()):
                p = os.path.join(path, r)
                if p in c["_paths"] and (p not in c["_moved"] or take.get(p) == "delete"):
                    trash_or_keep(app, p, sha256=h, via="directory whiteout" if t == "delete_dir" else "opaque directory")
            late.append((app, upper, c))
        else:
            continue
        c["_done"] = True; out["applied"] += 1
    def finish_dir(app, upper, c):
        if c["type"] == "delete_dir":
            for d, _, _ in os.walk(os.path.join(repo.originals, c["path"]), topdown=False):
                if not os.listdir(d): os.rmdir(d)
            rm_upper(upper, c["path"])
        else:
            for ns in NS:
                try: os.removexattr(os.path.join(upper, c["path"]), ns + "opaque")
                except OSError: pass
    for x in late:
        if not x[2]["_moved"]: finish_dir(*x)

    # 3. Renames.
    follow = Follower(repo, active)
    for app, upper, c in todo:
        if c["type"] == "rename" and c["path"] != c["from"] and not c.get("_done"):
            rename(repo, app, c, follow, out, note(c))

    # 4. Now the markers of the emptied directories, then the apps' copies of renamed files.
    for x in late:
        if x[2]["_moved"]: finish_dir(*x)
    for app, upper, c in todo:
        if "_renamed" in c:
            if c["_renamed"]: rm_upper(upper, c["path"])
            rm_whiteout(upper, c["from"])

    # 5. What the apps added or changed. An entry may have moved along with another app's rename.
    for app, upper, c in todo:
        if c.get("_done") or c.get("_renamed") is not None:
            continue
        t, path = c["type"], follow.moved.get((app, c["path"]), c["path"])
        up = os.path.join(upper, path); orig = os.path.join(repo.originals, path)
        if t == "metadata_only":
            if c.get("kind") != "dir":
                repo.journal(app, "drop-noop-copy", path, sha256=c.get("sha256"), changed=c.get("changed")); rm_upper(upper, path)
        elif t == "rename" and c["path"] == c["from"]:   # directory re-created with the same file in it
            repo.journal(app, "drop-noop-copy", path, sha256=c["sha256"]); rm_upper(upper, path)
        elif t in ("new_file", "modified") and is_sidecar(path):
            sidecars[app].to_meta(path, replaces_master_sidecar=(t == "modified"), **note(c))
        elif t in ("new_file", "rename"):                # rename: the source is gone, another app moved it first
            if os.path.lexists(orig):
                out["skipped"].append((app, t, path, "name exists in master")); repo.journal(app, "skip", path, reason="name exists in master"); continue
            repo.journal(app, "ingest", path, sha256=c["sha256"], size=c["size"], source="write layer")
            try:
                repo.copy_in(up, orig)
            except (FileExistsError, NotADirectoryError):   # the app replaced a master file by a directory
                out["skipped"].append((app, t, path, "a file is in the way in master")); repo.journal(app, "skip", path, reason="a file is in the way in master"); continue
            rm_upper(upper, path)
        elif t == "modified":
            dst = os.path.join(repo.root, "derived", c["upper_sha256"], os.path.basename(path))
            repo.journal(app, "derived", path, sha256=c["upper_sha256"], derived_from=c["lower_sha256"], kept_in_write_layer=True, **note(c))
            if not os.path.exists(dst):
                repo.copy_in(up, dst)
        elif t == "new_dir":
            continue
        else:
            out["skipped"].append((app, t, path, "unhandled")); continue
        out["applied"] += 1

    # 6. Sidecars in the write layer whose photo is gone from the master: if somebody renamed the photo there, they
    #    move along, otherwise they leave the view (the copy in meta/ stays).
    for app, a in active.items():
        upper = a["upper"]
        for d, _, files in os.walk(upper):
            for n in files:
                rel = os.path.relpath(os.path.join(d, n), upper)
                if is_sidecar(rel) and not is_held(app, rel):
                    base = os.path.splitext(rel)[0]
                    if not os.path.lexists(os.path.join(repo.originals, base)) and not os.path.lexists(os.path.join(upper, base)) \
                            and os.path.splitext(base)[1] and not os.path.lexists(os.path.join(repo.originals, rel)):
                        if not sidecars[app].follow(rel, follow, lambda new: is_held(app, new)):
                            repo.journal(app, "drop-orphan-sidecar", rel); os.unlink(os.path.join(d, n))
        prune_empty_dirs(upper, repo.originals)
        sidecars[app].remember()
    for app, l in plan["landing"].items():
        idx = repo.load("landing-%s.json" % app)
        for rel in l["gone"]:
            m = idx[rel]["master"]
            if any(c["path"] == m and c["waits"] for c in plan["conflicts"]):
                out["skipped"].append((app, "landing-gone", m, "conflict")); continue
            trash_or_keep(app, m, sha256=idx[rel]["sha256"], via="removed from the app's own library")
            idx[rel]["gone"] = True; out["applied"] += 1
        for rel in l["new"]:
            src = os.path.join(l["dir"], rel); dst_rel = os.path.join("eingang", app, rel); dst = os.path.join(repo.originals, dst_rel)
            h = sha256(src)
            if not os.path.lexists(dst):
                repo.journal(app, "ingest", dst_rel, sha256=h, source="landing"); repo.copy_in(src, dst)
            elif sha256(dst) != h:                       # same content: an interrupted run had already copied it
                out["skipped"].append((app, "landing-new", dst_rel, "name exists in master")); repo.journal(app, "skip", dst_rel, reason="name exists in master"); continue
            idx[rel] = {"sha256": h, "master": dst_rel}; out["applied"] += 1
        repo.save("landing-%s.json" % app, idx)
    repo.save("held.json", held)
    out["resolved"] = [(p, w["conflict"], w["by"]) for p, w in why.items()]
    decisions = repo.load("decisions.json")              # read again: `decide` may have run meanwhile
    done = {c["path"]: c["state"] for c in plan["conflicts"] if not c["waits"]}
    done.update({o["path"]: o["state"] for o in plan["outdated"] if o["state_now"] is None})   # conflict is gone
    left = {p: d for p, d in decisions.items() if done.get(p) != d["state"]}
    if left != decisions:
        repo.save("decisions.json", left)
    repo.journal("-", "apply-end", "-")
    return out


class Sidecars:
    """An app's sidecars and the photos they belong to, remembered by content. Without that memory a photo renamed
    in the master cannot be told from a deleted one, nor a new photo from an earlier one under the same name."""
    def __init__(self, repo, app, upper):
        self.repo, self.app, self.upper, self.name = repo, app, upper, "seen-%s.json" % app
        m = repo.load(self.name); self.photos, self.known = m.get("photos", {}), set(m["master"]) if "master" in m else None
        self.added = None                                # size -> files that were not in the master last time

    def photo(self, rel):
        """Facts about the photo a sidecar belongs to; hashed again only if size or time changed."""
        base = os.path.splitext(rel)[0]
        for root in (self.repo.originals, self.upper):
            p = os.path.join(root, base)
            if os.path.isfile(p):
                st = os.stat(p); old = self.photos.get(rel)
                if old and (old["size"], old["mtime"]) == (st.st_size, st.st_mtime_ns): return old
                return {"sha256": sha256(p), "size": st.st_size, "mtime": st.st_mtime_ns}
        return None

    def to_meta(self, rel, **kw):
        up = os.path.join(self.upper, rel); dst = os.path.join(self.repo.root, "meta", self.app, rel); h = sha256(up)
        now, old = self.photo(rel), self.photos.get(rel)
        if os.path.exists(dst) and sha256(dst) != h and (now or {}).get("sha256") != (old or {}).get("sha256"):
            t = self.repo.trash_path(os.path.join("meta", self.app, rel)); os.makedirs(os.path.dirname(t), exist_ok=True)
            self.repo.journal(self.app, "trash-old-sidecar", rel, to=os.path.relpath(t, self.repo.root), reason="belongs to an earlier photo of that name")
            os.rename(dst, t)
        os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(up, dst + ".pg-tmp"); os.replace(dst + ".pg-tmp", dst)
        self.repo.journal(self.app, "sidecar-to-meta", rel, sha256=h, kept_in_write_layer=True, **kw)
        if now: self.photos[rel] = now

    def follow(self, rel, follower, blocked):
        """The photo of this sidecar is gone. True if it is in the master under a name that is new since the last run
        and the sidecar was moved there."""
        old = self.photos.get(rel)
        if not old or self.known is None: return False
        if self.added is None:
            self.added = {}
            for f in self.listing():
                if f not in self.known: self.added.setdefault(os.path.getsize(os.path.join(self.repo.originals, f)), []).append(f)
        base, ext = os.path.splitext(rel)
        same = [f for f in self.added.get(old["size"], []) if not blocked(f + ext) and not os.path.lexists(os.path.join(self.upper, f + ext))
                and sha256(os.path.join(self.repo.originals, f)) == old["sha256"]]
        if not same: return False
        new = min(same, key=lambda f: (os.path.basename(f) != os.path.basename(base), os.path.dirname(f) != os.path.dirname(base), f)) + ext
        try:
            follower.parents(self.upper, os.path.dirname(new))
            self.repo.journal(self.app, "follow-master-rename", new, **{"from": rel})
            os.rename(os.path.join(self.upper, rel), os.path.join(self.upper, new))
        except OSError as e:
            self.repo.journal(self.app, "not-followed", rel, renamed_to=new, reason=e.strerror); return False
        self.to_meta(new); return True

    def listing(self):
        return [os.path.relpath(os.path.join(d, n), self.repo.originals) for d, _, files in os.walk(self.repo.originals) for n in files if not is_sidecar(n)]

    def remember(self):
        self.repo.save(self.name, {"photos": self.photos, "master": sorted(self.listing())})


class Follower:
    """When one app's rename is carried into the master, what other apps wrote for that photo (a changed version,
    a sidecar) moves along in their write layers. Otherwise it would come back as a new photo at the old path."""
    def __init__(self, repo, apps):
        self.repo, self.apps, self.moved, self.index = repo, apps, {}, {}
        for app, a in apps.items():
            for c in a["changes"]:
                if c.get("_wait"): continue
                if c["type"] == "modified": self.index.setdefault(c["path"], []).append((app, c["path"]))
                elif c["type"] == "new_file" and is_sidecar(c["path"]):
                    self.index.setdefault(os.path.splitext(c["path"])[0], []).append((app, c["path"]))

    def __call__(self, app, src, dst):
        for other, rel in self.index.get(src, []):
            if other == app: continue
            upper = self.apps[other]["upper"]; new = dst + rel[len(src):]
            try:
                self.parents(upper, os.path.dirname(new))
                if os.path.lexists(os.path.join(upper, new)): raise FileExistsError(17, "name taken in the write layer")
                self.repo.journal(other, "follow-rename", new, **{"from": rel}, renamed_by=app)
                os.rename(os.path.join(upper, rel), os.path.join(upper, new)); self.moved[other, rel] = new
            except OSError as e:
                self.repo.journal(other, "not-followed", rel, renamed_to=dst, reason=e.strerror)

    def parents(self, upper, rel):
        """Create directories in the write layer that look like the master's: theirs is what the view shows."""
        if not rel or os.path.isdir(os.path.join(upper, rel)): return
        self.parents(upper, os.path.dirname(rel))
        d = os.path.join(upper, rel); st = os.stat(os.path.join(self.repo.originals, rel))
        os.mkdir(d); os.chown(d, st.st_uid, st.st_gid); os.chmod(d, stat.S_IMODE(st.st_mode)); os.utime(d, ns=(st.st_atime_ns, st.st_mtime_ns))


def rename(repo, app, c, follow, out, note):
    """Provisional rule: a rename by an app is followed in the master. This is the only place that does it, a
    rename policy would go here. Sets c["_renamed"]: True = the app's copy can go, False = it stays."""
    src = os.path.join(repo.originals, c["from"]); dst = os.path.join(repo.originals, c["path"])
    if not os.path.lexists(src):
        if os.path.lexists(dst) and sha256(dst) == c["sha256"]:
            c["_renamed"] = True                         # already there: same rename by another app
        else:
            c["_renamed"] = None                         # another app moved it elsewhere: this copy is taken in as new
        return
    if os.path.lexists(dst):                             # the original stays, the app keeps its copy
        c["_renamed"] = False
        repo.journal(app, "rename-not-possible", c["path"], **{"from": c["from"]}, reason="name exists in master")
        out["skipped"].append((app, "rename", c["path"], "name exists in master, original stays at " + c["from"])); return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    follow(app, c["from"], c["path"])
    repo.journal(app, "rename", c["path"], **{"from": c["from"]}, sha256=c["sha256"], **note)
    os.rename(src, dst); c["_renamed"] = True; out["applied"] += 1


def expected_listing(repo, upper, held=()):
    """Files the merged view must show = lower files not hidden by the write layer + files in the write layer."""
    c = Classifier(repo.originals, upper)
    hidden_files, hidden_dirs, opaque = set(), set(), set()
    upper_files = set()
    for d, dirs, files in os.walk(upper):
        rel_d = os.path.relpath(d, upper); rel_d = "" if rel_d == "." else rel_d
        # opaque markers are only honoured where the last apply left them on purpose (held.json): any
        # other leftover shows up as a difference between this listing and the real view
        if rel_d in held:
            opaque.add(rel_d)
        for n in files + dirs:
            p = os.path.join(d, n); rel = os.path.join(rel_d, n); st = os.lstat(p)
            ov, _ = c.ovl_xattrs(p)
            if c.whiteout_kind(st, ov):
                hidden_files.add(rel); hidden_dirs.add(rel)
                if n in dirs: dirs.remove(n)
            elif stat.S_ISREG(st.st_mode):
                upper_files.add(rel); hidden_dirs.add(rel)
            elif stat.S_ISDIR(st.st_mode):
                hidden_files.add(rel)                    # a directory replaces a master file of that name
    out = set(upper_files)
    for d, dirs, files in os.walk(repo.originals):
        rel_d = os.path.relpath(d, repo.originals); rel_d = "" if rel_d == "." else rel_d
        dirs[:] = [x for x in dirs if os.path.join(rel_d, x) not in hidden_dirs and os.path.join(rel_d, x) not in opaque]
        for n in files:
            rel = os.path.join(rel_d, n)
            if rel not in hidden_files:
                out.add(rel)
    return sorted(out)


def print_conflicts(repo, plan):
    decisions = repo.load("decisions.json")
    for c in plan["conflicts"]:
        o = c["original"] or {}
        print("%s   [state %s]" % (c["path"], c["state"]))
        print("  original    %s  %s bytes  %s\n              %s" % (o.get("sha256", "?")[:16], o.get("size"), o.get("mtime"), o.get("file")))
        for app, d in sorted(c["details"].items()):
            if "sha256" in d:
                print("  %-11s %s%s\n              %s  %d bytes  %s\n              %s" % (app, d["did"], " to " + d["at"] if d["did"] == "rename" else "", d["sha256"][:16], d["size"], d["mtime"], d["file"]))
            else:
                print("  %-11s %s%s%s" % (app, d["did"], " (%s)" % d["at"] if d.get("at", c["path"]) != c["path"] else "", "  " + d["when"] if "when" in d else ""))
        d = decisions.get(c["path"])
        print("  decision    " + ("none" if not d else "%s, recorded %s%s" % (d["take"], d["ts"], "" if d["state"] == c["state"] else "  OUTDATED: made for state %s, will not be used" % d["state"])))
        print("  decide with --path '%s' --state %s --take keep|delete" % (c["path"], c["state"]))
    print("%d open conflict(s)" % len(plan["conflicts"]))


def decide(repo, plan, path, state, take):
    decisions = repo.load("decisions.json")
    if take == "clear":
        if decisions.pop(path, None) is None:
            print("no decision recorded for " + path); return 1
    else:
        c = next((c for c in plan["conflicts"] if c["path"] == path), None)
        if c is None or c["state"] != state:
            print("not recorded: " + ("no open conflict on " + path if c is None else "%s is now in state %s, not %s; list it again" % (path, c["state"], state))); return 1
        decisions[path] = {"take": take, "state": state, "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    repo.save("decisions.json", decisions)
    repo.journal("-", "decision", path, take=take, state=state)
    print("decision on %s withdrawn" % path if take == "clear" else "recorded: %s -> %s (carried out by the next apply)" % (path, take)); return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "apply", "expect", "conflicts", "decide"])
    ap.add_argument("--repo", required=True)
    ap.add_argument("--upper", action="append", default=[])
    ap.add_argument("--watch", action="append", default=[])
    ap.add_argument("--landing", action="append", default=[])
    ap.add_argument("--max-deletes", type=int, default=50)
    ap.add_argument("--confirm-deletes", action="store_true")
    ap.add_argument("--on-conflict", choices=["manual", "keep", "delete"], default="manual")
    ap.add_argument("--path"); ap.add_argument("--state"); ap.add_argument("--take", choices=["keep", "delete", "clear"])
    a = ap.parse_args()
    if a.cmd == "decide" and not (a.path and a.take and (a.state or a.take == "clear")):
        ap.error("decide needs --path, --state and --take")
    repo = Repo(a.repo)
    if a.cmd == "expect":
        app, d = a.upper[0].split("=", 1) if "=" in a.upper[0] else ("", a.upper[0])
        print("\n".join(expected_listing(repo, d, repo.load("held.json").get(app, ())))); return 0
    watch = dict(u.split("=", 1) for u in a.watch)
    uppers = dict(watch, **dict(u.split("=", 1) for u in a.upper))
    landings = dict(u.split("=", 1) for u in a.landing)
    plan = build_plan(repo, uppers, landings, watch)
    if plan["redirects"]:
        msg = "REFUSED, nothing changed for any app: the write layer of %s contains directories renamed under redirect_dir=on (%s). This reconciler does not support that option; do not mount this write layer with another option either, the app would lose files from its view." % (
            " and ".join(plan["redirects"]), ", ".join(p for x in plan["redirects"].values() for p in x[:5]))
        if a.cmd == "apply":
            repo.journal("-", "refused", "-", reason=msg, redirects=plan["redirects"])
        brief = {"deletes": 0, "on_conflict": a.on_conflict, "conflicts": [], "outdated_decisions": [], "redirects": plan["redirects"]}
        print(json.dumps({"plan": brief, "result": {"applied": 0, "skipped": [], "blocked": msg}}, indent=1) if a.cmd == "apply" else msg)
        return 1
    if a.cmd == "conflicts":
        print_conflicts(repo, plan); return 0
    if a.cmd == "decide":
        return decide(repo, plan, a.path, a.state, a.take)
    resolve(repo, plan, a.on_conflict)
    brief = {"deletes": plan["deletes"], "on_conflict": a.on_conflict, "outdated_decisions": plan["outdated"],
             "conflicts": [{k: c[k] for k in ("path", "apps", "state", "take", "by", "waits")} for c in plan["conflicts"]],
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
