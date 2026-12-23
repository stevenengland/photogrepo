#!/usr/bin/env python3
"""rd.py - directory renames on an overlay view, redirect_dir=on versus nofollow (lab, run as root).

    rd.py cases   LOWER_PARENT UPPER_PARENT [--extra-opts userxattr] [--case NAME]   part 1
    rd.py under   LOWER_PARENT UPPER_PARENT [--case NAME]    master changes between two mounts
    rd.py recon   LOWER_PARENT UPPER_PARENT RECONCILER_DIR [--case NAME]             part 2
    rd.py ref     LOWER_PARENT UPPER_PARENT [--case NAME]    part 2, reference handling: "keep" (rename
                  stays private to the app) and "apply" (rename carried into the master)

Every action is done twice with rename(2)/unlink/open: on the view, and on a plain copy of the
master (the oracle: what a normal directory would show). "= plain" means the view equals the oracle.
Only directories the script creates (_rd_*) are touched.
"""
import collections, hashlib, json, os, shutil, stat, subprocess, sys

NS = ("trusted.overlay.", "user.overlay.")
TREE = {"2023/05/a.jpg": "A", "2023/05/b.jpg": "B", "2023/05/c.jpg": "C", "2023/05/sub/e.jpg": "E",
        "2023/06/d.jpg": "D", "2024/01/x.jpg": "X"}
BASE_OPTS = "xino=off,index=off,metacopy=off"


def put(root, rel, text):
    p = os.path.join(root, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f: f.write(text)


# ---- actions: name -> list of steps; a step is (op, args)
CASES = collections.OrderedDict([
    ("rename",            [("mv", "2023/05", "2023/05-new")]),
    ("rename-parent-then-nested", [("mv", "2023", "2023-new"), ("mv", "2023-new/05", "2023-new/05-new")]),
    ("rename-nested-then-parent", [("mv", "2023/05", "2023/05-new"), ("mv", "2023", "2023-new")]),
    ("rename-twice",      [("mv", "2023/05", "2023/05-b"), ("mv", "2023/05-b", "2023/05-c")]),
    ("rename-back",       [("mv", "2023/05", "2023/05-b"), ("mv", "2023/05-b", "2023/05")]),
    ("rename-delete-inside",  [("mv", "2023/05", "2023/05-new"), ("rm", "2023/05-new/a.jpg")]),
    ("rename-change-inside",  [("mv", "2023/05", "2023/05-new"), ("write", "2023/05-new/b.jpg", "B2")]),
    ("rename-add-inside",     [("mv", "2023/05", "2023/05-new"), ("write", "2023/05-new/n.jpg", "N")]),
    ("rename-deldir-inside",  [("mv", "2023/05", "2023/05-new"), ("rmtree", "2023/05-new/sub")]),
    ("change-then-rename",    [("write", "2023/05/b.jpg", "B2"), ("mv", "2023/05", "2023/05-new")]),
    ("delete-then-rename",    [("rm", "2023/05/a.jpg"), ("mv", "2023/05", "2023/05-new")]),
    ("rename-then-delete-dir", [("mv", "2023/05", "2023/05-new"), ("rmtree", "2023/05-new")]),
    ("rename-new-dir-at-old", [("mv", "2023/05", "2023/05-new"), ("write", "2023/05/a.jpg", "A-other"), ("write", "2023/05/n.jpg", "N")]),
    ("rename-across-parents", [("mv", "2023/05", "2024/05")]),
    ("rename-into-new-dir",   [("mkdir", "album"), ("mv", "2023/05", "album/may")]),
    ("swap-two-dirs",     [("mv", "2023/05", "2023/t"), ("mv", "2023/06", "2023/05"), ("mv", "2023/t", "2023/06")]),
    ("rename-out-then-delete-parent", [("mv", "2023/05", "2024/05"), ("rmtree", "2023")]),
    ("rename-file-out",   [("mv", "2023/05", "2023/05-new"), ("mv", "2023/05-new/a.jpg", "2024/01/a-out.jpg")]),
    ("rename-file-inside", [("mv", "2023/05", "2023/05-new"), ("mv", "2023/05-new/a.jpg", "2023/05-new/a2.jpg")]),
    ("rename-subdir-inside", [("mv", "2023/05", "2023/05-new"), ("mv", "2023/05-new/sub", "2023/05-new/sub2")]),
])

# what a tool does that answers EXDEV itself with copy + delete (coreutils mv, many file managers)
COPY_CASES = collections.OrderedDict([
    ("copy-mv",             [("cpmv", "2023/05", "2023/05-new")]),
    ("copy-mv-add-inside",  [("cpmv", "2023/05", "2023/05-new"), ("write", "2023/05-new/n.jpg", "N")]),
    ("copy-mv-delete-inside", [("cpmv", "2023/05", "2023/05-new"), ("rm", "2023/05-new/a.jpg")]),
    ("copy-mv-change-inside", [("cpmv", "2023/05", "2023/05-new"), ("write", "2023/05-new/b.jpg", "B2")]),
])

UNDER = collections.OrderedDict([   # change made in the master after the app's rename 2023/05 -> 2023/05-new
    ("file-added-to-old-dir",       [("write", "2023/05/late.jpg", "LATE")]),
    ("file-deleted-from-old-dir",   [("rm", "2023/05/c.jpg")]),
    ("old-dir-renamed-likewise",    [("mv", "2023/05", "2023/05-new")]),
    ("old-dir-renamed-otherwise",   [("mv", "2023/05", "2023/05-other")]),
    ("old-dir-removed",             [("rmtree", "2023/05")]),
    ("parent-renamed",              [("mv", "2023", "2023-other")]),
    ("dir-added-at-new-name",       [("write", "2023/05-new/z.jpg", "Z")]),
])


def do(root, step):
    op, a = step[0], step[1:]
    p = os.path.join(root, a[0])
    try:
        if op == "mv": os.rename(p, os.path.join(root, a[1]))
        elif op == "cpmv": shutil.copytree(p, os.path.join(root, a[1])); shutil.rmtree(p)
        elif op == "rm": os.unlink(p)
        elif op == "rmtree": shutil.rmtree(p)
        elif op == "mkdir": os.makedirs(p)
        elif op == "write": put(root, a[0], a[1])
        return "ok"
    except OSError as e:
        return os.strerror(e.errno).replace("Invalid cross-device link", "EXDEV")


def view(root):
    """path -> content; an unreadable entry is part of the result, not an exception"""
    out = {}
    def rec(d, rel):
        try: names = sorted(os.listdir(d))
        except OSError as e: out[rel + "/"] = "!" + os.strerror(e.errno); return
        if not names and rel: out[rel + "/"] = "(empty dir)"
        for n in names:
            p, r = os.path.join(d, n), os.path.join(rel, n) if rel else n
            try: st = os.lstat(p)
            except OSError as e: out[r] = "!" + os.strerror(e.errno); continue
            if stat.S_ISDIR(st.st_mode): rec(p, r)
            else:
                try: out[r] = open(p).read()
                except OSError as e: out[r] = "!" + os.strerror(e.errno)
    rec(root, "")
    return out


def show(v): return " ".join("%s=%s" % (k, x) for k, x in sorted(v.items())) or "(empty)"


def delta(v, ref):
    if v == ref: return "= plain"
    miss = {k: x for k, x in ref.items() if k not in v}; extra = {k: x for k, x in v.items() if k not in ref}
    ch = {k: x for k, x in v.items() if k in ref and ref[k] != x}
    return "DIFFERS:" + "".join(" %s[%s]" % (n, show(d)) for n, d in (("missing", miss), ("extra", extra), ("other content", ch)) if d)


def upper_list(u):
    out = []
    for d, dirs, files in os.walk(u):
        for n in sorted(dirs + files):
            p = os.path.join(d, n); st = os.lstat(p); rel = os.path.relpath(p, u); x = {}
            for k in os.listxattr(p, follow_symlinks=False):
                for ns in NS:
                    if k.startswith(ns): x[k[len(ns):]] = os.getxattr(p, k, follow_symlinks=False)
            if stat.S_ISCHR(st.st_mode) and st.st_rdev == 0: out.append("whiteout %s" % rel); continue
            t = "dir" if stat.S_ISDIR(st.st_mode) else "file"
            if "redirect" in x: t += " redirect=" + x["redirect"].decode()
            if x.get("opaque") == b"y": t += " OPAQUE"
            if t != "dir": out.append("%s %s" % (t, rel))          # plain dirs are only parents
    return sorted(out, key=lambda s: s.split()[-1])


class Bench:
    def __init__(self, lp, up, name, extra=""):
        self.l = os.path.join(lp, "_rd_" + name); self.u = os.path.join(up, "_rd_" + name); self.extra = extra
        for d in (self.l, self.u): shutil.rmtree(d, ignore_errors=True)
        self.lower = os.path.join(self.l, "repo/originals"); self.upper = self.u + "/upper"; self.work = self.u + "/work"
        self.m = self.u + "/merged"; self.plain = self.u + "/plain"
        for d in (self.upper, self.work, self.m): os.makedirs(d)
        for rel, t in TREE.items(): put(self.lower, rel, t); put(self.plain, rel, t)

    def mount(self, mode):
        o = "lowerdir=%s,upperdir=%s,workdir=%s,%s,redirect_dir=%s%s" % (self.lower, self.upper, self.work, BASE_OPTS, mode, self.extra)
        r = subprocess.run(["mount", "-t", "overlay", "overlay", "-o", o, self.m], capture_output=True, text=True)
        return None if r.returncode == 0 else r.stderr.strip().splitlines()[0].replace(self.m, "<view>")

    def umount(self): subprocess.run(["umount", self.m], check=True)

    def look(self, mode):
        e = self.mount(mode)
        if e: return {"": "!mount: " + e}
        v = view(self.m); self.umount(); return v

    def close(self):
        if os.path.ismount(self.m): self.umount()
        shutil.rmtree(self.l, ignore_errors=True); shutil.rmtree(self.u, ignore_errors=True)


def run_steps(b, steps, mode):
    e = b.mount(mode)
    if e: print("  mount redirect_dir=%s: %s" % (mode, e)); return False
    res = []
    for s in steps:
        r = do(b.m, s); res.append("%s -> %s" % (" ".join(s[:3]), r))
        if r == "ok": do(b.plain, s)
    print("  steps: " + "; ".join(res))
    v = view(b.m); b.umount()
    if v != view(b.plain): print("  while mounted: " + delta(v, view(b.plain)))
    return True


def cases(lp, up, extra, only):
    for name, steps in CASES.items():
        if only and name != only: continue
        print("\n## %s" % name)
        for mode in ("on", "nofollow"):
            b = Bench(lp, up, "case", extra); print(" [redirect_dir=%s]" % mode)
            try:
                if not run_steps(b, steps, mode): continue
                print("  write layer: " + ("; ".join(upper_list(b.upper)) or "(nothing but parent dirs)"))
                ref = view(b.plain)
                print("  remounted %-9s %s" % (mode + ":", delta(b.look(mode), ref)))
                if mode == "on":
                    for other in ("nofollow", "off", "follow"): print("  remounted %-9s %s" % (other + ":", delta(b.look(other), ref)))
            finally: b.close()


def under(lp, up, only):
    for name, steps in UNDER.items():
        if only and name != only: continue
        print("\n## app renamed 2023/05 to 2023/05-new, then in the master: %s" % name)
        b = Bench(lp, up, "under")
        try:
            if not run_steps(b, [("mv", "2023/05", "2023/05-new")], "on"): continue
            before = view(b.plain)
            print("  master steps: " + "; ".join("%s -> %s" % (" ".join(s[:3]), do(b.lower, s)) for s in steps))
            v = b.look("on")
            print("  view before: " + show(before)); print("  view after:  " + show(v))
            gone = sorted(set(before.values()) - set(v.values())); new = sorted(set(v.values()) - set(before.values()))
            print("  content no longer shown: %s; newly shown: %s" % (gone or "none", new or "none"))
        finally: b.close()


def recon(lp, up, rdir, only):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for name, steps, mode in [(n, x, "on") for n, x in CASES.items()] + [(n, x, "nofollow") for n, x in COPY_CASES.items()]:
        if only and name != only: continue
        b = Bench(lp, up, "recon"); print("\n## %s [redirect_dir=%s]" % (name, mode))
        try:
            if not run_steps(b, steps, mode): continue
            repo = os.path.dirname(b.lower); v0 = view(b.plain); m0 = view(b.lower)
            deleted = {k: t for k, t in m0.items() if t not in v0.values() }     # the app no longer shows this content anywhere
            print("  write layer: " + "; ".join(upper_list(b.upper)))
            c = json.loads(subprocess.run([sys.executable, rdir + "/classify_upper.py", "--lower", b.lower, "--upper", b.upper], capture_output=True, text=True, env=env, check=True).stdout)
            for x in c["changes"]: print("  classified: %s" % json.dumps({k: v for k, v in x.items() if k in ("type", "path", "from", "via", "lower_path", "source_exists_in_lower")}))
            for cycle in (1, 2, 3):
                r = subprocess.run([sys.executable, rdir + "/reconcile.py", "apply", "--repo", repo, "--upper", "app=" + b.upper, "--max-deletes", "50"], capture_output=True, text=True, env=env)
                if r.returncode: print("  reconcile rc=%d %s" % (r.returncode, r.stderr.strip().splitlines()[-1:])); break
                res = json.loads(r.stdout)["result"]
                print("  cycle %d: applied=%d skipped=%s" % (cycle, res["applied"], [s[1:] for s in res["skipped"]]))
            jp = repo + "/state/journal.jsonl"
            if os.path.exists(jp):
                for l in open(jp): j = json.loads(l); print("  journal: %s %s%s" % (j["action"], j["path"], " <- " + j["from"] if "from" in j else ""))
            print("  write layer after: " + ("; ".join(upper_list(b.upper)) or "(empty)"))
            m1 = view(b.lower); trash = view(repo + "/trash"); drv = view(repo + "/derived")
            v1 = b.look(mode)
            print("  app's view after the cycles, against what the app had: " + delta(v1, v0))
            ex = subprocess.run([sys.executable, rdir + "/reconcile.py", "expect", "--repo", repo, "--upper", "app=" + b.upper], capture_output=True, text=True, env=env).stdout.split()
            real = [k for k in v1 if not k.endswith("/")]
            print("  listing check of cycle.sh: " + ("ok" if sorted(ex) == sorted(real) else "MISMATCH, cycle.sh would leave the apps stopped"))
            everything = set(m1.values()) | set(trash.values()) | set(drv.values()) | set(view(b.upper).values())
            lost = (set(v0.values()) | set(m0.values())) - everything
            print("  content lost for good: %s" % (sorted(lost) or "none"))
            back = [k for k, t in deleted.items() if t in m1.values() and k in m1]
            print("  deleted by the app: %s; still in originals: %s; in trash: %s" % (sorted(deleted) or "nothing", back or "none", sorted(trash) or "none"))
            print("  shown by the app but trashed in the master: %s" % (sorted(k for k, t in trash.items() if t in v0.values()) or "none"))
            un = {k: t for k, t in v0.items() if t not in m0.values() and t not in m1.values() and t not in drv.values()}
            print("  app content that did not reach the repo: %s" % (show(un) if un else "none"))
        finally: b.close()


# ---- reference handling, to check that the rules written down in RESULTS.md are sufficient
def xget(p, name):
    for ns in NS:
        try: return os.getxattr(p, ns + name, follow_symlinks=False).decode()
        except OSError: pass
def xdel(p, name):
    for ns in NS:
        try: os.removexattr(p, ns + name)
        except OSError: pass
def is_wh(p): st = os.lstat(p); return stat.S_ISCHR(st.st_mode) and st.st_rdev == 0


def reference(b, policy):
    L, U, T = b.lower, b.upper, os.path.join(os.path.dirname(b.lower), "trash"); log = []
    # rule 1: resolve every write-layer path to the master path it stands for
    ent, redirects = [], []                       # (view path, master path or None, kind)
    def walk(rel, low):
        for n in sorted(os.listdir(os.path.join(U, rel))):
            p = os.path.join(U, rel, n); v = os.path.join(rel, n) if rel else n
            lo = None if low is None else (os.path.join(low, n) if low else n)
            if is_wh(p): ent.append((v, lo, "whiteout")); continue
            if not os.path.isdir(p): ent.append((v, lo, "file")); continue
            r = xget(p, "redirect")
            if r is not None:
                lo = r.lstrip("/") if r.startswith("/") else os.path.join(low, r)
                redirects.append((v, lo)); walk(v, lo); continue
            if xget(p, "opaque") == "y":
                ent.append((v, lo, "opaque")); walk(v, None if lo and os.path.lexists(os.path.join(L, lo)) else lo); continue
            walk(v, lo)
    walk("", "")
    # rule 2: a master file that is still shown through a redirect is never deleted by a whiteout or opaque dir
    # at or above the redirect's source (a whiteout BELOW the source is a real delete)
    shown = [lo for _, lo in redirects]
    def protected(f, lo): return any(f.startswith(s + "/") and (s == lo or s.startswith(lo + "/")) for s in shown)
    def trash(f): d = os.path.join(T, f); os.makedirs(os.path.dirname(d), exist_ok=True); os.rename(os.path.join(L, f), d); log.append("trash " + f)
    leftovers = []
    for v, lo, kind in ent:
        if kind == "file": continue
        up, lp = os.path.join(U, v), os.path.join(L, lo) if lo else None
        if lp and os.path.isdir(lp):
            fs = [os.path.relpath(os.path.join(d, n), L) for d, _, ff in os.walk(lp) for n in ff]
            for f in fs:
                if not protected(f, lo): trash(f)
            for d, _, _ in os.walk(lp, topdown=False):
                if not os.listdir(d): os.rmdir(d)
        elif lp and os.path.lexists(lp): trash(lo)
        if lp and os.path.lexists(lp): leftovers.append((v, kind))       # rule 3: the marker stays while it hides something
        elif kind == "whiteout": os.unlink(up)
        else: xdel(up, "opaque")
    if policy == "apply":
        tmp = []
        for i, (v, lo) in enumerate(sorted(redirects, key=lambda r: -r[1].count("/"))):
            os.rename(os.path.join(L, lo), os.path.join(L, ".rd-tmp-%d" % i)); tmp.append((v, i, lo))
        for v, i, lo in sorted(tmp, key=lambda r: r[0].count("/")):
            os.makedirs(os.path.dirname(os.path.join(L, v)), exist_ok=True); os.rename(os.path.join(L, ".rd-tmp-%d" % i), os.path.join(L, v)); xdel(os.path.join(U, v), "redirect"); log.append("rename %s <- %s" % (v, lo))
        for v, kind in leftovers:
            if kind == "whiteout":
                os.unlink(os.path.join(U, v))
                for d, _, _ in os.walk(os.path.join(L, v), topdown=False):   # what is left of a deleted dir is empty by now
                    if not os.listdir(d): os.rmdir(d)
            else: xdel(os.path.join(U, v), "opaque")
    # rule 4: new files go to the master path that shows up at the app's path; no such path -> stay, reported
    for v, lo, kind in ent:
        if kind != "file": continue
        dst = v if policy == "apply" else lo
        if dst is None: log.append("stays in write layer (its master path is taken) " + v); continue
        if os.path.lexists(os.path.join(L, dst)): log.append("changed copy stays, original untouched " + v); continue
        os.makedirs(os.path.dirname(os.path.join(L, dst)), exist_ok=True); shutil.copy2(os.path.join(U, v), os.path.join(L, dst)); os.unlink(os.path.join(U, v)); log.append("ingest %s as %s" % (v, dst))
    # rule 5: never remove a directory that carries a redirect; plain empty parents may go
    for d, _, _ in os.walk(U, topdown=False):
        if d != U and not os.listdir(d) and xget(d, "redirect") is None and xget(d, "opaque") is None and os.path.isdir(os.path.join(L, os.path.relpath(d, U))): os.rmdir(d)
    return log


def ref(lp, up, only):
    for name, steps in CASES.items():
        if only and name != only: continue
        print("\n## %s" % name)
        for policy in ("keep", "apply"):
            b = Bench(lp, up, "ref"); print(" [renames: %s]" % policy)
            try:
                if not run_steps(b, steps, "on"): continue
                v0 = view(b.plain); m0 = view(b.lower)
                print("  actions: " + ("; ".join(reference(b, policy)) or "none")); again = reference(b, policy)
                again = [x for x in again if not x.startswith(("changed copy", "stays"))]
                print("  second run: " + ("; ".join(again) or "nothing to do"))
                print("  write layer after: " + ("; ".join(upper_list(b.upper)) or "(empty)"))
                mode = "on" if policy == "keep" else "nofollow"
                print("  app's view (%s): %s" % (mode, delta(b.look(mode), v0)))
                m1 = view(b.lower); print("  master: " + show(m1))
                lost = (set(m0.values()) | set(v0.values())) - set(m1.values()) - set(view(os.path.dirname(b.lower) + "/trash").values()) - set(view(b.upper).values())
                wrong = [k for k, t in m0.items() if t in v0.values() and t not in m1.values()]
                print("  lost: %s; shown by the app but gone from originals: %s" % (sorted(lost) or "none", wrong or "none"))
            finally: b.close()


def other(lp, up):
    """a second app with its own write layer (sidecar, delete) while the first app's rename is applied to the master"""
    b = Bench(lp, up, "other"); print("\n## second app: sidecar for 2023/05/a.jpg, 2023/05/c.jpg deleted; then the master directory is renamed to 2023/05-new")
    try:
        run_steps(b, [("write", "2023/05/a.jpg.xmp", "XMP"), ("rm", "2023/05/c.jpg")], "nofollow")
        print("  view before: " + show(b.look("nofollow"))); do(b.lower, ("mv", "2023/05", "2023/05-new")); print("  view after:  " + show(b.look("nofollow")))
        print("  write layer: " + "; ".join(upper_list(b.upper)))
    finally: b.close()


def main():
    a = sys.argv[1:]; only = extra = None
    if "--case" in a: i = a.index("--case"); only = a[i + 1]; del a[i:i + 2]
    if "--extra-opts" in a: i = a.index("--extra-opts"); extra = "," + a[i + 1]; del a[i:i + 2]
    {"cases": lambda: cases(a[1], a[2], extra or "", only), "under": lambda: under(a[1], a[2], only), "recon": lambda: recon(a[1], a[2], a[3], only), "other": lambda: other(a[1], a[2]), "ref": lambda: ref(a[1], a[2], only)}[a[0]]()


if __name__ == "__main__":
    main()
