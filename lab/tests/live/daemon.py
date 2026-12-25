#!/usr/bin/env python3
"""daemon.py - test daemon: watch the write layers (inotify) and a trigger directory for master changes, carry changes
over, refresh both views with frozen apps, then ask the apps to look (Immich: scan library, PhotoPrism: index).
App-specific code: the two trigger calls and the folder where Immich keeps its uploads."""
from stack import *
import select
TRIG = P + "/scratch/live-trigger.d"; UPL = P + "/apps/immich/library/upload"
def log(*a): print("%.2f" % time.time(), *a, flush=True)
def watch(n):
    p = subprocess.Popen(["inotifywait", "-m", "-q", "-r", "-e", "close_write,create,delete,moved_to,moved_from,attrib", "--format", "%w%f %e"] + list(ups(n).values()) + [UPL, TRIG], stdout=subprocess.PIPE)
    os.set_blocking(p.stdout.fileno(), False); return p
def landing(l):
    """files Immich took into its own library -> originals/eingang/immich/ (Immich excludes that folder)"""
    idx = l.st.setdefault("landing", {}); new = []
    for d, _, fs in os.walk(UPL):
        for f in fs:
            p = os.path.join(d, f)
            if f.startswith(".") or p in idx or live.writer_open(p): continue
            h = live.sha(p); idx[p] = h
            if l.st.get("landing_armed"):
                q = "eingang/immich/" + f; l.copy_in(p, "%s/%s" % (l.orig, q), h); new.append(q)
    l.st["landing_armed"] = True; l.save(); return new
def tell(which):
    for a in which:
        t = time.time()
        if not alive(a): log("view of", a, "is dead or empty, NO scan"); continue
        try:
            if a == "immich": im_scan()
            else: pp_index()
        except AssertionError as e: log("trigger", a, "refused", str(e)[:100]); time.sleep(1); continue
        log("told", a, "%.1f s" % (time.time() - t))
def main():
    os.makedirs(TRIG, exist_ok=True); n = gen(); w = watch(n); time.sleep(1); l = L(); landing(l); log("ready, generation", n)
    first = last = None; retry = False
    while True:
        r, _, _ = select.select([w.stdout], [], [], .1); now = time.time()
        if r and (w.stdout.read() or b""): first = first or now; last = now
        if retry and not first: first = last = now - 1; retry = False
        if not first or now - last < .4 and now - first < 5: continue           # 0.4 s without events, at most 5 s
        ev, first = first, None; master = os.listdir(TRIG); [os.unlink(TRIG + "/" + f) for f in master]
        try: l = L(); d = l.run(); new = landing(l)
        except OSError as e: log("pass failed, again in 1 s:", e); time.sleep(1); open(TRIG + "/again", "w").close(); continue
        act = {k: v for k, v in d.items() if v and k not in ("meta", "masked", "pending")}
        retry = bool(d["pending"])
        log("event %.2f s ago, pass:" % (time.time() - ev), {k: len(v) for k, v in d.items() if v}, "landing %d" % len(new) if new else "", "master changed" if master else "")
        if not (act or master or new): continue
        try: f, d2 = refresh(l, limit=30)
        except OSError as e: log("refresh failed, again in 1 s:", e); time.sleep(1); open(TRIG + "/again", "w").close(); continue
        except Busy: log("refresh put off, a file is still being written"); open(TRIG + "/again", "w").close(); continue
        log("refresh done, apps frozen %.2f s, in the final pass:" % f, {k: len(v) for k, v in d2.items() if v and k != "masked"})
        w.kill(); w = watch(gen()); time.sleep(.2)
        tell(["immich", "photoprism"])
        # Immich: another picture at a path it knows as offline gets the old thumbnail and date back in the first scan, only the next scan
        # reads the file (p4h_back_other.py)
        until(lambda: not any(q["name"] == "library" and sum(q["statistics"][k] for k in ("active", "waiting", "delayed")) for q in immich.queues()), 15); tell(["immich"]); log("cycle finished")
main()
