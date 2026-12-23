#!/usr/bin/env python3
"""Part 4: random operations in the master, in Immich and in PhotoPrism at the same time, daemon.py carries them over.
A model that shares no code with it says what master, Immich and PhotoPrism must show; every round has to get there.
    sudo ./p4c_apps.py SEED ROUNDS        (daemon.py runs)"""
from p3_live import *
from p4b_trash import psql
import hashlib, random, collections
T1 = time.time(); SEED, N = int(sys.argv[1]), int(sys.argv[2]); R = random.Random(SEED); SALT = int(time.time()) % 1000000; S = "soak%d/" % SEED; DIRS = [S + x for x in ("a", "b", "trip/x")]; cnt = 0; M = {}; E = {}; stats = collections.Counter(); trace = []; info = {}
def photo():
    global cnt; cnt += 1; f = "%s/s%d_%d.jpg" % (TMP, SEED, cnt)
    sh("ffmpeg -v error -y -f lavfi -i 'color=c=#%06x:s=480x360,noise=alls=40:allf=t:all_seed=%d' -frames:v 1 -q:v 5 %s && exiftool -q -overwrite_original -DateTimeOriginal='20%02d:%02d:%02d 10:00:00' %s" % (R.randrange(1 << 24), SALT * 100 + cnt, f, 10 + SEED % 10, 1 + cnt % 12, 1 + cnt // 12 % 28, f))
    b = open(f, "rb").read(); h = hashlib.sha1(b).hexdigest(); info[h] = len(b); return f, h
def tree():
    r = {}
    for d, _, fs in os.walk(ORI):
        for f in fs:
            q = os.path.join(d, f)
            if not f.endswith(".pg-tmp") and not q.endswith(".xmp"): r[os.path.relpath(q, ORI)] = q
    return r
def look():
    """what master, Immich and PhotoPrism show now"""
    t = tree(); h = lambda q: hashlib.sha1(open(q, "rb").read()).hexdigest()
    ma = {p: h(q) for p, q in t.items() if p.startswith(S)}; e = sorted(h(q) for p, q in t.items() if p.startswith("eingang/immich/") and p not in T0); rest = {p for p in t if not p.startswith((S, "eingang/immich/"))}
    a = [l.split("|") for l in psql("""select substr(a."originalPath",11), a.id, x."fileSizeInByte" from asset a join asset_exif x on x."assetId"=a.id where a."originalPath" like '/mnt/view/%' and a."deletedAt" is null and not a."isOffline" """).split("\n") if l]
    b = [l.split("\t") for l in sql("select f.file_name, f.file_hash, p.photo_uid from files f join photos p on p.id=f.photo_id where f.file_root='/' and f.file_missing=0 and p.deleted_at is null").split("\n") if l]
    return dict(master=ma, landed=e, rest=rest, im={p: int(s) for p, _, s in a if p.startswith(S)}, imid={p: i for p, i, _ in a}, pp={p: x for p, x, _ in b if p.startswith(S)}, ppuid={p: u for p, _, u in b}, ppl=sorted(x for p, x, _ in b if p.startswith("eingang/immich/") and p not in T0))
def wrong(l):
    w = {}
    if l["master"] != M: w["master"] = (sorted(set(M) - set(l["master"])), sorted(set(l["master"]) - set(M)), [p for p in M if p in l["master"] and M[p] != l["master"][p]])
    if l["landed"] != sorted(E): w["Immich uploads in the master"] = (len(l["landed"]), len(E))
    want = {p: info[h] for p, h in M.items()}
    if l["im"] != want: w["Immich"] = (sorted(set(want) - set(l["im"])), sorted(set(l["im"]) - set(want)), [p for p in want if p in l["im"] and l["im"][p] != want[p]])
    if l["pp"] != M: w["PhotoPrism"] = (sorted(set(M) - set(l["pp"])), sorted(set(l["pp"]) - set(M)), [p for p in M if p in l["pp"] and l["pp"][p] != M[p]])
    if l["ppl"] != sorted(E): w["Immich uploads in PhotoPrism"] = (len(l["ppl"]), len(E))
    if l["rest"] != rest0: w["other photos in the master"] = sorted(l["rest"] ^ rest0)[:5]
    for k in ("imid", "ppuid"):
        o = {p: i for p, i in l[k].items() if not p.startswith((S, "eingang/immich/"))}
        if o != other0[k]: w["other photos, " + k] = [p for p in set(o) | set(other0[k]) if o.get(p) != other0[k].get(p)][:5]
    return w
def put_(f, p): os.makedirs(os.path.dirname(O + p), exist_ok=True); shutil.copyfile(f, O + p + ".pg-tmp"); os.rename(O + p + ".pg-tmp", O + p)
T0 = set(tree()); PW = pp.password()
def dav(a): return sh("curl -sS -o /dev/null -w '%%{http_code}' -u 'admin:%s' %s" % (PW, a))
B = "http://127.0.0.1:2342/originals/"
def op(who, busy):
    """one operation of one side; the model follows"""
    f = [p for p in M if p not in busy and p in last["im"] and p in last["pp"]]; new = "%s/%s_%d_%d.jpg" % (R.choice(DIRS), who[0], rnd, len(trace))
    o = R.choice(dict(master=["add", "add", "add", "delete", "rename", "replace", "rendir", "rendir"], immich=["upload", "delete"], photoprism=["upload", "upload", "delete", "move", "move"])[who])
    if o in ("add", "upload"):
        g, h = photo()
        if who == "immich": s, r = immich.upload(g); assert s in (200, 201), r; E[h] = 1; p = "eingang/immich/"
        else:
            p = new; M[p] = h; busy.add(p)
            if who == "master": put_(g, p)
            else: dav("-X MKCOL %s%s" % (B, os.path.dirname(p))); c = dav("-T %s %s%s" % (g, B, p)); assert c in ("200", "201", "204"), c
        t = p
    elif not f: return
    elif o == "rendir":
        d = R.choice(DIRS); x = [p for p in M if p.startswith(d + "/")]; q = "%s-%d" % (d, len(trace))
        if not x or any(p in busy for p in x) or any(p.startswith(d + "/") for p in busy): return
        os.rename(O + d, O + q); t = (d, q)
        for p in x: n = q + p[len(d):]; M[n] = M.pop(p); busy |= {p, n}
    else:
        p = t = R.choice(f); busy.add(p)
        if o == "delete":
            if who == "master": os.unlink(O + p)
            elif who == "immich": s, r = immich.call("DELETE", "/assets", dict(ids=[last["imid"][p]], force=True)); assert s == 204, r
            else: u = last["ppuid"][p]; pp.call("POST", "/api/v1/batch/photos/archive", dict(photos=[u])); s, r = pp.call("POST", "/api/v1/batch/photos/delete", dict(photos=[u])); assert s == 200, r
            M.pop(p)
        elif o == "replace": g, h = photo(); put_(g, p); M[p] = h
        else:
            if new in M or new in busy: return
            busy.add(new); t = (p, new)
            if who == "master": os.makedirs(os.path.dirname(O + new), exist_ok=True); os.rename(O + p, O + new)
            else:
                dav("-X MKCOL %s%s" % (B, os.path.dirname(new))); c = dav("-X MOVE -H 'Destination: %s%s' %s%s" % (B, new, B, p)); assert c in ("201", "204"), (c, p, new)
            M[new] = M.pop(p)
    stats[who + " " + o] += 1; trace.append((rnd, who, o, t))
def settle(limit=45):
    global last; t = time.time()
    while True:
        last = look(); w = wrong(last)
        if not w: return time.time() - t, w
        if time.time() - t > limit: return None, w
        time.sleep(.4)
l = look(); rest0 = l["rest"]; other0 = {k: {p: i for p, i in l[k].items() if not p.startswith((S, "eingang/immich/"))} for k in ("imid", "ppuid")}; last = l
for i in range(40): g, h = photo(); p = "%s/m%d.jpg" % (R.choice(DIRS), cnt); M[p] = h; put_(g, p)
rnd = 0; poke(); d, w = settle(90); assert d is not None, w; print("start: %d photos of its own next to %d others, seen by both apps after %.1f s" % (len(M), len(rest0), d), flush=True)
uid = {M[p]: last["ppuid"][p] for p in M}; ids = {(p, M[p]): last["imid"][p] for p in M}; dt = []; bad = 0; lostuid = newid = 0
for rnd in range(1, N + 1):
    if time.time() - T1 > float(os.environ.get("MAXSEC", 1e9)): break
    busy = set()
    for _ in range(R.randint(2, 5)): op(R.choice(["master", "immich", "photoprism"]), busy)
    if R.random() < .3: time.sleep(R.random() * 2); op(R.choice(["master", "immich", "photoprism"]), busy)      # one more while the daemon is at work
    poke(); d, w = settle()
    if d is None: bad += 1; print("FAIL round %d: not right after 45 s: %s" % (rnd, w)); [print("   ", x) for x in trace if x[0] >= rnd - 1]; break
    dt.append(d)
    for p, h in M.items():
        if h in uid and uid[h] != last["ppuid"][p]: lostuid += 1; print("  round %d: PhotoPrism uid changed for %s" % (rnd, p))
        uid[h] = last["ppuid"][p]
        if (p, h) in ids and ids[p, h] != last["imid"][p]: newid += 1; print("  round %d: Immich id changed for the untouched %s" % (rnd, p))
        ids[p, h] = last["imid"][p]
dt.sort(); print("lower %s, %d s: " % (KIND, time.time() - T1), end=""); print("seed %d: %d rounds, %d operations %s\n  everything right in master, Immich and PhotoPrism after: median %.1f s, max %.1f s (from the end of the last operation)\n  FAILURES: %d; PhotoPrism uid changed: %d; Immich id changed without a rename: %d; at the end %d photos, %d uploads from Immich" % (SEED, len(dt), sum(stats.values()), dict(stats), dt[len(dt) // 2] if dt else -1, dt[-1] if dt else -1, bad, lostuid, newid, len(M), len(E)))
