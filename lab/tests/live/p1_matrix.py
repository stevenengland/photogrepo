#!/usr/bin/env python3
"""Part 1: the master changes underneath a mounted view that is in use. When is the view right again?

    sudo flock /srv/pglab/scratch/caches.lock ./p1_matrix.py none|drop|swap|swapdrop|gen [seconds]

For every lower (file system, mount options, path the change is made through) one overlay is mounted that
holds one directory per case (operation x view state). All operations are done at once, then every case is
polled. "Right" is computed from the raw layers on disk (whiteouts and upper files applied to the NAS disk),
not from a mount. Per case and per aspect (lookup, listing, content) the first time is printed from which on
the view stayed right, and what was seen before that:
  old = the previous state, error = ESTALE/EIO/ENOENT..., MIX = content that never existed in any version.
"""
import errno, os, shutil, stat, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
P = "/srv/pglab"; DISK = P + "/nasdisk/ext4/live-p1"; UP = P + "/local/ext4/live-p1"; MNT = P + "/scratch/live-mnt"
SAFE = "xino=off,index=off,metacopy=off,redirect_dir=nofollow"
MODE = sys.argv[1]; LIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else {"none": 100}.get(MODE, 12)
NFSRO = "127.0.0.1:%s/nasdisk-ro/ext4" % P
# name: (writer root, lower root or mount spec)
N4, N3, SR, SW = P + "/nas/nfs4-ext4", P + "/nas/nfs3-ext4", P + "/nas/smbro-ext4", P + "/nas/smb-ext4"
D = P + "/nasdisk/ext4"
CRED = "credentials=/etc/pglab/smb.cred,uid=0,gid=0"
LOWERS = {
    "local":                (D, D),
    "nfs4 <disk":           (D, P + "/nas/nfs4ro-ext4"),
    "nfs4 <rw-mount":       (N4, P + "/nas/nfs4ro-ext4"),
    "nfs4 same-mount":      (N4, N4),
    "nfs4-lcnone <disk":    (D, ("nfs", NFSRO, "ro,vers=4.2,nosharecache,lookupcache=none")),
    "nfs4-lcnone <rw-mount": (N4, ("nfs", NFSRO, "ro,vers=4.2,nosharecache,lookupcache=none")),
    "nfs4-noac,lcnone <rw": (N4, ("nfs", NFSRO, "ro,vers=4.2,nosharecache,lookupcache=none,noac")),
    "nfs3 <disk":           (D, ("nfs", NFSRO, "ro,vers=3,nolock,nosharecache")),
    "nfs3 <rw-mount":       (N3, ("nfs", NFSRO, "ro,vers=3,nolock,nosharecache")),
    "nfs3-ac1 <rw-mount":   (N3, ("nfs", NFSRO, "ro,vers=3,nolock,nosharecache,actimeo=1")),
    "nfs3-noac,lcnone <rw": (N3, ("nfs", NFSRO, "ro,vers=3,nolock,nosharecache,noac,lookupcache=none")),
    "smb <disk":            (D, SR),
    "smb <rw-mount":        (SW, SR),
    "smb-nocache <rw":      (SW, ("cifs", "//127.0.0.1/pg-ext4-ro", "ro,vers=3.1.1,nosharesock,cache=none,actimeo=0,acdirmax=0," + CRED)),
}
OPS = ["add", "delete", "rename", "move", "rendir", "edit-same", "edit-grow", "replace"]
STATES = ["unread", "cached", "held", "updir", "whiteout", "changed"]
OLD, NEW, NEWL = b"OLD-" * 3000, b"NEW-" * 3000, b"NEWL" * 9000


def run(cmd): return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
def w(p, b, mode="wb"):
    with open(p, mode) as f: f.write(b)
def is_wh(st): return stat.S_ISCHR(st.st_mode) and st.st_rdev == 0


def model(low, up):
    """merged content of one case directory, computed from the raw layers: relpath -> bytes, 'dir' for directories"""
    out = {}
    def add(root, over):
        for d, dirs, files in os.walk(root):
            r = os.path.relpath(d, root); r = "" if r == "." else r + "/"
            for n in list(dirs):
                st = os.lstat(os.path.join(d, n))
                out[r + n] = "dir"
            for n in files:
                st = os.lstat(os.path.join(d, n))
                if over and is_wh(st):
                    for k in [k for k in out if k == r + n or k.startswith(r + n + "/")]: del out[k]
                else: out[r + n] = open(os.path.join(d, n), "rb").read()
    add(low, False)
    if os.path.isdir(up): add(up, True)
    return out


def observe(root, names, exp, before):
    """-> {aspect: 'ok' or what is wrong}"""
    res = {"lookup": "ok", "listing": "ok", "content": "ok"}
    def bad(k, v):
        if res[k] == "ok" or v in ("MIX",) or res[k] == "old" and v != "old": res[k] = v
    for n in names:
        try: os.stat(os.path.join(root, n)); there = True
        except OSError as e: there = False if e.errno == errno.ENOENT else errno.errorcode.get(e.errno, str(e.errno))
        if there not in (True, False): bad("lookup", there)
        elif there != (n in exp): bad("lookup", "old")
        if "dir" in (exp.get(n), before.get(n)): continue
        try:
            b = open(os.path.join(root, n), "rb").read()
            if n not in exp: bad("content", "old")
            elif b != exp[n]: bad("content", "old" if b in (before.get(n), OLD) else "MIX(%d bytes)" % len(b))
        except OSError as e:
            if n in exp: bad("content", errno.errorcode.get(e.errno, "?"))
            elif e.errno not in (errno.ENOENT, errno.ENOTDIR): bad("content", errno.errorcode.get(e.errno, "?"))
    seen, err = set(), None
    def onerr(e): bad("listing", errno.errorcode.get(e.errno, "?"))
    for d, dirs, files in os.walk(root, onerror=onerr):
        r = os.path.relpath(d, root); r = "" if r == "." else r + "/"
        seen |= {r + x for x in dirs + files}
    if res["listing"] == "ok" and seen != set(exp): bad("listing", "old" if seen == set(before) else "part")
    return res


class Lower:
    def __init__(self, i, name):
        self.i, self.name = i, name; self.slug = "l%02d" % i
        wr, lo = LOWERS[name]
        self.disk = "%s/%s" % (DISK, self.slug); self.own_mnt = None
        self.writer = self.disk.replace(D, wr, 1)
        if isinstance(lo, tuple):
            self.own_mnt = "%s/%s-src" % (MNT, self.slug); os.makedirs(self.own_mnt, exist_ok=True); self.spec = lo
        self.lower = self.disk.replace(D, self.own_mnt or lo, 1)
        self.up, self.wk, self.m = ["%s/%s/%s" % (UP, self.slug, x) for x in ("upper", "work", "m")]
        self.cases = [(o, s) for o in OPS for s in STATES]; self.fds = []; self.errors = []

    def mount(self):
        r = run(["mount", "-t", "overlay", "overlay", "-o", "lowerdir=%s,upperdir=%s,workdir=%s,%s" % (self.lower, self.up, self.wk, SAFE), self.m])
        if r.returncode: raise SystemExit("%s: %s" % (self.name, r.stdout))

    def setup(self):
        for d in (self.disk, self.up, self.wk, self.m): os.makedirs(d)
        for o, s in self.cases:
            c = "%s/%s_%s" % (self.disk, o, s); os.makedirs(c + "/sub"); os.makedirs(c + "/dst")
            w(c + "/keep.jpg", b"keep"); w(c + "/dst/k2.jpg", b"k2"); w(c + "/sub/s.jpg", OLD); w(c + "/sub/t.jpg", OLD)
            if o != "add" or s == "whiteout": w(c + "/f.jpg", OLD)
        if self.own_mnt:
            r = run(["mount", "-t", self.spec[0], "-o", self.spec[2], self.spec[1], self.own_mnt])
            if r.returncode: raise SystemExit("%s: %s" % (self.name, r.stdout))

    def prime(self):
        self.mount(); self.before = {}
        for o, s in self.cases:
            v = "%s/%s_%s" % (self.m, o, s); tgt = "sub/s.jpg" if o == "rendir" else "f.jpg"
            if s in ("updir", "changed", "whiteout"): w(v + "/app.jpg", b"app")
            if s == "updir": w(v + "/sub/app.jpg", b"app"); w(v + "/dst/app.jpg", b"app")
            if s == "changed": w("%s/%s" % (v, tgt), b"APP-" * 500)
            if s == "whiteout": os.unlink("%s/%s" % (v, tgt))
            if s != "unread":
                for d, _, files in os.walk(v):
                    for n in files: open(os.path.join(d, n), "rb").read()
                for n in ("f.jpg", "g.jpg", "dst/f.jpg", "sub2"):
                    try: os.stat(os.path.join(v, n))
                    except OSError: pass
            if s == "held":
                for n in (tgt, "", "sub", "dst"):
                    if os.path.exists(os.path.join(v, n)): self.fds.append(os.open(os.path.join(v, n), os.O_RDONLY))
            self.before[(o, s)] = model(self.path("disk", o, s), self.path("up", o, s))
        time.sleep(1.2)

    def path(self, k, o, s): return "%s/%s_%s" % (getattr(self, k), o, s)

    def change(self):
        for o, s in self.cases:
            c = self.path("writer", o, s); f = c + "/f.jpg"
            try:
                if o == "add": (os.path.exists(f) and os.unlink(f)); w(f, NEW)
                elif o == "delete": os.unlink(f)
                elif o == "rename": os.rename(f, c + "/g.jpg")
                elif o == "move": os.rename(f, c + "/dst/f.jpg")
                elif o == "rendir": os.rename(c + "/sub", c + "/sub2")
                elif o == "edit-same": w(f, NEW, "r+b")
                elif o == "edit-grow": w(f, NEWL, "r+b")
                elif o == "replace": w(c + "/.tmp", NEWL); os.rename(c + "/.tmp", f)
            except OSError as e: self.errors.append("writer: %s_%s: %s" % (o, s, e))

    def swap(self):
        """what a view service does: detach the old overlay (open files keep it alive), mount a new one in its place"""
        if MODE == "gen" and self.lower != self.disk:       # mount the master anew for every generation of the view
            smb = self.name.startswith("smb"); v3 = self.name.startswith("nfs3"); self.gen = "%s/%s-gen" % (MNT, self.slug); os.makedirs(self.gen, exist_ok=True)
            r = run(["mount", "-t", "cifs", "-o", "ro,vers=3.1.1,nosharesock," + CRED, "//127.0.0.1/pg-ext4-ro", self.gen] if smb else
                    ["mount", "-t", "nfs", "-o", "ro,nosharecache," + ("vers=3,nolock" if v3 else "vers=4.2"), NFSRO, self.gen])
            if r.returncode: raise SystemExit("%s: %s" % (self.name, r.stdout))
            self.lower = self.disk.replace(D, self.gen, 1)
        run(["umount", "-l", self.m]); self.mount()

    def poll(self, t0):
        self.exp = {k: model(self.path("disk", *k), self.path("up", *k)) for k in self.cases}
        self.hist = {k: [] for k in self.cases}
        marks = [x for x in (0, 1, 2, 3, 5, 8, 12, 20, 30, 45, 62, 80, 100, 130) if x <= LIMIT]
        for mk in marks:
            time.sleep(max(0, t0 + mk - time.time()))
            for k in self.cases:
                names = sorted(set(self.exp[k]) | set(self.before[k]) | {"f.jpg", "g.jpg"})
                t = time.time() - t0
                self.hist[k].append((t, observe(self.path("m", *k), names, self.exp[k], self.before[k])))

    def verdict(self, k, asp):
        h = [(t, r[asp]) for t, r in self.hist[k]]; bad = [i for i, (t, v) in enumerate(h) if v != "ok"]
        if not bad: return "0"
        kinds = "/".join(dict.fromkeys(v for t, v in h if v != "ok"))
        return "%s %s" % (">%d" % h[-1][0] if bad[-1] == len(h) - 1 else "<%d" % round(h[bad[-1] + 1][0] + .5), kinds)

    def close(self):
        for f in self.fds: os.close(f)
        for m in (self.m, self.own_mnt, getattr(self, "gen", None)):
            if m: run(["umount", m]); run(["umount", "-l", m]) if os.path.ismount(m) else None


def main():
    for d in (DISK, UP): shutil.rmtree(d, ignore_errors=True)
    os.makedirs(MNT, exist_ok=True)
    only = os.environ.get("ONLY"); names = [n for n in LOWERS if not only or only in n]
    L = [Lower(i, n) for i, n in enumerate(names)]
    k0 = run(["sh", "-c", "date +'%Y-%m-%d %H:%M:%S'"]).stdout.strip()
    ex = ThreadPoolExecutor(len(L)); list(ex.map(Lower.setup, L)); os.sync()
    list(ex.map(Lower.prime, L))
    try:
        t0 = time.time()
        for l in L: l.change()
        dt = time.time() - t0
        if MODE in ("drop", "swapdrop"): os.sync(); w("/proc/sys/vm/drop_caches", b"2\n")
        if MODE in ("swap", "swapdrop", "gen"): [l.swap() for l in L]
        t1 = time.time(); print("mode=%s: %d cases on %d lowers; the changes took %.1f s, drop/swap %.2f s; polled for %d s" % (MODE, len(L[0].cases), len(L), dt, t1 - t0 - dt, LIMIT))
        list(ex.map(lambda l: l.poll(t1), L))
        for l in L:
            print("\n== %s" % l.name); [print("   " + e) for e in l.errors]
            okc = 0
            for k in l.cases:
                v = {a: l.verdict(k, a) for a in ("lookup", "listing", "content")}
                if all(x == "0" for x in v.values()): okc += 1; continue
                print("   %-10s %-9s %s" % (k[0], k[1], "  ".join("%s: %s" % (a, x) for a, x in v.items() if x != "0")))
            print("   right at once: %d of %d cases" % (okc, len(l.cases)))
        print("\nkernel log since the start:"); print(run(["sh", "-c", "dmesg --since '%s' | grep -iE 'overlay|nfs|cifs' | sed -E 's/^\\[[^]]*\\] //; s/[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+/<ip>/g' | sort | uniq -c | sort -rn | head -12" % k0]).stdout or "  (nothing)")
    finally:
        for l in L: l.close()
        for d in (DISK, UP): shutil.rmtree(d, ignore_errors=True)


main()
