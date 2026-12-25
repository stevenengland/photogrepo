#!/usr/bin/env python3
"""Part 3: one operation after the other, in every direction, with daemon.py running. Prints the time from the end of the
user's action until the other side shows it, and the state of the photo afterwards.
    sudo ./p3_live.py master1|master2|master3|immich|photoprism     (parts share the apps: one after the other)"""
from stack import *
from p3_prepare import PROBES as X
TR = P + "/scratch/live-trigger.d/x"; TMP = P + "/scratch/live-new"; os.makedirs(TMP, exist_ok=True); ORI = DISK + "/originals/"
def h(s): print("\n### " + s, flush=True)
def newjpg(name, date, src="2025/06/PORTRAIT_05_6.jpg", bright=None):
    p = "%s/%s" % (TMP, name); sh("ffmpeg -v error -y -i '%s' -vf eq=brightness=%s -q:v 3 '%s' && exiftool -q -overwrite_original -DateTimeOriginal='%s' '%s'" % (O + src, bright or "0.%02d" % (sum(name.encode()) % 20), p, date, p)); return p
def put(src, rel): os.makedirs(os.path.dirname(O + rel), exist_ok=True); shutil.copyfile(src, O + rel + ".pg-tmp"); os.rename(O + rel + ".pg-tmp", O + rel); open(TR, "w").close()
def poke(): open(TR, "w").close()
def after(t): return "after %s s" % t if t is not None else "NOT seen in time"
def show(r, p): print("  Immich     %-17s %s\n  PhotoPrism %-17s %s" % (after(r[0]), im_state(p), after(r[1]), pp_state(p)), flush=True)
def before(p): print("  before: Immich     %s\n          PhotoPrism %s" % (im_state(p), pp_state(p)))
def both(fi, fp, limit=40):
    t = time.time(); r = [None, None]
    while time.time() - t < limit and None in r:
        if r[0] is None and fi(): r[0] = round(time.time() - t, 1)
        if r[1] is None and fp(): r[1] = round(time.time() - t, 1)
        time.sleep(.2)
    return r
def quiet(): time.sleep(1); im_wait()
vis = lambda p: (lambda a: bool(a) and not a["isTrashed"])(im(p)); pvis = lambda p: pp_state(p) != "absent"
have = lambda p: os.path.exists(ORI + p)
intrash = lambda p: sh("cd %s/trash && find . -name '%s'" % (DISK, os.path.basename(p))) or "nothing"

def master1():
    h("master: add a photo"); n = "2026/02/LIVE_add.jpg"; put(newjpg("LIVE_add.jpg", "2026:02:03 10:00:00"), n); r = both(lambda: vis(n), lambda: pvis(n)); quiet(); show(r, n)
    h("master: delete"); p = X["m_delete"]; before(p); os.unlink(O + p); poke(); r = both(lambda: not vis(p), lambda: not pvis(p)); quiet(); show(r, p)
    for k, new, label in (("m_rename", "2025/06/PORTRAIT_01_2-new.jpg", "rename a file"), ("m_move", "2025/moved/PORTRAIT_01_3.jpg", "move a file to another directory")):
        p = X[k]; h("master: " + label); before(p)
        os.makedirs(os.path.dirname(O + new), exist_ok=True); os.rename(O + p, O + new); poke(); r = both(lambda: vis(new), lambda: pvis(new)); quiet(); show(r, new); print("  old path:  Immich %s | PhotoPrism %s" % (im_state(p), pp_state(p)))
def master2():
    h("master: rename a directory (%d files)" % len(os.listdir(O + "2024/05"))); p, q = X["m_rendir0"], X["m_rendir0"].replace("/05/", "/05-trip/"); before(p)
    os.rename(O + "2024/05", O + "2024/05-trip"); poke(); r = both(lambda: vis(q), lambda: pvis(q)); quiet(); show(r, q)
    h("master: replace the picture (edited in another program)"); p = X["m_replace"]; before(p); t0 = im(p).get("thumbhash"); s0 = sql("select file_hash from files where file_name='%s' and file_missing=0" % p)
    f = newjpg("edit.jpg", "2025:06:15 12:00:00", p); sh("ffmpeg -v error -y -i %s -vf hue=s=0 -q:v 3 %s/e2.jpg && exiftool -q -overwrite_original -tagsfromfile %s %s/e2.jpg" % (f, TMP, f, TMP)); put(TMP + "/e2.jpg", p)
    r = both(lambda: im(p) and im(p).get("thumbhash") != t0, lambda: sql("select file_hash from files where file_name='%s' and file_missing=0" % p) != s0); quiet(); show(r, p)
def master3():
    for p, lab in ((X["m_touchmeta"], "photo with user edits in both apps"), ("2025/06/PORTRAIT_05_4.jpg", "photo without user edits")):
        h("master: change metadata inside the file (exiftool: rating, description, keyword), " + lab); before(p)
        sh("cp %s %s/m.jpg && exiftool -q -overwrite_original -Rating=2 -XMP-dc:Description=frommaster -ImageDescription=frommaster -Keywords=masterkey -Subject=masterkey %s/m.jpg" % (O + p, TMP, TMP)); put(TMP + "/m.jpg", p)
        r = both(lambda: "frommaster" in im_state(p), lambda: "frommaster" in pp_state(p), 14); quiet(); show(r, p)
    p = "2025/06/PORTRAIT_05_5.jpg"; h("master: add an XMP sidecar"); before(p)
    open(TMP + "/s.xmp", "w").write('<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmp:Rating="3"><dc:description><rdf:Alt><rdf:li xml:lang="x-default">fromsidecar</rdf:li></rdf:Alt></dc:description><dc:subject><rdf:Bag><rdf:li>sidekey</rdf:li></rdf:Bag></dc:subject></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
    put(TMP + "/s.xmp", p + ".xmp"); r = both(lambda: "fromsidecar" in im_state(p), lambda: "fromsidecar" in pp_state(p), 14); quiet(); show(r, p)
def immich_():
    h("Immich: delete for good -> master -> PhotoPrism"); p = X["i_delete"]; s, r = immich.call("DELETE", "/assets", dict(ids=[im(p)["id"]], force=True)); assert s == 204, r
    r = both(lambda: not have(p), lambda: not pvis(p)); quiet(); print("  left the master %s, gone in PhotoPrism %s; Immich: %s; trash/: %s" % (after(r[0]), after(r[1]), im_state(p), intrash(p)))
    h("Immich: upload (web or phone) -> master -> PhotoPrism"); f = newjpg("LIVE_imup.jpg", "2026:02:04 10:00:00"); e = ORI + "eingang/immich"; b = set(os.listdir(e)); s, r = immich.upload(f); assert s in (200, 201), r
    new = lambda: sorted(x for x in set(os.listdir(e)) - b if not x.endswith("tmp")); t = time.time(); a = until(new, 40); nm = "eingang/immich/" + (new() or ["?"])[0]; c = until(lambda: pvis(nm), 40); c = c and round(time.time() - t, 1); quiet()
    print("  in the master %s, in PhotoPrism %s: %s; copies in Immich: %d" % (after(a), after(c), pp_state(nm), len(immich.find("LIVE_imup.jpg"))))
    h("Immich: change description and rating -> does PhotoPrism get it?"); p = X["i_meta"]; b = pp_state(p); immich.call("PUT", "/assets/" + im(p)["id"], dict(description="edited in immich", rating=1)); m = until(lambda: "edited in immich" in sh("cat %s/meta/immich/%s.xmp" % (DISK, p), ok=False), 20); time.sleep(4); print("  sidecar copied to meta/immich/ %s; PhotoPrism unchanged: %s" % (after(m), b == pp_state(p)))
def photoprism_():
    pw = pp.password(); dav = lambda a: sh("curl -sS -o /dev/null -w '%%{http_code}' -u 'admin:%s' %s" % (pw, a)); B = "http://127.0.0.1:2342/originals/"; uid = lambda p: re.search(r"uid=(\S+)", pp_state(p)).group(1)
    h("PhotoPrism: delete for good -> master -> Immich"); p = X["p_delete"]; u = uid(p); pp.call("POST", "/api/v1/batch/photos/archive", dict(photos=[u])); s, r = pp.call("POST", "/api/v1/batch/photos/delete", dict(photos=[u])); assert s == 200, r
    r = both(lambda: not have(p), lambda: not vis(p)); quiet(); print("  left the master %s, gone from Immich's timeline %s; Immich: %s; trash/: %s" % (after(r[0]), after(r[1]), im_state(p), intrash(p)))
    h("PhotoPrism: upload by WebDAV -> master -> Immich"); f = newjpg("LIVE_dav.jpg", "2026:02:05 10:00:00"); n = "2026/02/LIVE_dav.jpg"; c = dav("-T %s %s%s" % (f, B, n)); r = both(lambda: have(n), lambda: vis(n)); quiet(); print("  HTTP %s: in the master %s, in Immich %s: %s" % (c, after(r[0]), after(r[1]), im_state(n)))
    h("PhotoPrism: upload by the web page -> master -> Immich"); f = newjpg("LIVE_web.jpg", "2026:02:06 10:00:00", bright="0.13"); tree = lambda: {os.path.relpath(os.path.join(d, y), ORI) for d, _, z in os.walk(ORI) for y in z if not y.endswith("tmp")}; b = tree(); t = time.time(); pp.upload([f]); a = until(lambda: tree() - b, 40); nm = (sorted(tree() - b) or ["?"])[0]; c = until(lambda: vis(nm), 40); c = c and round(time.time() - t, 1); quiet(); print("  in the master %s after the upload finished as %s, in Immich %s after its start: %s" % (after(a), nm, after(c), im_state(nm)))
    h("PhotoPrism: move a file (WebDAV) -> master -> Immich"); p = X["p_rename"]; q = "2025/06/PORTRAIT_02_3-pp.jpg"; before(p); c = dav("-X MOVE -H 'Destination: %s%s' %s%s" % (B, q, B, p))
    r = both(lambda: have(q), lambda: vis(q)); quiet(); print("  HTTP %s; in the master %s, in Immich %s\n  after:  Immich     %s\n          old path   %s\n          PhotoPrism %s" % (c, after(r[0]), after(r[1]), im_state(q), im_state(p), pp_state(q)))
    h("PhotoPrism: change the caption -> does it reach the view, the master or Immich?"); p = X["p_meta"]; b = im_state(p); s, r = pp.call("PUT", "/api/v1/photos/" + uid(p), dict(Caption="edited in photoprism", CaptionSrc="manual")); time.sleep(8); print("  HTTP %d; files in write layer or master with the text: %s; Immich unchanged: %s" % (s, sh("grep -rl 'edited in photoprism' %s %s | wc -l" % (L().uppers["photoprism"], ORI), ok=False), b == im_state(p)))
    h("control: untouched photo"); before(X["keep"])
if __name__ == "__main__": {"master1": master1, "master2": master2, "master3": master3, "immich": immich_, "photoprism": photoprism_}[sys.argv[1]]()
