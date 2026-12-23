#!/usr/bin/env python3
"""A photo is deleted in the master, both apps scan, then ANOTHER picture comes back under the same path. What do the apps show?   (daemon.py stopped)"""
from p3_live import *
import hashlib
p = "2025/06/WW_9.jpg"
def st(t):
    a = im(p); f = O + p; e = immich.call("GET", "/assets/" + a["id"])[1]["exifInfo"] if a else {}
    print("%-34s file %-7s Immich %s size %-7s date %s thumbnail %s | PhotoPrism %s" % (t, os.path.getsize(f) if os.path.exists(f) else "gone", a["id"][:8] + (" fav" if a["isFavorite"] else "") if vis(p) else "not shown", e.get("fileSizeInByte"), str(e.get("dateTimeOriginal"))[:10], (a or {}).get("thumbhash"), "right" if os.path.exists(f) and sql("select file_hash from files where file_name='%s' and file_missing=0" % p) == hashlib.sha1(open(f, "rb").read()).hexdigest() else "absent" if pp_state(p) == "absent" else "WRONG"), flush=True)
def scan(): im_scan(); im_wait(); time.sleep(1); im_wait(); pp_index()
immich.call("PUT", "/assets/" + im(p)["id"], dict(isFavorite=True)); st("before"); os.unlink(O + p); refresh(L()); scan(); st("deleted, scanned")
g = newjpg("other9.jpg", "2026:08:09 10:00:00", src="2025/06/PORTRAIT_03_1.jpg", bright="0.05"); shutil.copyfile(g, O + p); refresh(L()); scan(); st("other picture, 1st scan"); scan(); st("2nd scan"); scan(); st("3rd scan")
