#!/usr/bin/env python3
"""Immich extras. watch: does the built-in library watcher replace a scan? (stop daemon.py first)
copy: PUT /assets/copy after a rename/move. sidecar: does a sidecar job find a new XMP?   sudo ./p4a_immich.py watch|copy|sidecar"""
from p3_live import *
D = "2026/03/"
def cfg(on):
    s, c = immich.call("GET", "/system-config"); c["library"]["watch"]["enabled"] = on; s, r = immich.call("PUT", "/system-config", c); assert s == 200, r
def seen(p, n=15): t = until(lambda: vis(p), n); return after(t) if t is not None else "NOT within %d s" % n
def inview(p): return sh("docker exec pg_immich_server test -e /mnt/view/%s && echo yes || echo no" % p)
def viaview(f, p): sh("docker exec pg_immich_server mkdir -p /mnt/view/" + os.path.dirname(p)); sh("docker cp %s pg_immich_server:/tmp/w.jpg && docker exec pg_immich_server cp /tmp/w.jpg /mnt/view/%s" % (f, p))
def direct(f, p): os.makedirs(os.path.dirname(O + p), exist_ok=True); shutil.copyfile(f, O + p)
def nwatch():
    """inotify watches of the server processes, by the file system they sit on"""
    pid = sh("docker inspect -f '{{.State.Pid}}' pg_immich_server"); c = {}
    for q in sh("ps -o pid= --pid %s --ppid %s" % (pid, pid)).split() + sh("cat /proc/%s/task/*/children" % pid, ok=False).split():
        for l in sh("cat /proc/%s/fdinfo/* 2>/dev/null | grep ^inotify" % q, ok=False).split("\n"):
            m = re.search(r"sdev:(\w+)", l)
            if m: c.setdefault(m.group(1), set()).add(l.split(" ")[1])
    cur = os.stat(V + "/immich/view").st_dev; cur = "%x" % ((os.major(cur) << 20) | os.minor(cur))
    return "watches on the current view: %d, on other mounts: %d" % (len(c.get(cur, ())), sum(len(v) for k, v in c.items() if k != cur))
def watch():
    n = 0
    def f():
        nonlocal n; n += 1; return newjpg("WW_%d.jpg" % n, "2026:03:%02d 10:00:00" % n, bright="0.%02d" % n), "2025/06/WW_%d.jpg" % n      # a directory that exists all along
    cfg(True)
    for _ in range(20): time.sleep(3); print("  ", nwatch(), flush=True); _ > 2 and None
    print("watcher on"); g, p = f(); direct(g, p); print("1 new file in the master, view not renewed:     Immich %s; in the view: %s" % (seen(p), inview(p)))
    g, p = f(); viaview(g, p); print("2 new file through Immich's own view:           Immich %s" % seen(p, 20)); 
    for i in range(3):
        g, p = f(); direct(g, p); refresh(L()); print("3.%d new file in the master, then swap:          Immich %s; in the view: %s; %s" % (i, seen(p), inview(p), nwatch()))
        g, p = f(); viaview(g, p); print("4.%d new file through the view after that swap:   Immich %s" % (i, seen(p)), flush=True)
    cfg(False); time.sleep(2); cfg(True); time.sleep(25); g, p = f(); viaview(g, p); print("5 watcher switched off and on, file through view: Immich %s; %s" % (seen(p), nwatch()))
    cfg(False); im_scan(); im_wait(); print("6 watcher off, one scan: seen %s of %d" % (sum(vis("2025/06/WW_%d.jpg" % i) for i in range(1, n + 1)), n))
def assets():
    """every asset of the library straight from the database: path -> (id, offline, trashed, updateId)"""
    r = sh("""docker exec pg_immich_postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$0"' "select \\"originalPath\\", id, \\"isOffline\\", \\"deletedAt\\" is not null, \\"updateId\\" from asset where \\"libraryId\\"='%s'" """ % LIB)
    return {(x[0][10:], x[1]): tuple(x[2:]) for x in (l.split("|") for l in r.split("\n") if l)}
def watch2():
    """delete, rename, replace, new directory in the master, only a swap and the watcher, no scan; are untouched photos left alone?"""
    cfg(True); time.sleep(20); a0 = assets(); K = "2025/06/WW_%d.jpg"; touched = set()
    def step(label, paths, ok):
        t = time.time(); refresh(L()); u = until(ok, 20); time.sleep(3); touched.update(paths); print("%-46s %s" % (label, "Immich " + after(u) if u is not None else "Immich NOT within 20 s"), flush=True)
    os.unlink(O + K % 1); step("delete a file", [K % 1], lambda: not vis(K % 1))
    os.rename(O + K % 2, O + "2025/06/WW_2n.jpg"); step("rename a file", [K % 2, "2025/06/WW_2n.jpg"], lambda: vis("2025/06/WW_2n.jpg") and not vis(K % 2))
    os.makedirs(O + "2025/watch"); os.rename(O + K % 3, O + "2025/watch/WW_3.jpg"); step("move a file into a new directory", [K % 3, "2025/watch/WW_3.jpg"], lambda: vis("2025/watch/WW_3.jpg") and not vis(K % 3))
    os.rename(O + "2025/watch", O + "2025/watch2"); step("rename a directory", ["2025/watch/WW_3.jpg", "2025/watch2/WW_3.jpg"], lambda: vis("2025/watch2/WW_3.jpg") and not vis("2025/watch/WW_3.jpg"))
    th = im(K % 4)["thumbhash"]; direct(newjpg("n.jpg", "2026:03:04 10:00:00", bright="0.35"), K % 4 + ".pg"); os.rename(O + K % 4 + ".pg", O + K % 4); step("replace a picture", [K % 4], lambda: im(K % 4) and im(K % 4)["thumbhash"] != th)
    for i in range(5): refresh(L()); time.sleep(.3)
    bad = {}; t = time.time()
    while time.time() - t < 15:
        for k, v in assets().items():
            if k[0] not in touched and a0.get(k, v)[:2] != v[:2]: bad[k] = v
        time.sleep(.5)
    a1 = assets(); print("5 more swaps in 5 s: untouched photos marked offline or trashed at any time: %d; rows of untouched photos rewritten: %d of %d" % (len(bad), sum(a0[k][2] != a1[k][2] for k in a0 if k in a1 and k[0] not in touched), len(a0)))
    cfg(False); im_scan(); im_wait(); a2 = assets(); print("a scan afterwards still changes: %s" % [k[0] for k in a2 if a2[k][:2] != a1.get(k, ("",))[:2]])
def dbid(p): return sh("""docker exec pg_immich_postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$0"' "select id from asset where \\"originalPath\\"='/mnt/view/%s'" """ % p).split("\n")[0]
def copy():
    for o, n in ((X["m_rename"], "2025/06/PORTRAIT_01_2-new.jpg"), (X["m_move"], "2025/moved/PORTRAIT_01_3.jpg"), (X["m_rendir0"], X["m_rendir0"].replace("/05/", "/05-trip/"))):
        a, b = dbid(o), im(n)["id"]; print("%s -> %s\n  before: %s" % (o, n, im_state(n))); sc = "/mnt/view/%s.xmp" % n; x0 = sh("docker exec pg_immich_server cat '%s' | md5sum" % sc, ok=False)[:8]
        s, r = immich.call("PUT", "/assets/copy", dict(sourceId=a, targetId=b, sidecar=False)); quiet(); print("  copy (sidecar:false): HTTP %s %s\n  after:  %s; sidecar file changed: %s" % (s, r or "", im_state(n), sh("docker exec pg_immich_server cat '%s' | md5sum" % sc, ok=False)[:8] != x0))
def sidecar():
    p = "2025/06/PORTRAIT_05_5.jpg"; print("before:              ", im_state(p)); im_scan(); im_wait(); print("library scan:        ", im_state(p))
    t = time.time(); s, r = immich.call("PUT", "/jobs/sidecar", dict(command="start", force=False)); u = until(lambda: "fromsidecar" in im_state(p), 20); im_wait(); print("sidecar job, missing: HTTP %s, %s: %s" % (s, after(u), im_state(p)))
    if u is None: s, r = immich.call("PUT", "/jobs/sidecar", dict(command="start", force=True)); u = until(lambda: "fromsidecar" in im_state(p), 30); im_wait(); print("sidecar job, all:     HTTP %s, %s: %s" % (s, after(u), im_state(p)))
    else:
        q = O + p + ".xmp"; b = open(q).read(); open(q, "w").write(b.replace("fromsidecar", "changedsidecar")); refresh(L()); im_scan(); im_wait(); print("content of the same sidecar changed, library scan:", im_state(p))
        immich.call("PUT", "/jobs/sidecar", dict(command="start", force=False)); im_wait(); print("  sidecar job, missing:", im_state(p)); immich.call("PUT", "/jobs/sidecar", dict(command="start", force=True)); time.sleep(1); im_wait(); print("  sidecar job, all:    ", im_state(p))
        immich.call("POST", "/assets/jobs", dict(assetIds=[im(p)["id"]], name="refresh-metadata")); time.sleep(1); im_wait(); print("  refresh-metadata for this photo:", im_state(p))
if __name__ == "__main__": {"watch": watch, "watch2": watch2, "copy": copy, "sidecar": sidecar}[sys.argv[1]]()
