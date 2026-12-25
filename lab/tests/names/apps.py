#!/usr/bin/env python3
"""Both real apps on views with their own names (names.py), over a copy of the lab master. Immich: policy stable, PhotoPrism: follow.
    sudo ./apps.py start|renames|apprename|reuse|dead|stop        (save the apps before and restore them after: redirect-dir/r4-apps.sh)"""
import os, sys
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H + "/../live", H + "/../../names"]
import stack
from p6_rclone import *
import names
from p3_prepare import PROBES as X, prepare
SD = P + "/scratch/names-apps"; OP = "docker exec %s sh -c '%s'"
def N(): return names.Names(RW, SD + "/names.json", {"immich": {"policy": "stable"}, "photoprism": {"policy": "follow"}})
def layer(a, n): return "%s/%s/n%d" % (UP, a, n)
def renew(first=False, lo=None):
    """one pass and the swap, the apps are frozen meanwhile"""
    old = 0 if first else gen(); n = old + 1; lo = lo or (stack.lower(n)); t = time.time(); u = lambda a, k: "%s/%s/u%d" % (UP, a, k)
    first or sh("docker pause " + " ".join(CT.values()))
    try:
        r = N().cycle({a: u(a, old) for a in CT}, {a: (layer(a, n), u(a, n)) for a in CT})
        for a in CT: os.makedirs("%s/%s/w%d" % (UP, a, n)); swapview.swap("%s/%s/view" % (V, a), layer(a, n) + "::" + lo, u(a, n), "%s/%s/w%d" % (UP, a, n))
    finally: first or sh("docker unpause " + " ".join(CT.values()))
    open(GF, "w").write(str(n)); first or sh("umount -l %s/%d" % (GEN, old), ok=False); print("  [pass and swap: %.2f s; %s]" % (time.time() - t, {k: v for k, v in r.items() if v} or "nothing from the apps"), flush=True); return r
import swapview
def scan2():
    for _ in 1, 2: im_scan(); time.sleep(1); im_wait()
    pp_index(); time.sleep(1); im_wait()
def listing(): return {os.path.relpath(os.path.join(d, f), ORI) for d, _, fs in os.walk(ORI) for f in fs}
def same(label, a, b): print("  %-58s %s" % (label, "SAME" + ("  " + a[:170] if isinstance(a, str) else "  (%d files)" % len(a)) if a == b else "DIFFERENT\n      %s\n      %s" % (a, b)), flush=True)
def start():
    sh("umount -l %s/*/view %s/*" % (V, GEN), ok=False)
    for d in (DISK, UP, V, GEN, SD): shutil.rmtree(d, ignore_errors=True)
    os.makedirs(SD); os.makedirs(P + "/scratch/live-trigger.d", exist_ok=True); s0 = counts(); print("before: " + s0); sh("cp -a %s/nasdisk/ext4/master %s" % (P, DISK))
    sh("docker stop -t 30 pg_photoprism pg_immich_server")
    for a in CT: os.makedirs("%s/%s/view" % (V, a)); os.makedirs("%s/%s" % (UP, a)); sh("cp -a %s/local/ext4/views/%s/upper %s/%s/u0" % (P, a, UP, a))
    renew(first=True); sh("docker rm pg_photoprism pg_immich_server")
    for a in CT: compose(a, "up -d")
    up(); scan2(); same("both apps after the move to views with own names", s0, counts()); print("  names layers: %s" % sh("du -sh %s/*/n1 | cut -f1 | tr '\\n' ' '" % UP) + "for a library of " + sh("du -sh %s | cut -f1" % ORI))
    prepare(); renew(); scan2()
def renames():
    S = {k: im_state(X[k]) for k in X}; U = {k: pp_state(X[k]) for k in X}; c = counts()
    h("master: rename a file, move a file, rename a directory; Immich is scanned twice, PhotoPrism indexed once")
    new = {"m_rename": "2025/06/PORTRAIT_01_2-new.jpg", "m_move": "2025/moved/PORTRAIT_01_3.jpg", "m_rendir0": "2024/05-trip/IMG_0212.jpg"}; os.makedirs(O + "2025/moved", exist_ok=True)
    os.rename(O + X["m_rename"], O + new["m_rename"]); os.rename(O + X["m_move"], O + new["m_move"]); os.rename(O + "2024/05", O + "2024/05-trip"); renew(); scan2()
    for k, q in new.items(): same("%s: Immich, old name still, id/favourite/albums/people" % k, S[k], im_state(X[k])); same("%s: PhotoPrism under the new name" % k, U[k], pp_state(q))
    same("photos in both apps, none offline or missing by the renames", c.split("photos:")[0].split("|")[0], counts().split("photos:")[0].split("|")[0]); print("  " + counts()); print("  Immich's names that differ from the master: %d" % len(N().differences("immich")))
    h("picture data arrives through the renamed entry (Immich makes a new thumbnail)"); a = im(X["m_rename"])["id"]; s, r = immich.call("POST", "/assets/jobs", dict(assetIds=[a], name="regenerate-thumbnail")); time.sleep(2); im_wait()
    print("  original through Immich equals the master file: %s" % (sh(OP % (CT["immich"], "sha256sum < /mnt/view/" + X["m_rename"])) == sh("sha256sum < " + O + new["m_rename"])))
def apprename():
    pw = pp.password(); W = "http://127.0.0.1:2342/originals/"; dav = lambda a: sh("curl -sS -o /dev/null -w '%%{http_code}' -u 'admin:%s' %s" % (pw, a)); mv = lambda a, b: dav("-X MOVE -H 'Destination: %s%s' %s%s" % (W, b, W, a))
    p, q = X["p_rename"], "2025/my-order/best of.jpg".replace(" ", "-"); L0 = listing(); S = im_state(p); U = pp_state(p)
    h("PhotoPrism: move and rename a photo (WebDAV)"); sh(OP % (CT["photoprism"], "mkdir -p /live/view/2025/my-order")); print("  HTTP " + mv(p, q)); renew(); scan2()
    same("master: listing", L0, listing()); same("Immich", S, im_state(p)); same("PhotoPrism under its own name", U, pp_state(q)); print("  report: %s" % [d for d in N().differences("photoprism")])
    h("master renames the same photo now; PhotoPrism named it itself, so it keeps its name"); m = "2025/06/portrait-from-master.jpg"; os.rename(O + p, O + m); renew(); scan2(); same("Immich", S, im_state(p)); same("PhotoPrism", U, pp_state(q)); print("  master: %s" % m)
    h("adopt: PhotoPrism's name is taken over into the master on request"); N().adopt("photoprism", q); renew(); scan2(); print("  master has it: %s, old name gone: %s" % (have(q), not have(m))); same("Immich", S, im_state(p)); same("PhotoPrism", U, pp_state(q))
    h("PhotoPrism: rename a directory by WebDAV, then by mv in the container"); print("  WebDAV: HTTP " + mv("2023/06", "2023/06-mine")); n0 = listing(); k = sh("ls %s/photoprism/view/2023/06" % V).split(); sh(OP % (CT["photoprism"], "mv /live/view/2023/06 /live/view/2023/06-mine"), ok=False); r = renew(); scan2()
    same("master: listing", n0, listing()); print("  PhotoPrism has %d of %d files under the new directory; %s" % (sum(pp_state("2023/06-mine/" + f) != "absent" for f in k if f.endswith("jpg")), sum(f.endswith("jpg") for f in k), counts()))
    h("delete for good, each in the app where the photo has another name than in the master")
    a = X["m_rename"]; b = "2025/06/PORTRAIT_01_2-new.jpg"; s, r = immich.call("DELETE", "/assets", dict(ids=[im(a)["id"]], force=True)); renew(); scan2(); print("  Immich deleted %s: master's %s gone: %s, in trash/: %s, PhotoPrism: %s" % (a, b, not have(b), intrash(b), pp_state(b)))
    u = re.search(r"uid=(\S+)", pp_state(q)).group(1); pp.call("POST", "/api/v1/batch/photos/archive", dict(photos=[u])); pp.call("POST", "/api/v1/batch/photos/delete", dict(photos=[u])); renew(); scan2(); print("  PhotoPrism deleted %s: gone from the master: %s, Immich's %s: visible %s" % (q, not have(q), p, vis(p)))
def reuse():
    p = X["m_gone_back"]; S = im_state(p); U = pp_state(p); keep = TMP + "/back.jpg"; shutil.copy2(O + p, keep)
    h("master: delete a photo, then another picture gets its name"); os.unlink(O + p); renew(); scan2(); print("  after the delete: Immich visible %s" % vis(p)); put(newjpg("other.jpg", "2026:03:03 10:00:00", src="2025/06/PORTRAIT_05_5.jpg", bright="0.3"), p); renew(); scan2()
    n = p.replace(".jpg", " (2).jpg"); print("  Immich shows the new picture as %s\n    %s\n  the old name in Immich: visible %s" % (n, im_state(n), vis(p))); print("  PhotoPrism: %s\n    %s" % (n, pp_state(n)))
    h("the deleted photo comes back, under yet another name"); put(keep, "2026/back/again.jpg"); renew(); scan2(); same("Immich, at its old name", S, im_state(p)); print("  PhotoPrism before: %s\n             after:  %s" % (U, pp_state("2026/back/again.jpg")))
def dead():
    c = counts(); k = X["keep"]; S, U = im_state(k), pp_state(k); rmount(RD, RDOPT); print("views on rclone now"); renew(lo=RD + "/originals"); scan2(); same("counts after the move to rclone", c, counts())
    pid = int(open(P + "/scratch/live-ro.pid").read()); assert "rclone" in sh("ps -o comm= -p %d" % pid); os.kill(pid, 9); time.sleep(1); h("read rclone killed (SIGKILL), views not renewed")
    for a, d in (("immich", "/mnt/view"), ("photoprism", "/live/view")): print("  %s sees %s files; reading one: %s" % (a, sh(OP % (CT[a], "find %s -type f | wc -l" % d)), sh(OP % (CT[a], "sha256sum %s/%s" % (d, k)) + " 2>&1", ok=False)[-90:]))
    scan2(); same("counts after 2 Immich scans and 1 PhotoPrism index", c, counts()); pp_index(cleanup=True); time.sleep(2); same("counts after PhotoPrism index with cleanup", c, counts())
    sh("umount -l %s" % RD, ok=False); rmount(RD, RDOPT); fresh_(); renew(lo=RD + "/originals"); scan2(); same("counts after rclone is back and one renewal", c, counts()); same("Immich", S, im_state(k)); same("PhotoPrism", U, pp_state(k)); print("  reading works: %s" % (sh(OP % (CT["immich"], "sha256sum < /mnt/view/" + k)) == sh("sha256sum < " + O + k)))
def fresh_(): rc("vfs/refresh?recursive=true")
def stop_():
    for a in CT: compose(a, "down -t 30")
    sh("umount -l %s/*/view" % V, ok=False); sh("umount -l %s/*" % GEN, ok=False); sh("umount -l " + RD, ok=False)
    q = P + "/scratch/live-ro.pid"
    if os.path.exists(q): pid = open(q).read(); "rclone" in sh("ps -o comm= -p " + pid, ok=False) and sh("kill " + pid, ok=False); os.unlink(q)
    for d in (DISK, UP, V, GEN, SD, P + "/scratch/live-trigger.d", TMP): shutil.rmtree(d, ignore_errors=True)
    os.path.exists(GF) and os.unlink(GF); print("test stacks and trees removed")
if __name__ == "__main__":
    for x in sys.argv[1:]: {"start": start, "renames": renames, "apprename": apprename, "reuse": reuse, "dead": dead, "stop": stop_}[x]()
