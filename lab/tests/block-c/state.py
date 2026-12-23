#!/usr/bin/env python3
"""Print the Immich state that must survive a refresh, one line per fact (diff-able)."""
import sys
import immich

def one(name):
    r = [a for a in immich.find(name) if a["originalFileName"] == name]
    return r[0] if r else None

s, st = immich.call("GET", "/assets/statistics")
print("assets total=%s images=%s videos=%s" % (st.get("total"), st.get("images"), st.get("videos")))
s, tr = immich.call("GET", "/assets/statistics?isTrashed=true"); print("trashed total=%s" % tr.get("total"))
s, albums = immich.call("GET", "/albums")
for al in albums:
    s, d = immich.call("GET", "/albums/" + al["id"])
    print("album %r id=%s assets=%s" % (d["albumName"], d["id"][:8], sorted(a["originalFileName"] for a in d.get("assets", [])) or d.get("assetCount")))
s, pp = immich.call("GET", "/people?withHidden=true")
for p in sorted(pp["people"], key=lambda p: p["id"]):
    s, ps = immich.call("GET", "/people/%s/statistics" % p["id"])
    print("person id=%s assets=%s" % (p["id"][:8], ps.get("assets")))
for name in sys.argv[1:]:
    a = one(name)
    if not a:
        print("asset %s: NOT FOUND" % name); continue
    s, a = immich.call("GET", "/assets/" + a["id"]); e = a.get("exifInfo") or {}
    print("asset %s id=%s path=%s trashed=%s offline=%s fav=%s vis=%s edited=%s desc=%r rating=%s date=%s tags=%s people=%d" % (
        name, a["id"][:8], a["originalPath"], a["isTrashed"], a["isOffline"], a["isFavorite"], a["visibility"], a.get("isEdited"),
        e.get("description"), e.get("rating"), (e.get("dateTimeOriginal") or "")[:10], [t["name"] for t in a.get("tags") or []], len(a.get("people") or [])))
