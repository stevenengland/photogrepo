"""stack.py - both real apps on swappable views over a COPY of the lab master (root). Used by p3*.py and p4c."""
import json, os, re, shutil, subprocess, sys, time
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, H + "/../block-c", H + "/../block-d"]
import immich, pp, live, swapview
P = "/srv/pglab"; T = "live-master"; DISK = P + "/nasdisk/ext4/" + T; RW = P + "/nas/nfs4-ext4/" + T
UP = P + "/local/ext4/live-apps"; V = P + "/scratch/live-app-views"; GEN = P + "/scratch/live-app-gen"; GF = P + "/scratch/live-app-gen.n"
CT = {"immich": "pg_immich_server", "photoprism": "pg_photoprism"}; O = RW + "/originals/"
LIB = open(P + "/scratch/immich-lib.id").read().strip()
def sh(c, ok=True):
    r = subprocess.run(c, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if ok and r.returncode: raise SystemExit("%s\n%s" % (c, r.stdout))
    return r.stdout.strip()
def compose(a, cmd): return sh("cd %s/../../apps/%s && docker compose -f compose.yml -f %s/%s-live.override.yml --env-file .env %s" % (H, a, H, a, cmd))
# LOWER=rclone: read side = one rclone mount with the recommended options, refreshed by rc; write side = separate rclone mount without cache,
# state/ on local disk (results/2026-12-23-rclone). Everything else is the same as with NFS.
KIND = os.environ.get("LOWER", "nfs4"); RD = "/mnt/pglab/live-ro"; WR = "/mnt/pglab/live-rw"; SOCK = "/run/pglab-live/rc.sock"
RDOPT = "--read-only --allow-other --default-permissions --uid 0 --gid 0 --umask 022 --dir-cache-time 87600h --attr-timeout 0s --contimeout 5s --timeout 10s --low-level-retries 2 --rc --rc-addr unix://%s --rc-no-auth" % SOCK
# not --dir-cache-time 0s: rclone hangs with it after seconds of parallel use (p6b_rw_hang.py)
WROPT = "--allow-other --default-permissions --vfs-cache-mode off --dir-cache-time 100ms --contimeout 5s --timeout 10s --low-level-retries 2"
if KIND == "rclone": RW = P + "/local/ext4/live-repo"; O = RW + "/originals/"
def rmount(at, opt):
    """start rclone in the foreground, wait for the mount -> pid"""
    os.makedirs(at, exist_ok=True); os.makedirs(os.path.dirname(SOCK), mode=0o700, exist_ok=True); os.path.exists(SOCK) and at == RD and os.unlink(SOCK)
    p = subprocess.Popen(["rclone", "mount", "pgnas:" + DISK, at, "--config=/etc/pglab/rclone.conf", "--log-file=%s/scratch/live-%s.log" % (P, os.path.basename(at))] + opt.split(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(100):
        if os.path.ismount(at): open("%s/scratch/%s.pid" % (P, os.path.basename(at)), "w").write(str(p.pid)); return p.pid
        time.sleep(.1)
    raise SystemExit("rclone did not mount " + at)
def rc(cmd): return json.loads(sh("curl -fsS -m 60 -X POST --unix-socket %s http://localhost/%s" % (SOCK, cmd)))
def fresh():
    """the read mount learns what is on the NAS now"""
    if KIND == "rclone": r = rc("vfs/refresh?recursive=true"); assert set(r["result"].values()) == {"OK"}, r
def lower(n):
    if KIND == "rclone": fresh(); return RD + "/originals"
    m = "%s/%d" % (GEN, n); os.makedirs(m); sh("mount -t nfs -o ro,vers=4.2,nosharecache 127.0.0.1:%s/nasdisk-ro/ext4 %s" % (P, m)); return "%s/%s/originals" % (m, T)
def gen(): return int(open(GF).read())
def ups(n): return {a: "%s/%s/u%d" % (UP, a, n) for a in CT}
def L(): return live.Live(RW, ups(gen()), follow_sidecars=True)
def mount(n, lo): return [swapview.swap("%s/%s/view" % (V, a), lo, "%s/%s/u%d" % (UP, a, n), "%s/%s/w%d" % (UP, a, n)) for a in CT]
class Busy(Exception): pass
def refresh(l, freeze=True, limit=60, careful=True):
    """final pass, new write layers, new master mount, swap; the apps are frozen (docker pause) meanwhile. -> seconds frozen, pass result.
    While an app has a file open for writing the refresh is put off (Busy after limit seconds): the app would go on writing into the
    old write layer, and what it writes would be lost. careful=False leaves that check out (only to show the damage, p4e_race.py)."""
    old = gen(); n = old + 1; lo = None; end = time.time() + limit; first = {}
    while True:
        while careful and l.open_files():
            if time.time() > end: lo and sh("umount -l %s/%d; rmdir %s/%d" % (GEN, n, GEN, n), ok=False); raise Busy()
            time.sleep(.1)
        lo = lo or lower(n); t = time.time()
        if freeze: sh("docker pause " + " ".join(CT.values()))
        try:
            d = l.run()
            for k, v in d.items(): first.setdefault(k, []).extend(v)
            if careful and (d["pending"] or l.open_files()): continue             # opened in the last moment: unfreeze and wait again
            for a in CT: l.cut(a, "%s/%s/u%d" % (UP, a, n)); os.makedirs("%s/%s/w%d" % (UP, a, n))
            fresh(); mount(n, lo); break
        finally:
            if freeze: sh("docker unpause " + " ".join(CT.values()))
    f = time.time() - t; open(GF, "w").write(str(n)); sh("umount -l %s/%d" % (GEN, old), ok=False); return f, first
def to_rclone():
    """move the running stack from NFS to rclone, the apps keep running (LOWER=rclone)"""
    u = sh(". %s/../../setup/lab.env; echo $SMB_USER" % H); os.makedirs(RW, exist_ok=True); sh("chown -R %s: %s; chmod -R u=rwX,go=rX %s" % (u, DISK, DISK)); sh("cp -a %s/state %s/" % (DISK, RW)); sh("chown -R root: %s/state" % RW)
    for d in ("originals", "trash", "derived", "meta"): os.makedirs(DISK + "/" + d, exist_ok=True); sh("chown %s: %s/%s" % (u, DISK, d)); os.path.lexists(RW + "/" + d) or os.symlink(WR + "/" + d, RW + "/" + d)
    rmount(WR, WROPT); rmount(RD, RDOPT); f, d = refresh(L()); print("views on rclone, apps frozen %.2f s; %s" % (f, {k: v for k, v in d.items() if v and k != "masked"} or "nothing to carry over"))
def to_nfs():
    """back: state/ to the NAS copy, views on NFS again, rclone processes ended by pid"""
    global KIND, RW
    f, d = refresh(L()); sh("cp -a %s/state/. %s/state/" % (RW, DISK)); KIND = "nfs4"; RW = P + "/nas/nfs4-ext4/" + T; refresh(L())
    for m in (RD, WR): sh("umount -l " + m, ok=False); q = "%s/scratch/%s.pid" % (P, os.path.basename(m)); pid = open(q).read(); "rclone" in sh("ps -o comm= -p " + pid, ok=False) and sh("kill " + pid, ok=False); os.unlink(q)
    shutil.rmtree(P + "/local/ext4/live-repo"); print("views on NFS again")

def alive(a):
    """never let an app scan a dead or empty view: it would mark every photo as missing (p6-rclone-kill.log)"""
    try: return len(os.listdir("%s/%s/view" % (V, a))) > 0
    except OSError: return False

# ---- what a user sees
_nopath = {}
def im_scan(): s, r = immich.call("POST", "/libraries/%s/scan" % LIB); assert s in (200, 204), (s, r)
def im_wait():
    n = 0
    while n < 2: n = 0 if any(sum(q["statistics"][k] for k in ("active", "waiting", "delayed")) for q in immich.queues()) else n + 1; time.sleep(.3)
def im(path):
    """active (visible in the timeline) asset at a path of the library, or None"""
    a = [x for x in immich.find(os.path.basename(path)) if x["originalPath"] == "/mnt/view/" + path]
    return a[0] if a else None
def im_state(path):
    a = im(path)
    if not a: return "absent"
    s, a = immich.call("GET", "/assets/" + a["id"]); e = a.get("exifInfo") or {}
    s, al = immich.call("GET", "/albums?assetId=" + a["id"])
    return "id=%s%s%s fav=%s albums=%d people=%s desc=%r rating=%s" % (a["id"][:8], " TRASHED" if a["isTrashed"] else "", " OFFLINE" if a["isOffline"] else "", a["isFavorite"], len(al), sorted(p.get("name") or p["id"][:6] for p in a.get("people") or []), e.get("description"), e.get("rating"))
def pp_index(cleanup=False, path="/"): s, r = pp.call("POST", "/api/v1/index", dict(path=path, rescan=False, cleanup=cleanup)); assert s == 200, (s, r)
def sql(q): return sh("""docker exec pg_photoprism_mariadb sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" photoprism -N -B -e "$0"' "%s" """ % q)
def pp_state(path):
    r = sql("select p.photo_uid, p.photo_favorite, p.photo_title, p.photo_caption, p.deleted_at is not null, p.photo_quality, f.file_missing from files f join photos p on p.id=f.photo_id where f.file_root='/' and f.file_name='%s' and f.file_missing=0" % path)
    if not r: return "absent"
    u, fav, ti, cap, dele, q, miss = r.splitlines()[0].split("\t")
    al = sql("select count(*) from photos_albums a join albums b on b.album_uid=a.album_uid where a.photo_uid='%s' and a.hidden=0 and b.album_type='album'" % u)
    pe = sql("select distinct ifnull(nullif(m.marker_name,''),left(m.face_id,6)) from markers m join files f on f.file_uid=m.file_uid join photos p on p.id=f.photo_id where p.photo_uid='%s' and m.marker_type='face' and m.marker_invalid=0" % u).split("\n")
    return "uid=%s%s fav=%s albums=%s people=%s title=%r caption=%r" % (u, " ARCHIVED" if dele == "1" else "", fav, al, sorted(x for x in pe if x), ti, cap)
def until(f, limit=60, every=.25):
    t = time.time()
    while time.time() - t < limit:
        if f(): return round(time.time() - t, 1)
        time.sleep(every)
    return None

def start():
    sh("umount -l %s/*/view %s/*" % (V, GEN), ok=False)
    for d in (DISK, UP, V, GEN): shutil.rmtree(d, ignore_errors=True)
    sh("cp -a %s/nasdisk/ext4/master %s" % (P, DISK))
    for a in CT: os.makedirs("%s/%s/view" % (V, a)); os.makedirs("%s/%s" % (UP, a)); sh("cp -a %s/local/ext4/views/%s/upper %s/%s/u1; mkdir %s/%s/w1" % (P, a, UP, a, UP, a))
    open(GF, "w").write("1"); mount(1, lower(1)); l = L()
    for a in CT: l.set_base(a)
    c = "2023/07/IMG_0140.jpg"; l.st["held"]["immich"][c] = l.st["base"]["immich"][c]; l.save()       # the owner's open conflict stays open here too
    sh("docker stop -t 30 pg_photoprism pg_immich_server"); sh("docker rm pg_photoprism pg_immich_server")
    for a in CT: compose(a, "up -d")
    up(); print("both apps run on swappable views over a copy of the master")
def up():
    assert until(lambda: sh("curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping", ok=False).find("pong") > 0, 120) is not None, "immich"
    assert until(lambda: sh("curl -fsS -m 2 -o /dev/null -w ok http://127.0.0.1:2342/api/v1/status", ok=False).endswith("ok"), 120) is not None, "photoprism"
def stop():
    for a in CT: compose(a, "down -t 30")
    sh("umount -l %s/*/view" % V, ok=False); sh("umount -l %s/*" % GEN, ok=False)
    for d in (DISK, UP, V, GEN): shutil.rmtree(d, ignore_errors=True)
    os.path.exists(GF) and os.unlink(GF); print("test stacks and trees removed")
if __name__ == "__main__": {"start": start, "stop": stop, "to-rclone": to_rclone, "to-nfs": to_nfs}[sys.argv[1]]()
