#!/usr/bin/env python3
"""Random operations in the master and in two apps with own names, checked against a model that shares no code with names.py.
    sudo ./soak.py SEED ROUNDS [local|nfs4|rclone] [trusted|user]
App S has policy "stable" (like Immich), app F "follow" (like PhotoPrism). After every round:
  master   exactly the files the model expects: a rename in an app must never show up here
  views    every living photo exactly once, right content. S: the name it always had, unless S itself renamed it. F: the master's name,
           unless F itself renamed it. A name that another photo had in that app is not given out again
  kept     every content any app ever wrote or deleted is still somewhere in the repo
  layer    the table read back from the names layer equals the state file"""
import hashlib, os, random, re, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H + "/../../names", H + "/../live"]
import names, swapview
seed, rounds = int(sys.argv[1]), int(sys.argv[2]); kind = sys.argv[3] if len(sys.argv) > 3 else "local"; ns = sys.argv[4] if len(sys.argv) > 4 else "trusted"
R = random.Random(seed); P = "/srv/pglab"; W = tempfile.mkdtemp(prefix="names-soak-", dir=P + "/local/ext4"); os.chmod(W, 0o755); APPS = ("S", "F")
NAS = tempfile.mkdtemp(prefix="names-soak-", dir=P + "/nasdisk/ext4"); os.chmod(NAS, 0o755); T = os.path.basename(NAS); mounts = []; procs = []
OPT = "xino=off,index=off,userxattr" if ns == "user" else swapview.OPTS
if kind == "nfs4": RW = P + "/nas/nfs4-ext4/" + T
elif kind == "rclone":
    RW = "/mnt/pglab/%s-rw" % T; RD = "/mnt/pglab/%s-rd" % T; shutil.chown(NAS, "pglab"); base = ["rclone", "mount", "pgnas:" + NAS]; tail = "--config=/etc/pglab/rclone.conf --allow-other --default-permissions --contimeout 5s --timeout 10s --low-level-retries 2".split()
    for at, o in ((RW, "--vfs-cache-mode off --dir-cache-time 100ms"), (RD, "--read-only --umask 022 --dir-cache-time 87600h --attr-timeout 0s --rc --rc-no-auth --rc-addr unix://%s/rc.sock" % W)):
        os.makedirs(at); procs.append(subprocess.Popen(base + [at] + tail + o.split(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)); mounts.append(at)
        for _ in range(100):
            if os.path.ismount(at): break
            assert procs[-1].poll() is None, "rclone did not mount " + at
            time.sleep(.1)
else: RW = NAS
O = RW + "/originals/"; os.makedirs(O, exist_ok=True); APPDIR = {a: "%s/view-%s" % (W, a) for a in APPS}; [os.makedirs(d) for d in APPDIR.values()]
gen = 0; stats = {}; fails = []; made = {}; may_go = set(); cnt = 0
def fail(r, m): fails.append(m); print("  FAIL round %s: %s" % (r, m[-900:]), flush=True)
trace = []
def st(k): trace.append((r, k)); stats[k] = stats.get(k, 0) + 1
def new(who):
    global cnt; cnt += 1; b = ("%s %d %d " % (who, seed, cnt)).encode() + bytes(R.randrange(256) for _ in range(R.randrange(20, 3000))); made[b] = who; return b
def wr(p, b): os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(b)
def tree(root):
    out = {}
    for d, _, fs in os.walk(root):
        for n in fs: p = os.path.join(d, n); out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out
class Ph:                                                # a photo as the model knows it
    def __init__(s, m, c): s.m, s.c, s.n, s.v, s.x, s.own, s.held = m, c, {}, {}, {}, set(), set()
ph = []; had = {a: {} for a in APPS}                     # app -> name -> photo that had it
DIRS = ["2023", "2023/07", "2024/trip", "in", "Straße äöü"]
def fresh_name(tag): return "%s/%s%d.jpg" % (R.choice(DIRS), tag, R.randrange(10**6))
def lower():
    if kind == "nfs4":
        m = "%s/nfs%d" % (W, gen); os.makedirs(m); subprocess.run(["mount", "-t", "nfs", "-o", "ro,vers=4.2,nosharecache", "127.0.0.1:%s/nasdisk-ro/ext4" % P, m], check=True); mounts.append(m); return "%s/%s/originals" % (m, T)
    if kind == "rclone": subprocess.run(["curl", "-fsS", "-X", "POST", "--unix-socket", W + "/rc.sock", "http://localhost/vfs/refresh?recursive=true"], check=True, stdout=subprocess.DEVNULL); return RD + "/originals"
    return NAS + "/originals"
N = names.Names(RW, W + "/names.json", {"S": {"policy": "stable", "owner": (1000, 1000)}, "F": {"policy": "follow"}}, ns)
def cycle(r):
    global gen; old = gen; gen += 1; t = time.time(); up = lambda a, g: "%s/%s-u%d" % (W, a, g); la = lambda a, g: "%s/%s-names%d" % (W, a, g)
    try: N.cycle({a: up(a, old) if old else None for a in APPS}, {a: (la(a, gen), up(a, gen)) for a in APPS})
    except Exception as e: import traceback; fail(r, traceback.format_exc()); return False
    tm.append(time.time() - t); lo = lower()
    for a in APPS:
        os.makedirs("%s/%s-w%d" % (W, a, gen)); swapview.swap(APPDIR[a], la(a, gen) + "::" + lo, up(a, gen), "%s/%s-w%d" % (W, a, gen), OPT)
        if old: [shutil.rmtree("%s/%s-%s%d" % (W, a, x, old)) for x in ("u", "names", "w")]
        t_ = {p: m for p, (m, i) in names.read_layer(la(a, gen), ns).items()}; s_ = {p: N.st["photos"][i]["m"] for i, p in N.st["apps"][a]["names"].items()}
        if t_ != s_: fail(r, "names layer and state file differ for " + a)
    if kind == "nfs4" and old: subprocess.run(["umount", "-l", "%s/nfs%d" % (W, old)]); mounts.remove("%s/nfs%d" % (W, old))
    return True
tm = []
def check(r):
    M = {p.m: p.c for p in ph if p.m}; got = tree(O)
    if got != M: fail(r, "master differs: missing %s, extra %s, content %s" % (sorted(set(M) - set(got))[:4], sorted(set(got) - set(M))[:4], [p for p in M if p in got and got[p] != M[p]][:4]))
    for a in APPS:
        v = tree(APPDIR[a]); exp = {}
        for p in ph:
            if not p.m or a in p.held: continue
            want = p.n.get(a); c = p.v.get(a, p.c)
            if a == "F" and a not in p.own and want and want != p.m: want = None
            if want is None:                             # first time here (or following): the master's name, or a numbered one if the name was taken
                hits = [q for q, b in v.items() if b == c and q not in exp]; r_, e = os.path.splitext(p.m); ok = [q for q in hits if q == p.m or q in had[a] and had[a][q].c == p.c or re.fullmatch(re.escape(r_) + r" \(\d+\)" + re.escape(e), q)]
                if not ok: fail(r, "%s: %s not in the view under a name like that (has %s)" % (a, p.m, hits[:3])); continue
                want = p.m if p.m in ok else ok[0]; prev = had[a].get(p.m)
                if want != p.m and want not in had[a] and (prev is None or prev is p) and p.m not in exp and not any(x.n.get(a) == p.m for x in ph if x is not p): fail(r, "%s: numbered name without need: %s" % (a, want))
                if want != p.m: st("numbered name because the plain one belonged to another photo")
                if had[a].get(want) not in (None, p) and had[a][want].c != p.c: fail(r, "%s: name %s given to a second photo" % (a, want))
                p.n[a] = want
            had[a][want] = p; exp[want] = c
            if a in p.x: exp[want + ".xmp"] = p.x[a]
        if exp != v: fail(r, "view %s differs: missing %s, extra %s, content %s" % (a, sorted(set(exp) - set(v))[:4], sorted(set(v) - set(exp))[:4], [p for p in exp if p in v and v[p] != exp[p]][:4]))
    have = set(); [have.update(tree(RW + "/" + d).values()) for d in ("originals", "trash", "derived", "meta")]
    lost = [b[:20] for b in made if b not in have and b not in may_go]
    if lost: fail(r, "lost: %s" % lost[:4])
def master_op(busy):
    f = [p for p in ph if p.m and p not in busy]; o = R.choice("add add delete rename rename move rendir replace reuse back".split())
    if o == "add": m = fresh_name("m"); p = Ph(m, new("master")); wr(O + m, p.c); ph.append(p); busy.add(p)
    elif not f: return
    elif o == "delete": p = R.choice(f); os.unlink(O + p.m); may_go.update([p.c, *p.x.values()]); p.m = None; busy.add(p); gone(p)
    elif o in ("rename", "move"): p = R.choice(f); q = fresh_name("r") if o == "rename" else R.choice(DIRS) + "/moved%d/%s" % (cnt, os.path.basename(p.m)); os.makedirs(os.path.dirname(O + q), exist_ok=True); os.rename(O + p.m, O + q); p.m = q; busy.add(p)
    elif o == "rendir":
        d = R.choice(DIRS[1:]); g = [p for p in ph if p.m and p.m.startswith(d + "/")]; q = "%s-%d" % (d, R.randrange(10**6))
        if not g or any(p in busy for p in g): return
        os.rename(O + d, O + q); busy.update(g)
        for p in g: p.m = q + p.m[len(d):]
    elif o == "replace": p = R.choice(f); may_go.add(p.c); p.c = new("master"); wr(O + p.m, p.c); busy.add(p)
    elif o == "reuse":                                   # another photo takes the name of a deleted one at once
        p = R.choice(f); q = fresh_name("r"); os.makedirs(os.path.dirname(O + q), exist_ok=True); os.rename(O + p.m, O + q); m = p.m; p.m = q; x = Ph(m, new("master")); wr(O + m, x.c); ph.append(x); busy.update([p, x])
        # the reconciler compares by name first: the new content under the old name is a new version of the old photo, and the moved file a new one
        p.m, x.m = m, q; p.c, x.c = x.c, p.c
    elif o == "back":
        g = [p for p in ph if not p.m and p not in busy and not p.v and p.c not in {x.c for x in ph if x is not p}]
        if not g: return
        p = R.choice(g); p.m = fresh_name("b"); wr(O + p.m, p.c); busy.add(p)
        p.n = {a: n for a, n in p.n.items() if a == "S"}; p.own.discard("F"); p.x = {}
    st("master " + o)
def gone(p):
    p.v = {}; p.x = {}; p.held = set()
    p.own.discard("F")
def app_op(a, busy):
    V = APPDIR[a] + "/"; f = [p for p in ph if p.m and p not in busy and a in p.n and a not in p.held]; o = R.choice("delete rename rename move upload edit renameedit touch sidecar mvdir conflict copy".split())
    if o == "upload": n = fresh_name(a.lower()); p = Ph(n, new(a)); wr(V + n, p.c); p.n[a] = n; ph.append(p); busy.add(p); had[a][n] = p; st("app upload"); return
    if not f: return
    p = R.choice(f); n = p.n[a]; c = p.v.get(a, p.c)
    if o == "delete":
        if any(b in p.v for b in APPS if b != a): return
        os.unlink(V + n); a in p.x and os.unlink(V + n + ".xmp"); p.m = None; gone(p)
    elif o in ("rename", "move", "renameedit"):
        q = fresh_name(a.lower() + "r") if o != "move" else "%s/%s" % (R.choice(DIRS) + "/a%d" % cnt, os.path.basename(n)); os.makedirs(os.path.dirname(V + q), exist_ok=True); os.rename(V + n, V + q)
        if a in p.x: os.rename(V + n + ".xmp", V + q + ".xmp")
        if o == "renameedit": p.v[a] = new(a); open(V + q, "r+b").write(p.v[a]); os.truncate(V + q, len(p.v[a]))
        p.n[a] = q; p.own.add(a); had[a][q] = p
    elif o == "edit": p.v[a] = new(a); wr(V + n, p.v[a])
    elif o == "touch": os.utime(V + n, (1, 1))
    elif o == "sidecar": a in p.x and may_go.add(p.x[a]); p.x[a] = new(a); wr(V + n + ".xmp", p.x[a])
    elif o == "copy": q = fresh_name(a.lower() + "c"); wr(V + q, c); x = Ph(q, c); x.n[a] = q; ph.append(x); had[a][q] = x; busy.add(x)
    elif o == "mvdir":                                   # what `mv` does with a directory: copy, then delete
        d = os.path.dirname(n); g = [x for x in ph if x.m and a in x.n and a not in x.held and x.n[a].startswith(d + "/")]; q = "%s-%s%d" % (d, a, R.randrange(10**6))
        if not g or any(x in busy for x in g) or any(x.m and a in x.held and x.n[a].startswith(d + "/") for x in ph) or len({x.v.get(a, x.c) for x in g}) < len(g) or any(sum((y.c == x.c) for y in ph if y.m) > 1 for x in g): return
        subprocess.run(["mv", V + d, V + q], check=True); busy.update(g)
        for x in g: x.n[a] = q + x.n[a][len(d):]; x.own.add(a); had[a][x.n[a]] = x
    elif o == "conflict":                                # this app deletes, the other one edits, in the same round
        b = [x for x in APPS if x != a][0]
        if b not in p.n or b in p.held or a in p.v: return
        a in p.x and os.unlink(V + n + ".xmp"); p.x.pop(a, None); os.unlink(V + n); p.v[b] = new(b); wr(APPDIR[b] + "/" + p.n[b], p.v[b]); p.held.add(a)
    busy.add(p); st("app " + o)
t0 = time.time()
try:
    for i in range(40): m = "%s/m%02d.jpg" % (R.choice(DIRS), i); p = Ph(m, new("master")); wr(O + m, p.c); ph.append(p)
    r = 0
    if cycle(0): check(0)
    while r < rounds and not fails:
        r += 1; busy = set()
        for _ in range(R.randrange(0, 7)): R.choice([master_op, lambda b: app_op("S", b), lambda b: app_op("F", b)])(busy)
        if cycle(r): check(r)
except Exception as e:
    import traceback; fail(r, traceback.format_exc() + str(e))
finally:
    for a in APPS: subprocess.run(["umount", "-l", APPDIR[a]])
    for m in reversed(mounts): subprocess.run(["umount", "-l", m])
    for q in procs: q.terminate(); q.wait()
    if kind == "rclone": [os.rmdir(d) for d in (RW, RD)]
    print("names.py, seed %d, master on %s, xattr %s: %d rounds in %.0f s, %d operations, %d photos living, FAILURES: %d; pass %.0f ms median" % (seed, kind, ns, r, time.time() - t0, sum(v for k, v in stats.items() if k.startswith(("app ", "master "))), sum(1 for p in ph if p.m), len(fails), 1000 * sorted(tm)[len(tm) // 2] if tm else 0))
    print("  " + ", ".join("%s %d" % x for x in sorted(stats.items())))
    if not fails or "--clean" in sys.argv: shutil.rmtree(W); shutil.rmtree(NAS)
    else: print("  trees left in place: %s %s" % (W, NAS))
sys.exit(1 if fails else 0)
