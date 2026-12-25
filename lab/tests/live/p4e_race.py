#!/usr/bin/env python3
"""Part 4: do uploads, edits or deletes get lost when pass + cut + swap run while two containers keep writing?
    sudo ./p4e_race.py freeze|unchecked|nofreeze SEED [seconds]
freeze: docker pause around the final pass, cut and swap, put off while a file is open (as in stack.py); unchecked: frozen, but open
files are ignored; nofreeze: no pause at all
Each writer logs what the kernel confirmed; at the end that is compared with the view and the master."""
import stack, sys, os, json, shutil, time, subprocess
from stack import sh
IDLE = os.environ.get("IDLE", ".02"); MODE, SEED = sys.argv[1], sys.argv[2]; SEC = int(sys.argv[3]) if len(sys.argv) > 3 else 40; N = "live-race-%s%s" % (MODE[0], SEED); P = stack.P
stack.T = N; stack.DISK = P + "/nasdisk/ext4/" + N; stack.RW = P + "/nas/nfs4-ext4/" + N; stack.UP = P + "/local/ext4/" + N; stack.V = P + "/scratch/%s-v" % N; stack.GEN = P + "/scratch/%s-g" % N; stack.GF = P + "/scratch/%s.n" % N
stack.CT = {a: "%s-%s" % (N, a.lower()) for a in "AB"}; D = [stack.DISK, stack.UP, stack.V, stack.GEN]
W = r'''
import os, random, time, json, sys
a, seed, sec = sys.argv[1], sys.argv[2], float(sys.argv[3]); R = random.Random(a + seed); os.chdir("/m/view"); end = time.time() + sec; i = 0; own = []; pool = ["pool%s/%03d.jpg" % (a, k) for k in range(400)]; R.shuffle(pool)
while time.time() < end:
    i += 1; o = R.choice(["new", "new", "slow", "part", "delete", "edit", "again"]); c = "%s-%s-%d-" % (a, o, i); p = "/m/view/up%s/%d/f%d.jpg" % (a, i // 40, i); step = "open"
    try:
        if o in ("new", "slow", "part"): step = "mkdir"; os.makedirs(os.path.dirname(p), exist_ok=True); step = "open"
        if o == "new": f = open(p, "w"); step = "write"; f.write(c * 20); f.close()
        elif o == "slow":
            f = open(p, "w"); step = "write"
            for _ in range(20): f.write(c); f.flush(); time.sleep(.02)
            f.close()
        elif o == "part": f = open(p + ".part", "w"); step = "write"; f.write(c * 20); f.close(); step = "rename"; os.rename(p + ".part", p)
        elif o == "delete": p = "/m/view/" + pool.pop(); os.unlink(p); c = None
        elif o == "edit": p = "/m/view/" + pool.pop(); f = open(p, "w"); step = "write"; f.write(c * 20); f.close()
        elif own: p = R.choice(own[-8:]); f = open(p, "w"); step = "write"; f.write(c * 20); f.close()
        else: continue
        if o in ("new", "slow", "part"): own.append(p)
        print(json.dumps([o, p[8:], c and c * 20, None]), flush=True)
    except OSError as e: print(json.dumps([o, p[8:], c and c * 20, step + ": " + e.strerror]), flush=True)
    time.sleep(R.random() * float(sys.argv[4]))
print("DONE", flush=True); time.sleep(600)
'''
def clean():
    sh("docker rm -f " + " ".join(stack.CT.values()), ok=False); sh("umount -l %s/*/view %s/*" % (stack.V, stack.GEN), ok=False); [shutil.rmtree(d, ignore_errors=True) for d in D]; os.path.exists(stack.GF) and os.unlink(stack.GF)
clean()
for a in "AB":
    os.makedirs("%s/originals/pool%s" % (stack.DISK, a)); os.makedirs("%s/%s/view" % (stack.V, a)); os.makedirs("%s/%s/u1" % (stack.UP, a)); os.makedirs("%s/%s/w1" % (stack.UP, a))
    for k in range(400): open("%s/originals/pool%s/%03d.jpg" % (stack.DISK, a, k), "w").write("orig-%s-%d" % (a, k))
open(stack.GF, "w").write("1"); stack.mount(1, stack.lower(1)); l = stack.L(); [l.set_base(a) for a in "AB"]; l.save()
for a in "AB": sh("docker run -d --network none --name %s -v %s/%s:/m:rslave --entrypoint python3 pgl-inotify -c '%s' %s %s %d" % (stack.CT[a], stack.V, a, W.replace("'", "'\\''"), a, SEED, SEC) + " " + IDLE)
done = lambda: all(sh("docker logs --tail 1 " + c) == "DONE" for c in stack.CT.values())
t = time.time(); fr = []; gap = []
while not done(): t1 = time.time(); fr.append(stack.refresh(stack.L(), MODE != "nofreeze", careful=MODE == "freeze")[0]); gap.append(time.time() - t1 - fr[-1]); time.sleep(.15)
stack.refresh(stack.L(), False, careful=False); stack.refresh(stack.L(), False)
bad = []; ops = {}; err = {}; O = stack.DISK + "/originals/"; rd = lambda p: open(p, errors="replace").read() if os.path.exists(p) else None
for a in "AB":
    want = {}; doubt = set(); view = "%s/%s/view/" % (stack.V, a)
    for x in sh("docker logs " + stack.CT[a]).split("\n"):
        if x == "DONE": continue
        o, p, c, e = json.loads(x); ops[o] = ops.get(o, 0) + 1
        if e: err[o + " " + e] = err.get(o + " " + e, 0) + 1; doubt.add(p)            # (a later edit of its own upload may stay in the write layer)  the app was told that it failed
        else: want[p] = (o, c); doubt.discard(p)
    for p, (o, c) in want.items():
        if p in doubt: continue
        v, m = rd(view + p), rd(O + p)
        if v != c: bad.append((o, p, "view", "still there" if c is None else "missing" if v is None else "%d of %d bytes" % (len(v), len(c)) if c.startswith(v) else "older content"))
        if o not in ("edit", "again") and m != c: bad.append((o, p, "master", "still there" if c is None else "missing" if m is None else "%d of %d bytes" % (len(m), len(c)) if c.startswith(m) else "older content"))
fr.sort(); sums = {}
for o, p, w, x in bad: k = "%s: %s, %s" % (o, w, x if "bytes" not in x else "truncated"); sums[k] = sums.get(k, 0) + 1
print("%s seed %s, up to %s s between two writes: %d refreshes in %d s (apps frozen %.2f s median, %.2f max; put off by up to %.1f s), %d operations %s\n  errors the writer saw: %s\n  CONFIRMED BUT WRONG: %d %s" % (MODE, SEED, IDLE, len(fr), SEC, fr[len(fr) // 2], fr[-1], max(gap), sum(ops.values()), ops, err or "none", len(bad), sums)); [print("   ", b) for b in bad[:6]]
clean()
