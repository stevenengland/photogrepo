#!/usr/bin/env python3
"""rclone 3b: a change is made in the master while the app's view is mounted. When is the view right?

  sudo ./rclone_3b_freshness.py nodrop     all runs that never drop the kernel caches (at the same time, shared lock)
  sudo ./rclone_3b_freshness.py drop       the others, one by one, and five repetitions of the best of them
  sudo ./rclone_3b_freshness.py N          only run number N
swap = a new overlay with the same write layer is moved beneath the mounted one, then the old one is detached
(tests/live/swapview.py). gen = the same, but on a freshly started second rclone mount.

Every (operation x view state) pair has its own small tree and its own mounted view. "Right" = listing and
content of the view equal what a freshly mounted overlay shows that uses the NAS disk itself as lower and a
copy of the same write layer. So "right" includes that the app's own delete or edit still wins.
Cell: seconds after the change until the view was right | STALE (still the old state at the end of the
polling) | WRONG CONTENT (neither old nor new) | ESTALE, ERR [errno] (the view returns errors). A trailing o/n/E is what a file handle opened before the change
returns afterwards: old content, new content, error (dir-held-open: listing of the open directory).
"""
import os, re, shutil, subprocess, sys, time, fcntl
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../live")); sys.dont_write_bytecode = True
PG = "/srv/pglab"; TREE = PG + "/nasdisk/ext4/rclone-lab"; MNT = "/mnt/pglab"; CONF = "/etc/pglab/rclone.conf"
ID = sys.argv[1] if len(sys.argv) > 1 else "x"
W = PG + "/local/ext4/rclone_3b_" + ID; SOCK = PG + "/scratch/rclone-3b%s.sock" % ID; LOCK = PG + "/scratch/caches.lock"
OPT = "xino=off,index=off,metacopy=off,redirect_dir=nofollow"
OPS = ["add", "delete", "rename", "move", "rename-dir", "edit-inplace", "edit-samesize", "edit-tmp-rename"]
STATES = ["never-read", "cached", "held-open", "dir-held-open", "parent-in-upper", "deleted-by-app", "changed-by-app"]
POLL = [0, .5, 1, 1.5, 2, 3, 5, 8]


def sh(*a, check=True):
    r = subprocess.run(a, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if check and r.returncode: raise RuntimeError("%s: %s" % (a, r.stdout))
    return r.stdout.strip()


def put(p, s, old=True):
    with open(p, "w") as f: f.write(s)
    if old: os.utime(p, (time.time() - 3600,) * 2)


def rmount(name, *opts):
    m = MNT + "/" + name; os.makedirs(m, exist_ok=True)
    subprocess.run(["rclone", "mount", "pgnas:" + TREE, m, "--config", CONF, "--allow-other", *opts, "--daemon"],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return m


def rumount(m): sh("umount", m); os.rmdir(m)


def ovl(kind, lower, up, m):
    for d in (up + "/upper", up + "/work", m): os.makedirs(d, exist_ok=True)
    o = "lowerdir=%s,upperdir=%s/upper,workdir=%s/work" % (lower, up, up)
    if kind == "fuse": sh("fuse-overlayfs", "-o", o, m)
    else: sh("mount", "-t", "overlay", "overlay", "-o", o + "," + OPT, m)


def snap(root):
    out, err = {}, []
    def rec(d, rel):
        try: ents = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError as e: err.append(e.errno); return
        for e in ents:
            p = rel + e.name
            try:
                if e.is_dir(follow_symlinks=False): out[p + "/"] = None; rec(e.path, p + "/")
                else:
                    with open(e.path) as f: out[p] = f.read()
            except OSError as x: err.append(x.errno)
    rec(root, "")
    return out, err


def change(base, op):
    f = base + "/d/F"
    if op == "add": put(base + "/d/NEW", "brand new", False)
    elif op == "delete": os.unlink(f)
    elif op == "rename": os.rename(f, base + "/d/F-renamed")
    elif op == "move": os.rename(f, base + "/e/F")
    elif op == "rename-dir": os.rename(base + "/d", base + "/d-renamed")
    elif op == "edit-inplace":
        put(f, "edited in the master, longer", False)
    elif op == "edit-samesize": put(f, "ORIG-F", False)
    elif op == "edit-tmp-rename": put(base + "/d/F.tmp", "edited in the master via tmp", False); os.rename(base + "/d/F.tmp", f)


def run(title, lopts, kind, src, method, poll, brief=False):
    fr = "fresh" + ID; root = TREE + "/" + fr; shutil.rmtree(root, ignore_errors=True); shutil.rmtree(W, ignore_errors=True); os.makedirs(W)
    cases = [(o, s) for o in OPS for s in STATES]
    for o, s in cases:
        b = "%s/%s.%s" % (root, o, s); os.makedirs(b + "/d"); os.makedirs(b + "/e")
        put(b + "/d/F", "orig-F"); put(b + "/d/K", "keep"); put(b + "/e/E", "other")
    sh("chown", "-R", "pglab:pglab", root)
    try: os.unlink(SOCK)
    except OSError: pass
    ro = [] if src == "same" else ["--read-only"]
    low = rmount("t-3b" + ID, *ro, "--rc", "--rc-no-auth", "--rc-addr", "unix://" + SOCK, *lopts)
    chg = {"nas": TREE, "same": low}.get(src) or rmount("t-3brw" + ID)
    if src == "rw": list(os.walk(chg + "/" + fr))
    fds = {}; res = {}; exp = {}
    for c in cases:
        n = "%s.%s" % c; m = W + "/" + n + "/m"; ovl(kind, low + "/" + fr + "/" + n, W + "/" + n, m)
        if c[1] != "never-read": snap(m)
        if c[1] == "held-open": fds[c] = os.open(m + "/d/F", os.O_RDONLY); os.read(fds[c], 3)
        if c[1] == "dir-held-open": fds[c] = os.open(m + "/d", os.O_RDONLY); os.listdir(fds[c])
        if c[1] == "parent-in-upper": put(m + "/d/APP", "app file")
        if c[1] == "deleted-by-app": os.unlink(m + "/d/F")
        if c[1] == "changed-by-app": open(m + "/d/F", "a").write(" + app edit")
    for c in cases:
        n = "%s.%s" % c; change(chg + "/" + fr + "/" + n, c[0])
    t0 = time.time()
    for c in cases:                                   # reference: fresh overlay, NAS disk as lower, copy of the write layer
        n = "%s.%s" % c; e = W + "/" + n + "/exp"; os.makedirs(e); sh("cp", "-a", W + "/" + n + "/upper", e + "/upper")
        ovl("kernel", root + "/" + n, e, e + "/m"); exp[c] = snap(e + "/m")[0]; sh("umount", e + "/m")
    rc = lambda *a: sh("rclone", "rc", "--unix-socket", SOCK, *a, check=False).replace("\n", "").replace("\t", "")
    t0 = time.time(); note = ""
    for step in method:
        if step in ("drop2", "drop3"): open("/proc/sys/vm/drop_caches", "w").write(step[-1])
        elif step == "sighup": sh("pkill", "-HUP", "-f", "rclone mount pgnas:%s %s " % (TREE, low))
        elif step in ("refresh-dirs", "forget-dirs"):
            ds = ["%s/%s.%s%s" % (fr, o, s, x) for o, s in cases for x in ("", "/d", "/e", "/d-renamed") if x != "/d-renamed" or o == "rename-dir"]
            for i in range(0, len(ds), 40): note = rc("vfs/" + step.split("-")[0], *["dir%d=%s" % (k + 1, d) for k, d in enumerate(ds[i:i + 40])])[:140]
        elif step == "refresh-recursive": note = rc("vfs/refresh", "dir=" + fr, "recursive=true")[:140]
        elif step == "forget-files":
            fs = [fr + "/%s.%s/d/F" % c for c in cases]
            for i in range(0, len(fs), 40): note = rc("vfs/forget", *["file%d=%s" % (k + 1, d) for k, d in enumerate(fs[i:i + 40])])[:140]
        elif step == "view-remount":
            for c in cases:
                n = "%s.%s" % c; m = W + "/" + n + "/m"
                if c not in fds: sh("umount", m)
                else: sh("umount", "-l", m)
                ovl(kind, low + "/" + fr + "/" + n, W + "/" + n, m)
        elif step in ("swap", "gen"):
            import swapview
            if step == "gen": old, low = low, rmount("t-3bg" + ID, *lopts, "--read-only"); note = "new rclone mount after %.2f s" % (time.time() - t0)
            for c in cases:
                n = "%s.%s" % c; swapview.swap(W + "/" + n + "/m", low + "/" + fr + "/" + n, W + "/" + n + "/upper", W + "/" + n + "/work")
            if step == "gen": sh("umount", "-l", old); os.rmdir(old)
    dt = time.time() - t0
    for p in poll:
        d = t0 + dt + p - time.time()
        if d > 0: time.sleep(d)
        for c in cases:
            if c in res and res[c][0] == "ok": continue
            got, err = snap(W + "/%s.%s/m" % c)
            if not err and got == exp[c]: res[c] = ("ok", max(0, time.time() - t0))
            elif err: res[c] = ("ESTALE" if 116 in err else "ERR %s" % sorted(set(err)), 0)
            else:
                f = [got.get(x) for x in ("d/F", "e/F", "d/F-renamed", "d-renamed/F") if x in got]
                known = ("orig-F", "orig-F + app edit", exp[c].get("d/F"))
                res[c] = ("STALE" if all(x in known for x in f) else "WRONG CONTENT %r" % f[0], 0)
        if p >= 3 and all(r[0] == "ok" for r in res.values()): break
    cell = {}
    for c in cases:
        r = res[c]; s = "%.1f" % r[1] if r[0] == "ok" else r[0]
        # a view can be right first and break later (a second look after everything settled)
        got, err = snap(W + "/%s.%s/m" % c)
        if r[0] == "ok" and (err or got != exp[c]): s += " then " + ("ESTALE" if 116 in err else "wrong")
        if c in fds:
            if c[1] == "dir-held-open":
                try: os.listdir(fds[c]); s += " ok"
                except OSError: s += " E"
            else:
              try: os.lseek(fds[c], 0, 0); b = os.read(fds[c], 100).decode(); s += " " + ("o" if b == "orig-F" else "n")
              except OSError: s += " E"
            os.close(fds[c])
        cell[c] = s
    for c in cases: sh("umount", W + "/%s.%s/m" % c)
    if src == "rw": rumount(chg)
    rumount(low); shutil.rmtree(W); shutil.rmtree(root)
    if brief:
        bad = ["%s/%s: %s" % (*c, cell[c]) for c in cases if res[c][0] != "ok" or "then" in cell[c]]
        print("- %d of %d cells right, slowest %.1f s%s" % (len(cases) - len(bad), len(cases), max(r[1] for r in res.values()), "; not right: " + "; ".join(bad) if bad else "")); return
    print("\n#### %s; changed %s; refresh: %s (steps took %.1f s%s)\n" % (title, {"nas": "on the NAS disk", "rw": "through a second rw rclone mount", "same": "through the lower mount itself"}[src], " + ".join(method) or "none", dt, ", " + ("" if note.startswith("new") else "rc: ") + note if note else ""))
    print("| operation | " + " | ".join(STATES) + " |\n|" + "---|" * (len(STATES) + 1))
    for o in OPS: print("| %s | " % o + " | ".join(cell[o, s] for s in STATES) + " |")
    sys.stdout.flush()


LONG = ["--dir-cache-time", "87600h"]
RUNS = [
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", [], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-dirs"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-recursive"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-dirs", "drop2"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-dirs", "drop3"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["forget-dirs"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["forget-files"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["forget-dirs", "drop2"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["sighup", "view-remount"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "rw", ["refresh-dirs", "drop2"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "same", [], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "same", ["drop2"], POLL),
    ("kernel overlay, dir-cache-time 5s, attr-timeout 1h", ["--dir-cache-time", "5s", "--attr-timeout", "1h"], "kernel", "nas", [], POLL + [12]),
    ("kernel overlay, dir-cache-time 5s, attr-timeout 1h", ["--dir-cache-time", "5s", "--attr-timeout", "1h"], "kernel", "nas", ["drop2"], POLL + [12]),
    ("fuse-overlayfs, dir-cache-time 5s", ["--dir-cache-time", "5s"], "fuse", "nas", [], POLL + [12, 20]),
    ("fuse-overlayfs, dir-cache-time 87600h", LONG, "fuse", "nas", ["refresh-dirs"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-dirs", "swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["refresh-recursive", "swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["sighup", "swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "nas", ["gen"], POLL),
    ("kernel overlay, dir-cache-time 87600h", LONG, "kernel", "rw", ["gen"], POLL),
    ("kernel overlay, dir-cache-time 87600h, attr-timeout 0s", LONG + ["--attr-timeout", "0s"], "kernel", "nas", ["refresh-dirs", "swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h, attr-timeout 0s", LONG + ["--attr-timeout", "0s"], "kernel", "rw", ["refresh-dirs", "swap"], POLL),
    ("kernel overlay, dir-cache-time 87600h, attr-timeout 0s", LONG + ["--attr-timeout", "0s"], "kernel", "nas", ["refresh-dirs", "drop2"], POLL),
]
drops = lambda r: any(x.startswith("drop") for x in r[4])
def start(i): return subprocess.Popen([sys.executable, os.path.abspath(__file__), str(i)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


if __name__ == "__main__":
    n = sys.argv[1]
    if n not in ("nodrop", "drop"):
        rep = n.startswith("rep"); r = RUNS[int(n[3:].split("_")[0] if rep else n)]
        with open(LOCK, "a") as l:
            fcntl.flock(l, fcntl.LOCK_EX if drops(r) else fcntl.LOCK_SH); run(*r, brief=rep)
        sys.exit()
    print(sh("rclone", "version").split("\n")[0] + ", kernel " + os.uname().release); print(__doc__.split("\n\n", 2)[2]); sys.stdout.flush()
    todo = [i for i, r in enumerate(RUNS) if drops(r) == (n == "drop")]; k = 1 if n == "drop" else 6
    for g in range(0, len(todo), k):
        for p in [start(i) for i in todo[g:g + k]]: print(p.communicate()[0], end=""); sys.stdout.flush()
    for i in ([24] if n == "drop" else [20, 22]):
        print("\n#### run %d (%s) five more times\n" % (i, " + ".join(RUNS[i][4]))); sys.stdout.flush()
        for j in range(5): print(start("rep%d_%d" % (i, j)).communicate()[0], end=""); sys.stdout.flush()
