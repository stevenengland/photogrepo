#!/usr/bin/env python3
"""Soak: random operations in the master and in two views, a live pass after every round, a cut (new write layers,
view swapped) every few rounds, sometimes a full refresh (views unmounted). A model that knows nothing about
overlays or live.py says what must exist.
    sudo [ENGINE=recon ON_CONFLICT=manual|keep|delete] ./p4_soak.py SEED ROUNDS [nfs4|nfs3|smb|local]
Every seed has its own trees, so several runs can go in parallel. ENGINE=recon: no live passes; every round ends with
a full refresh by lab/reconciler/reconcile.py, and its expected listing is compared with the real view as well.
Checked after every round, on the NAS disk: the master is exactly the model's master; every content ever created
is still in originals/, trash/, derived/, meta/ or a write layer (except what the user overwrote or deleted
directly in the master). Checked after every cut and refresh: both views are exactly the model's views.
"""
import collections, json, os, random, shutil, subprocess, sys, time
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live, swapview
P = "/srv/pglab"; seed, rounds = int(sys.argv[1]), int(sys.argv[2]); kind = sys.argv[3] if len(sys.argv) > 3 else "nfs4"
R = random.Random(seed); T = "live-soak-%s-%d" % (kind, seed); RECON = os.environ.get("ENGINE") == "recon"; POL = os.environ.get("ON_CONFLICT", "manual"); T += "-r" + POL if RECON else ""
DISK = P + "/nasdisk/ext4/" + T; RW = {"nfs4": P + "/nas/nfs4-ext4/", "nfs3": P + "/nas/nfs3-ext4/", "smb": P + "/nas/smb-ext4/", "local": P + "/nasdisk/ext4/"}[kind] + T
UP = P + "/local/ext4/" + T; V = P + "/scratch/" + T + "-v"; GEN = P + "/scratch/" + T + "-g"
APPS = ["A", "B"]; DIRS = ["2023/01", "2023/02", "2024/01", "2024/trip", "in"]
def sh(*c): r = subprocess.run(c, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); assert r.returncode == 0, (c, r.stdout)
def umount_all():
    for l in reversed(open("/proc/mounts").read().splitlines()):
        m = l.split()[1]
        if m.startswith(V + "/") or m.startswith(GEN + "/"): subprocess.run(["umount", "-l", m], stderr=subprocess.DEVNULL)
umount_all()
for d in (DISK, UP, V, GEN): shutil.rmtree(d, ignore_errors=True)
os.makedirs(DISK + "/originals"); [os.makedirs("%s/%s" % (V, a)) for a in APPS]
cnt = 0; made = {}                                    # content -> who made it
def new(who):
    global cnt; cnt += 1; b = ("%s-%d-" % (who, cnt)).encode() * R.randint(1, 400); made[b] = who; return b
def wr(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)
def tree(root):
    out = {}
    def err(e): raise e
    for d, _, fs in os.walk(root, onerror=err):
        for n in fs:
            p = os.path.join(d, n); out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out

# ---- the model
M = {}                                                # master
app = {a: dict(vis={}, base={}, keep={}, held=set(), own=set()) for a in APPS}    # vis: what the app must see
lost_ok = set(); stats = collections.Counter(); fails = []
trace = []
def fail(rnd, what):
    if "lost" in what:
        for b in miss[:3]: what += " | %s" % [t for t in trace if t[-1] == b[:12]] + " later on that path: %s" % [t[:4] for t in trace for u in trace if len(t) > 3 and len(u) > 3 and u[-1] == b[:12] and u[3] == t[3] and t[0] > u[0]]
    ps = {w.strip("'[],").replace(".jpg.xmp", ".jpg") for w in what.split() if ".jpg" in w}
    for t in trace:
        if any(p in str(t) for p in ps) or t[1] == "cut .jpg" and t[0] > rnd - 15: print("     trace", str(t)[:240])
    fails.append((rnd, what)); print("  FAIL round %d: %s" % (rnd, what), flush=True)

gen = 0; cur = {}
def lower(g):
    if kind == "local": return DISK + "/originals"
    m = "%s/%d" % (GEN, g); os.makedirs(m)
    if kind == "smb": sh("mount", "-t", "cifs", "-o", "ro,vers=3.1.1,nosharesock,credentials=/etc/pglab/smb.cred,uid=0,gid=0", "//127.0.0.1/pg-ext4-ro", m)
    else: sh("mount", "-t", "nfs", "-o", "ro,nosharecache," + ("vers=4.2" if kind == "nfs4" else "vers=3,nolock"), "127.0.0.1:%s/nasdisk-ro/ext4" % P, m)
    return "%s/%s/originals" % (m, T)
def mount_views(first=False, full=False):
    """cut both write layers and mount or swap both views"""
    global gen; old = gen; gen += 1
    if full: [sh("umount", "%s/%s" % (V, a)) for a in APPS]
    for a in APPS:
        nu = "%s/%s/u%d" % (UP, a, gen)
        if first: os.makedirs(nu); L.uppers[a] = nu; L.set_base(a)
        else: L.cut(a, nu)
        os.makedirs("%s/%s/w%d" % (UP, a, gen))
    low = lower(gen)
    for a in APPS: swapview.swap("%s/%s" % (V, a), low, "%s/%s/u%d" % (UP, a, gen), "%s/%s/w%d" % (UP, a, gen))
    if not first:
        if kind != "local": subprocess.run(["umount", "-l", "%s/%d" % (GEN, old)])
        for a in APPS: [shutil.rmtree("%s/%s/%s%d" % (UP, a, x, old)) for x in "uw"]
    for a in APPS:                                    # the model's view of a new generation
        x = app[a]; x["held"] = {p for p in x["held"] if p in M and p not in x["keep"]}
        x["base"] = dict(M); x["own"] = set(); x["vis"] = {p: b for p, b in M.items() if p not in x["held"]}; x["vis"].update(x["keep"])

for i in range(60): p = "%s/m%03d.jpg" % (R.choice(DIRS), i); M[p] = new("master"); wr("%s/originals/%s" % (DISK, p), M[p])
L = live.Live(RW, {a: "" for a in APPS}); mount_views(first=True)

REC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../reconciler/reconcile.py")
def recon(rnd):
    """full refresh with the lab reconciler; the write layers stay the same directories. The model follows its README."""
    global gen, listed; old = gen; gen += 1; U = ["--upper=%s=%s/%s/u1" % (a, UP, a) for a in APPS]
    [sh("umount", "%s/%s" % (V, a)) for a in APPS]
    r = subprocess.run([sys.executable, "-B", REC, "apply", "--repo", RW, "--confirm-deletes", "--on-conflict", POL] + U, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    global DUMP; DUMP = json.loads(r.stdout) if r.stdout.startswith("{") else r.stdout
    if r.returncode: fail(rnd, "reconcile.py rc=%d: %s" % (r.returncode, r.stdout[-600:])); return
    for k in json.loads(r.stdout)["result"]["skipped"]: trace.append((rnd, "skipped", str(k), ".jpg")); stats["reconciler skipped: " + str(k[3])] += 1
    low = lower(gen)
    for a, p, q in renamed:                                                    # what other apps wrote for a renamed photo goes along
        for b in APPS:
            k = app[b]["keep"]
            if b != a: [k.__setitem__(q + e, k.pop(p + e)) for e in ("", ".xmp") if p + e in k]
    renamed.clear()
    for a in APPS:
        x = app[a]
        for p in list(x["keep"]):
            if not p.endswith(".xmp") and p not in M and p not in x["held"]: M[p] = x["keep"].pop(p); stats["changed version came back as a new file"] += 1    # original gone from the master
    for a in APPS:
        x = app[a]
        for p in [p for p in x["keep"] if p.endswith(".xmp")]:
            if p[:-4] not in M and p[:-4] not in x["keep"]:                                    # orphan sidecar: goes with its photo or leaves the view
                b = x["keep"].pop(p); c = seenside[a].get(p); q = [q for q in M if listed is not None and c and M[q] == c and q not in listed and q + ".xmp" not in x["keep"]]
                if q: x["keep"][min(q, key=lambda f: (os.path.basename(f) != os.path.basename(p[:-4]), os.path.dirname(f) != os.path.dirname(p), f)) + ".xmp"] = b; stats["sidecar went along with its renamed photo"] += 1
        x["held"] &= set(M); x["base"] = dict(M); x["own"] = set()
    listed = set(M); [seenside[a].update({p: M.get(p[:-4]) for p in app[a]["keep"] if p.endswith(".xmp")}) for a in APPS]
    for a in APPS:
        x = app[a]; x["base"] = dict(M); x["vis"] = {p: b for p, b in M.items() if p not in x["held"]}; x["vis"].update(x["keep"])
        swapview.swap("%s/%s" % (V, a), low, "%s/%s/u1" % (UP, a), "%s/%s/w1" % (UP, a))
        exp = set(subprocess.run([sys.executable, "-B", REC, "expect", "--repo", RW, "--upper", "%s=%s/%s/u1" % (a, UP, a)], stdout=subprocess.PIPE, text=True).stdout.split("\n")) - {""}
        try: seen = set(tree("%s/%s" % (V, a)))
        except OSError as e: fail(rnd, "view %s not readable: %s" % (a, e)); continue
        stats["expected listing compared"] += 1
        if exp != seen: fail(rnd, "reconcile.py expect differs from the real view %s: only expected %s, only in the view %s" % (a, sorted(exp - seen)[:4], sorted(seen - exp)[:4]))
    if kind != "local": subprocess.run(["umount", "-l", "%s/%d" % (GEN, old)])
def conflict_op(busy):
    """one app deletes a photo, the other changes it, in the same round"""
    a, b = R.sample(APPS, 2); f = [p for p in app[a]["vis"] if p in app[b]["vis"] and p.endswith(".jpg") and p not in busy and M.get(p) == app[b]["vis"][p] == app[a]["vis"][p] and p not in app[a]["keep"] and p not in app[b]["keep"]]
    if not f: return
    p = R.choice(f); c = new(b); busy.add(p); os.unlink("%s/%s/%s" % (V, a, p)); wr("%s/%s/%s" % (V, b, p), c); stats["conflict " + POL] += 1; trace.append((rnd, a + "/" + b, "conflict", p, "", c[:12]))
    if POL == "delete": M.pop(p); lostnames.add(p)
    else:
        app[b]["keep"][p] = c
        if POL == "manual": app[a]["held"].add(p); frozen[p] = rnd
frozen = {}; seenside = {a: {} for a in APPS}; listed = None; renamed = []; last = {}
def tree_reg(root):
    for d, _, fs in os.walk(root):
        for n in fs:
            if os.path.isfile(os.path.join(d, n)): yield open(os.path.join(d, n), "rb").read()

def name(pool): return "%s/%s%04d.jpg" % (R.choice(DIRS), pool, R.randrange(400)) if R.random() < .3 else "%s/%s%d.jpg" % (R.choice(DIRS), pool, cnt)
def master_op(busy):
    o = R.choice(["add", "add", "delete", "rename", "move", "replace", "rendir"]); f = [p for p in M if p not in busy]
    O = RW + "/originals/"
    if o == "add":
        p = name("m") if R.random() < .7 or not lostnames else R.choice(sorted(lostnames))
        if p in M or p in busy: return
        M[p] = new("master"); wr(O + p, M[p]); busy.add(p)
    elif not f: return
    elif o == "delete": p = R.choice(f); lost_ok.add(M.pop(p)); os.unlink(O + p); lostnames.add(p); busy.add(p)
    elif o in ("rename", "move"):
        p = R.choice(f); q = os.path.dirname(p) + "/r%d.jpg" % cnt if o == "rename" else "%s/%s" % (R.choice(DIRS), os.path.basename(p))
        if q in M or q in busy or q == p: return
        os.makedirs(os.path.dirname(O + q), exist_ok=True); os.rename(O + p, O + q); M[q] = M.pop(p); lostnames.add(p); busy |= {p, q}
    elif o == "replace": p = R.choice(f); lost_ok.add(M[p]); M[p] = new("master"); wr(O + p + ".t", M[p]); os.rename(O + p + ".t", O + p); busy.add(p)
    else:
        d = R.choice(DIRS); fs = [p for p in M if p.startswith(d + "/")]
        if not fs or any(p in busy for p in fs) or R.random() < .7: return
        nd = "%s-%d" % (d, cnt); os.rename(O + d, O + nd)
        for p in fs: q = nd + p[len(d):]; M[q] = M.pop(p); lostnames.add(p); busy |= {p, q}
    stats["master " + o] += 1; trace.append((rnd, "master", o, p if o != "rendir" else (d, nd, fs), q if o in ("rename", "move") else ""))
lostnames = set()

def app_op(a, busy):
    """does it through the mounted view, then says what it must lead to"""
    x = app[a]; r = "%s/%s/" % (V, a); vis = x["vis"]
    o = R.choice(["upload", "upload", "delete", "delete", "rename", "change", "sidecar", "rmdir", "reuse", "copy"]); f = [p for p in vis if p not in busy and p.endswith(".jpg")]
    if o in ("upload", "reuse"):
        p = name(a.lower()) if o == "upload" or not lostnames else R.choice(sorted(lostnames))
        if p in vis or p in busy or p in x["base"] and o == "upload": return
        b = new(a)
        try: wr(r + p, b)
        except OSError as e: stats["app error %s %s" % (o, e.strerror)] += 1; made.pop(b); return
        busy.add(p); arrive(a, p, b)
    elif not f: return
    elif o == "delete":
        p = R.choice(f)
        try: os.unlink(r + p)
        except OSError as e: stats["app error delete " + e.strerror] += 1; return
        busy.add(p); vanish(a, p)
    elif o == "rename":
        p = R.choice(f); q = "%s/%sr%d.jpg" % (R.choice(DIRS), a.lower(), cnt)
        if q in vis or q in M: return
        try: b = open(r + p, 'rb').read()
        except OSError as e: stats["app error rename " + e.strerror] += 1; return
        if b in {M.get(p) for p, n in frozen.items() if n == rnd}: stats["not done: file with the content of a photo deleted in the same round (cannot be told from a rename)"] += 1; return
        try: os.makedirs(os.path.dirname(r + q), exist_ok=True); os.rename(r + p, r + q)
        except OSError as e: stats["app error rename " + e.strerror] += 1; return
        busy |= {p, q}
        if M.get(p) == b and x["base"].get(p) == b and p not in x["keep"]: M[q] = M.pop(p); x["base"].pop(p); x["base"][q] = b; vis.pop(p); vis[q] = b; x["own"].discard(p); x["own"].add(q); lostnames.add(p); renamed.append((a, p, q))
        else: vanish(a, p); arrive(a, q, b)
    elif o == "copy":
        p = R.choice(f); q = "%s/%sc%d.jpg" % (R.choice(DIRS), a.lower(), cnt)
        if q in vis or q in M: return
        try: b = open(r + p, 'rb').read()
        except OSError as e: stats["app error copy " + e.strerror] += 1; return
        if b in {M.get(p) for p, n in frozen.items() if n == rnd}: stats["not done: file with the content of a photo deleted in the same round (cannot be told from a rename)"] += 1; return
        try: wr(r + q, b)
        except OSError as e: stats["app error copy " + e.strerror] += 1; return
        busy |= {p, q}; made.setdefault(b, a); lost_ok.discard(b); arrive(a, q, b)
    elif o == "change":
        p = R.choice(f); b = new(a)
        try: wr(r + p, b)
        except OSError as e: stats["app error change " + e.strerror] += 1; made.pop(b); return
        busy.add(p)
        if p in x["own"] and M.get(p) == x["base"].get(p): M[p] = b; x["base"][p] = b; vis[p] = b      # still its own upload
        else: x["keep"][p] = b; vis[p] = b; x["own"].discard(p)
    elif o == "sidecar":
        p = R.choice(f) + ".xmp"
        if p in busy: return
        b = new(a)
        try: wr(r + p, b)
        except OSError as e: stats["app error sidecar " + e.strerror] += 1; made.pop(b); return
        o_ = last.get((a, p)); last[(a, p)] = b                              # meta/<app>/<path> keeps only the latest sidecar of a path
        if o_ and RECON and p not in x["keep"] and M.get(p[:-4]) != seenside[a].get(p): stats["sidecar of an earlier photo of that name: must be in the trash"] += 1
        elif o_: lost_ok.add(o_); stats["older sidecar overwritten in meta/" + ("" if p in x["keep"] else " although it belonged to an earlier photo of that name")] += 1
        busy.add(p); x["keep"][p] = b; vis[p] = b
    elif o == "rmdir":
        d = R.choice(DIRS); fs = [p for p in vis if p.startswith(d + "/")]
        if not fs or any(p in busy for p in fs) or any(p in busy for p in M if p.startswith(d + "/")) or R.random() < .8: return
        # reconciler README: deletes in a directory with an open conflict wait for the decision; the model does not follow that
        if RECON and POL == "manual" and any(p.startswith(d + "/") for y in APPS for p in list(app[y]["keep"]) + list(app[y]["held"])): stats["not done: rmdir with an open conflict inside"] += 1; return
        left = []
        for p in fs:
            try: os.unlink(r + p)
            except OSError as e: stats["app error rmdir " + e.strerror] += 1; left.append(p)
        for p in fs:
            if p not in left: busy.add(p); vanish(a, p)
        try: os.rmdir(r + d)
        except OSError: pass
    stats["app " + o] += 1; trace.append((rnd, a, o, p if o != "rmdir" else fs, q if o in ("rename", "copy") else "", b[:12] if o in ("upload", "reuse", "change", "sidecar") else ""))
def vanish(a, p):
    o = [b for b in APPS if b != a and p in app[b]["keep"] and not p.endswith(".xmp")]
    if RECON and o and M.get(p) == app[a]["base"].get(p):                       # the other app has changed this photo: a conflict
        x = app[a]; x["vis"].pop(p); x["keep"].pop(p, None); x["base"].pop(p, None); stats["conflict with an older change, " + POL] += 1
        if POL == "manual": x["held"].add(p); frozen[p] = rnd
        elif POL == "delete": M.pop(p); app[o[0]]["keep"].pop(p); lostnames.add(p)
        return
    x = app[a]; x["vis"].pop(p); x["keep"].pop(p, None); x["own"].discard(p); b = x["base"].pop(p, None)
    if b is not None and p in M:
        if M[p] == b: M.pop(p); lostnames.add(p)
        elif p not in x["held"]: x["held"].add(p); stats["conflict: deleted an outdated version"] += 1
def arrive(a, p, b):
    x = app[a]; x["vis"][p] = b; x["held"].discard(p)
    if M.get(p) == b: pass
    elif p in M or p in x["base"]: x["keep"][p] = b; stats["conflict: name taken or gone"] += 1
    else: M[p] = b; x["base"][p] = b; x["own"].add(p)

t0 = time.time(); tp = []; tc = []; stale = []
for rnd in range(1, rounds + 1):
    busy = set(frozen)
    if RECON and R.random() < .25: conflict_op(busy)
    for _ in range(R.randint(0, 4)): master_op(busy)
    for a in APPS:
        for _ in range(R.randint(0, 4)): app_op(a, busy)
    if RECON:
        t = time.time(); recon(rnd); tc.append(time.time() - t); tp.append(0); d = {"pending": []}
        if fails: break
    t = time.time(); d = d if RECON else L.run(); tp.append(time.time() - t)
    for k, v in d.items(): stats["pass " + k] += len(v)
    trace.append((rnd, "pass", {k: v for k, v in d.items() if v}))
    if d["pending"]: fail(rnd, "pending files although nobody writes: %s" % d["pending"][:3])
    again = {k: [] for k in ("ingest", "trash", "rename", "derived")} if RECON else L.run()
    if any(again[k] for k in ("ingest", "trash", "rename", "derived")): fail(rnd, "second pass did something: %s" % {k: v for k, v in again.items() if v and k != "masked"})
    if kind != "local": os.sync()
    real = tree(DISK + "/originals")
    if real != M:
        fail(rnd, "master differs: missing %s, extra %s, content %s" % (sorted(set(M) - set(real))[:4], sorted(set(real) - set(M))[:4], [p for p in M if p in real and M[p] != real[p]][:4]))
        if RECON:
            print("     result", json.dumps(DUMP)[:1500]); js = [json.loads(l) for l in open(DISK + "/state/journal.jsonl")]
            print("\n".join("     journal " + json.dumps({k: str(v)[:60] for k, v in j.items() if k not in ("ts", "sha256")}) for j in js if j["cycle"] == js[-1]["cycle"]))
        break
    have = set(real.values())
    for x in ("trash", "derived", "meta"): have |= set(tree(DISK + "/" + x).values()) if os.path.isdir(DISK + "/" + x) else set()
    if RECON:                                            # an undecided conflict and its changed version wait in the write layers
        for a in APPS: have |= set(tree_reg("%s/%s/u1" % (UP, a)))
    miss = [b for b in made if b not in have and b not in lost_ok]
    if miss: fail(rnd, "content lost: %s" % [(made[b], b[:12]) for b in miss[:4]]); break
    if RECON or R.random() < .3 or rnd == rounds:
        full = R.random() < .15; t = time.time()
        if RECON: full = True
        else: mount_views(full=full); tc.append(time.time() - t)
        stats["full refresh" if full else "cut and swap"] += 1; trace.append((rnd, "cut .jpg"))
        for a in APPS:
            try: seen = tree("%s/%s" % (V, a))
            except OSError as e: fail(rnd, "view %s not readable: %s" % (a, e)); continue
            if seen != app[a]["vis"]:
                w = app[a]["vis"]; fail(rnd, "view %s differs: missing %s, extra %s, content %s" % (a, sorted(set(w) - set(seen))[:4], sorted(set(seen) - set(w))[:4], [p for p in w if p in seen and w[p] != seen[p]][:4]))
            stats["view checks"] += 1
        if fails: break
umount_all()
for d in (DISK, UP, V, GEN): shutil.rmtree(d, ignore_errors=True)
print("engine %s, seed %d, lower %s: %d rounds in %.0f s, %d operations, %d contents created, %d files in the master at the end, FAILURES: %d" % ("reconcile.py/" + POL if RECON else "live.py", seed, kind, rnd, time.time() - t0, sum(v for k, v in stats.items() if k.startswith(("master ", "app ")) and "error" not in k), len(made), len(M), len(fails)))
print("  pass: median %.0f ms, max %.0f ms; cut + swap of both views: median %.0f ms, max %.0f ms" % (sorted(tp)[len(tp) // 2] * 1000, max(tp) * 1000, sorted(tc)[len(tc) // 2] * 1000 if tc else 0, max(tc) * 1000 if tc else 0))
print("  " + ", ".join("%s %d" % x for x in sorted(stats.items())))
sys.exit(1 if fails else 0)
