#!/usr/bin/env python3
"""Give the probe photos user state in both apps (album, favourite, description/caption, rating) and print it."""
from stack import *
PROBES = {k: "2025/06/PORTRAIT_%s.jpg" % v for k, v in dict(m_rename="01_2", m_move="01_3", m_replace="01_4", m_delete="01_5", i_delete="02_1", p_delete="02_2", p_rename="02_3", m_touchmeta="03_1", p_meta="03_2", i_meta="03_3", m_gone_back="03_4", m_expire="03_5", m_ex_moved="05_2", keep="05_1").items()}
PROBES.update(m_rendir0="2024/05/IMG_0212.jpg", m_rendir1="2024/05/IMG_0213.jpg")
def prepare():
    for a in immich.call("GET", "/albums")[1]: a["albumName"] == "live-probes" and immich.call("DELETE", "/albums/" + a["id"])
    s, al = immich.call("POST", "/albums", dict(albumName="live-probes")); assert s == 201, al
    for a in pp.call("GET", "/api/v1/albums?count=100&type=album")[1]: a["Title"] == "live-probes" and pp.call("DELETE", "/api/v1/albums/" + a["UID"])
    s, r = pp.call("POST", "/api/v1/albums", dict(Title="live-probes", Favorite=False)); assert s in (200, 201), r; pal = r["UID"]
    for k, p in PROBES.items():
        a = im(p); assert a, p
        s, r = immich.call("PUT", "/assets/" + a["id"], dict(isFavorite=True, description="im " + k, rating=4)); assert s in (200, 201), r
        s, r = immich.call("PUT", "/albums/%s/assets" % al["id"], dict(ids=[a["id"]])); assert s in (200, 201), r
        u = sql("select p.photo_uid from files f join photos p on p.id=f.photo_id where f.file_name='%s' and f.file_missing=0" % p); assert u, p
        s, r = pp.call("PUT", "/api/v1/photos/" + u, dict(Caption="pp " + k, CaptionSrc="manual", Favorite=True)); assert s in (200, 201), r
        s, r = pp.call("POST", "/api/v1/photos/%s/like" % u); assert s in (200, 201), r
        s, r = pp.call("POST", "/api/v1/albums/%s/photos" % pal, dict(photos=[u])); assert s in (200, 201), r
    im_wait(); time.sleep(3)
    for k, p in PROBES.items(): print("%-12s %s\n   immich     %s\n   photoprism %s" % (k, p, im_state(p), pp_state(p)))
if __name__ == "__main__":
    prepare()
    f, d = refresh(L()); print("first refresh: apps frozen %.2f s; %s" % (f, {k: len(v) for k, v in d.items() if v}))
