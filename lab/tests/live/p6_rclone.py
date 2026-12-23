#!/usr/bin/env python3
"""Both real apps with an rclone (SFTP) mount as the master.   sudo [LOWER=rclone] ./p6_rclone.py scan|table|kill [nocleanup]
scan: full re-read of the library by both apps (run once per LOWER). table: operations in both directions (daemon.py runs with LOWER=rclone).
kill: SIGKILL of the read rclone while the apps run, both apps scan, then recovery (daemon.py stopped)."""
from p3_live import *
from p4b_trash import psql
D = "rc/"
def jobs(names, force=True): [immich.call("PUT", "/jobs/" + n, dict(command="start", force=force)) for n in names]
def tim(f): t = time.time(); f(); return round(time.time() - t, 1)
def scan():
    n = sh("cd %soriginals && find . -type f | wc -l; du -sh . | cut -f1" % (DISK + "/")).split(); print("## lower %s: %s files, %s; app caches of the kernel and rclone's page cache dropped before every line" % (KIND, n[0], n[1]))
    def cold(label, f):
        sh("flock %s/scratch/caches.lock sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'" % P); print("  %-58s %5.1f s" % (label, tim(f)), flush=True)
    cold("Immich: library scan (list and stat, nothing changed)", lambda: (im_scan(), time.sleep(.5), im_wait()))
    cold("Immich: metadata of every photo again", lambda: (jobs(["metadataExtraction"]), time.sleep(1), im_wait()))
    cold("Immich: thumbnails of every photo again", lambda: (jobs(["thumbnailGeneration"]), time.sleep(1), im_wait()))
    cold("PhotoPrism: index, nothing changed", pp_index)
    cold("PhotoPrism: complete rescan", lambda: pp.call("POST", "/api/v1/index", dict(path="/", rescan=True, cleanup=False)))
def counts():
    a = psql("""select count(*) filter (where "deletedAt" is null and not "isOffline"), count(*) filter (where "isOffline"), count(*) filter (where "deletedAt" is not null and not "isOffline") from asset where "libraryId"='%s'""" % LIB).split("|")
    b = sql("select sum(f.file_missing=0 and p.deleted_at is null), sum(f.file_missing=1) from files f join photos p on p.id=f.photo_id where f.file_root='/'").split("\t"); c = sql("select sum(photo_quality>=0 and deleted_at is null), count(*) from photos").split("\t")
    return "Immich: %s in the timeline, %s offline, %s in trash | PhotoPrism files: %s present, %s missing; photos: %s of %s visible" % (*a, *b, *c)
def ready(p): return until(lambda: vis(p) and pvis(p), 60)
def table():
    names = "m_rename m_move m_delete m_replace m_meta m_side i_delete i_rate p_delete p_move p_edit keep".split(); al = immich.call("GET", "/albums")[1]; al = [a for a in al if a["albumName"] == "live-probes"][0]["id"]
    q = {n: "%s%s.jpg" % (D, n) for n in names}; q["m_rendir"] = D + "dir/m_rendir.jpg"; pal = [a for a in pp.call("GET", "/api/v1/albums?count=100&type=album")[1] if a["Title"] == "live-probes"][0]["UID"]
    for i, (n, p) in enumerate(q.items()): put(newjpg("rc_%s.jpg" % n, "2027:01:%02d 10:00:00" % (i + 1), src="2025/06/PORTRAIT_%s.jpg" % ("01_1", "03_1", "05_4")[i % 3], bright="0.%02d" % (i * 2)), p)
    for p in q.values(): assert ready(p) is not None, p
    quiet(); uid = lambda p: re.search(r"uid=(\S+)", pp_state(p)).group(1)
    for n, p in q.items():
        a = im(p)["id"]; immich.call("PUT", "/assets/" + a, dict(isFavorite=True, description="im " + n, rating=4)); immich.call("PUT", "/albums/%s/assets" % al, dict(ids=[a])); u = uid(p); pp.call("PUT", "/api/v1/photos/" + u, dict(Caption="pp " + n, CaptionSrc="manual")); pp.call("POST", "/api/v1/photos/%s/like" % u); pp.call("POST", "/api/v1/albums/%s/photos" % pal, dict(photos=[u]))
    time.sleep(4); quiet(); print("prepared %d photos: favourite, album, description/caption" % len(q))
    def m(label, p, do, fi, fp, new=None):
        h("master: " + label); before(p); do(); poke(); r = both(fi, fp); quiet(); show(r, new or p)
    r = D + "add.jpg"; h("master: add a photo"); put(newjpg("rc_add.jpg", "2027:02:01 10:00:00", bright="0.31"), r); x = both(lambda: vis(r), lambda: pvis(r)); quiet(); show(x, r)
    p = q["m_delete"]; m("delete", p, lambda: os.unlink(O + p), lambda: not vis(p), lambda: not pvis(p))
    p1 = q["m_rename"]; n1 = D + "m_rename-new.jpg"; m("rename a file", p1, lambda: os.rename(O + p1, O + n1), lambda: vis(n1), lambda: pvis(n1), n1)
    p2 = q["m_move"]; n2 = "rc2/m_move.jpg"; os.makedirs(O + "rc2"); m("move a file to another directory", p2, lambda: os.rename(O + p2, O + n2), lambda: vis(n2), lambda: pvis(n2), n2)
    p3 = q["m_rendir"]; n3 = D + "dir-new/m_rendir.jpg"; m("rename a directory", p3, lambda: os.rename(O + D + "dir", O + D + "dir-new"), lambda: vis(n3), lambda: pvis(n3), n3)
    p4 = q["m_replace"]; g = newjpg("rc_repl.jpg", "2027:01:04 10:00:00", src="2025/06/PORTRAIT_03_1.jpg", bright="0.4"); th = im(p4)["thumbhash"]; fh = lambda: sql("select file_hash from files where file_name='%s' and file_missing=0" % p4); f0 = fh()
    m("replace the picture", p4, lambda: put(g, p4), lambda: im(p4) and im(p4)["thumbhash"] != th, lambda: fh() != f0)
    for n in ("m_meta",):
        p5 = q[n]; sh("cp %s %s/m.jpg && exiftool -q -overwrite_original -Rating=2 -XMP-dc:Description=frommaster -ImageDescription=frommaster %s/m.jpg" % (O + p5, TMP, TMP)); f1 = sql("select file_hash from files where file_name='%s' and file_missing=0" % p5)
        m("change metadata in the file (user has edits in both apps)", p5, lambda: put(TMP + "/m.jpg", p5), lambda: "frommaster" in im_state(p5), lambda: sql("select file_hash from files where file_name='%s' and file_missing=0" % p5) != f1)
    p = q["i_delete"]; h("Immich: delete for good -> master -> PhotoPrism"); s, y = immich.call("DELETE", "/assets", dict(ids=[im(p)["id"]], force=True)); r_ = both(lambda: not have(p), lambda: not pvis(p)); quiet(); print("  left the master %s, gone in PhotoPrism %s; trash/: %s" % (after(r_[0]), after(r_[1]), intrash(p)))
    h("Immich: upload -> master -> PhotoPrism"); e = ORI + "eingang/immich"; b0 = set(os.listdir(e)); immich.upload(newjpg("rc_imup.jpg", "2027:02:04 10:00:00", bright="0.33")); new = lambda: sorted(x for x in set(os.listdir(e)) - b0 if not x.endswith("tmp")); r_ = both(lambda: new(), lambda: new() and pvis("eingang/immich/" + new()[0])); quiet(); print("  in the master %s, in PhotoPrism %s" % (after(r_[0]), after(r_[1])))
    p = q["i_rate"]; h("Immich: description and rating"); immich.call("PUT", "/assets/" + im(p)["id"], dict(description="edited in immich", rating=1)); u = until(lambda: "edited in immich" in sh("cat %s/meta/immich/%s.xmp" % (DISK, p), ok=False), 20); quiet(); print("  sidecar in meta/ %s; PhotoPrism %s" % (after(u), pp_state(p)))
    pw = pp.password(); W = "http://127.0.0.1:2342/originals/"; dav = lambda a: sh("curl -sS -o /dev/null -w '%%{http_code}' -u 'admin:%s' %s" % (pw, a))
    p = q["p_delete"]; h("PhotoPrism: delete for good -> master -> Immich"); u = uid(p); pp.call("POST", "/api/v1/batch/photos/archive", dict(photos=[u])); pp.call("POST", "/api/v1/batch/photos/delete", dict(photos=[u])); r_ = both(lambda: not have(p), lambda: not vis(p)); quiet(); print("  left the master %s, gone from Immich %s; trash/: %s" % (after(r_[0]), after(r_[1]), intrash(p)))
    n = D + "dav.jpg"; h("PhotoPrism: upload (WebDAV) -> master -> Immich"); c = dav("-T %s %s%s" % (newjpg("rc_dav.jpg", "2027:02:05 10:00:00", bright="0.35"), W, n)); r_ = both(lambda: have(n), lambda: vis(n)); quiet(); print("  HTTP %s: in the master %s, in Immich %s" % (c, after(r_[0]), after(r_[1])))
    p = q["p_move"]; n = "rc2/p_move.jpg"; h("PhotoPrism: move a file (WebDAV) -> master -> Immich"); before(p); c = dav("-X MOVE -H 'Destination: %s%s' %s%s" % (W, n, W, p)); r_ = both(lambda: have(n), lambda: vis(n)); quiet(); print("  HTTP %s; in the master %s, in Immich %s\n  after:  Immich     %s\n          PhotoPrism %s" % (c, after(r_[0]), after(r_[1]), im_state(n), pp_state(n)))
    h("control: untouched photo"); before(q["keep"])
def kill():
    CL = "nocleanup" not in sys.argv; u = re.search(r"uid=(\S+)", pp_state(D + "keep.jpg")).group(1); pp.call("PUT", "/api/v1/photos/" + u, dict(Caption="pp keep", CaptionSrc="manual")); pp.call("POST", "/api/v1/photos/%s/like" % u); print("keep: PhotoPrism %s" % pp_state(D + "keep.jpg"))
    look = lambda: "; ".join("%s: %s" % (a, sh("docker exec %s sh -c 'ls %s | wc -l; head -c 10 %s/rc/keep.jpg | wc -c' 2>&1" % (CT[a], d, d), ok=False).replace("\n", " ")[:150]) for a, d in (("immich", "/mnt/view"), ("photoprism", "/live/view")))
    m0 = sh("cd %s && find . -type f | sort | sha256sum" % ORI); w0 = L().run(); s0 = counts(); print("before: %s\n  views (entries, bytes readable) %s" % (s0, look()))
    pid = int(open(P + "/scratch/live-ro.pid").read()); assert "rclone" in sh("ps -o comm= -p %d" % pid); os.kill(pid, 9); time.sleep(1); print("\nread rclone killed (SIGKILL)\n  views %s\n  the service's own check says the views are alive: %s" % (look(), {a: alive(a) for a in CT}))
    for i in (1, 2):
        s, r = immich.call("POST", "/libraries/%s/scan" % LIB); time.sleep(2); im_wait(); t = time.time(); s2, r2 = pp.call("POST", "/api/v1/index", dict(path="/", rescan=False, cleanup=i == 2 and CL)); time.sleep(1)
        print("scan %d in both apps%s: Immich HTTP %s, PhotoPrism HTTP %s after %.0f s\n  %s" % (i, " (PhotoPrism with cleanup)" if i == 2 and CL else "", s, s2, time.time() - t, counts()))
    print("  Immich's log: %s" % sh("docker logs --since 40s pg_immich_server 2>&1 | sed 's/\\x1b\\[[0-9;]*m//g' | grep -iE 'offline|import path|stale|ENOTCONN|scan of|ESTALE' | cut -c30-230 | sort | uniq -c | sort -rn | head -6", ok=False)); print("  PhotoPrism's log: %s" % sh("docker logs --since 40s pg_photoprism 2>&1 | grep -iE 'stale|warn|error|removed|purge|empty' | sed 's/time=\"[^\"]*\" //' | cut -c1-200 | sort | uniq -c | sort -rn | head -6", ok=False))
    d = L().run(); print("  live pass meanwhile: %s; master listing unchanged: %s" % ({k: v for k, v in d.items() if v and k != "masked"} or "nothing to carry over", sh("cd %s && find . -type f | sort | sha256sum" % ORI) == m0))
    sh("umount -l %s" % RD, ok=False); rmount(RD, RDOPT); print("\nrclone started again, nothing else\n  views %s" % look())
    f, _ = refresh(L()); print("views swapped onto the new mount, containers NOT restarted (frozen %.2f s)\n  views %s" % (f, look()))
    s, r = immich.call("POST", "/libraries/%s/scan" % LIB); time.sleep(2); im_wait(); pp_index(); print("scan in both apps\n  %s\n  same as before the kill: %s\n  keep: Immich %s\n        PhotoPrism %s" % (counts(), counts() == s0, im_state(D + "keep.jpg"), pp_state(D + "keep.jpg")))
if __name__ == "__main__": {"scan": scan, "table": table, "kill": kill}[sys.argv[1]]()
