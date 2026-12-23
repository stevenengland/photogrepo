#!/usr/bin/env python3
"""Small PhotoPrism API client for the lab (stdlib only); the web UI uses the same REST API.

    pp.py call METHOD PATH [JSON]     raw call, prints status and (shortened) JSON
    pp.py uid NAME                    photo UID for an original file name
    pp.py state NAME...               facts that must survive a refresh, one line each
    pp.py upload FILE...              web upload (two-step, as the UI does)
"""
import json, os, sys, time, urllib.error, urllib.request, uuid

BASE = os.environ.get("PP_URL", "http://127.0.0.1:2342")
ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../apps/photoprism/.env")
_sess = {}


def password():
    for line in open(ENV):
        if line.startswith("PP_ADMIN_PASSWORD="):
            return line.split("=", 1)[1].strip()


def call(method, path, body=None, raw=None, headers=None, auth=True):
    h = {"Accept": "application/json"}
    if auth:
        if not _sess:
            s, r = call("POST", "/api/v1/session", dict(username="admin", password=password()), auth=False)
            assert s == 200, (s, r)
            _sess.update(token=r.get("access_token") or r["id"], uid=r["user"]["UID"])
        h["X-Auth-Token"] = _sess["token"]
    data = raw
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    h.update(headers or {})
    try:
        with urllib.request.urlopen(urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=300) as r:
            t = r.read()
            try: return r.status, json.loads(t)
            except ValueError: return r.status, t.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        t = e.read().decode("utf-8", "replace")
        try: t = json.loads(t)
        except ValueError: pass
        return e.code, t
    except urllib.error.URLError as e:
        sys.exit("photoprism not reachable at %s: %s" % (BASE, e.reason))


def photos(q="", count=500, extra=""):
    s, r = call("GET", "/api/v1/photos?count=%d&merged=true&q=%s%s" % (count, urllib.request.quote(q), extra))
    assert s == 200, (s, r)
    return r


def by_name(name, extra=""):
    stem = os.path.splitext(name)[0]
    r = [p for p in photos("name:" + stem, extra=extra) if os.path.basename(p.get("FileName", "")) == name or p.get("OriginalName", "").endswith(name)]
    if not r:
        r = [p for p in photos("name:\"*%s*\"" % stem, extra=extra)]
    return r[0] if r else None


def upload(paths):
    call("GET", "/api/v1/config")
    tok = uuid.uuid4().hex[:8]
    b = uuid.uuid4().hex; parts = []
    for p in paths:
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"files\"; filename=\"%s\"\r\nContent-Type: image/jpeg\r\n\r\n" % (b, os.path.basename(p))).encode())
        parts.append(open(p, "rb").read()); parts.append(b"\r\n")
    parts.append(("--%s--\r\n" % b).encode())
    url = "/api/v1/users/%s/upload/%s" % (_sess["uid"], tok)
    s1, r1 = call("POST", url, raw=b"".join(parts), headers={"Content-Type": "multipart/form-data; boundary=" + b})
    s2, r2 = call("PUT", url, dict(albums=[]))
    return (s1, r1), (s2, r2)


def state(names):
    s, cnt = call("GET", "/api/v1/config"); c = cnt.get("count", {})
    print("counts photos=%s videos=%s archived=%s favorites=%s albums=%s people=%s" % (c.get("photos"), c.get("videos"), c.get("archived"), c.get("favorites"), c.get("albums"), c.get("people")))
    s, albums = call("GET", "/api/v1/albums?count=100&type=album")
    for al in albums:
        ph = photos("", extra="&s=" + al["UID"])
        print("album %r uid=%s photos=%s" % (al["Title"], al["UID"], sorted(os.path.basename(p["FileName"]) for p in ph)))
    s, subj = call("GET", "/api/v1/subjects?count=100&type=person")
    for x in sorted(subj if isinstance(subj, list) else [], key=lambda x: x["UID"]):
        print("person %r uid=%s files=%s" % (x.get("Name"), x["UID"], x.get("FileCount")))
    s, faces = call("GET", "/api/v1/faces?count=100&markers=true&unknown=true")
    print("unnamed face clusters=%s" % (len(faces) if isinstance(faces, list) else faces))
    for n in names:
        p = by_name(n) or by_name(n, "&archived=true")
        if not p:
            print("photo %s: NOT FOUND" % n); continue
        s, d = call("GET", "/api/v1/photos/" + p["UID"])
        print("photo %s uid=%s file=%s title=%r caption=%r fav=%s archived=%s taken=%s labels=%s files=%d" % (
            n, d["UID"], d["Files"][0]["Name"] if d.get("Files") else "-", d.get("Title"), d.get("Caption") or d.get("Description"), d.get("Favorite"),
            bool(d.get("DeletedAt")), (d.get("TakenAt") or "")[:10], sorted(l["Label"]["Name"] for l in d.get("Labels") or [] if l.get("Uncertainty", 0) == 0), len(d.get("Files") or [])))


def main():
    a = sys.argv[1:]
    if a[0] == "call":
        s, r = call(a[1], a[2], json.loads(a[3]) if len(a) > 3 else None)
        t = json.dumps(r) if not isinstance(r, str) else r
        print("HTTP %d %s" % (s, t if len(t) < 400 else t[:400] + " ..."))
    elif a[0] == "uid":
        p = by_name(a[1]) or by_name(a[1], "&archived=true"); print(p["UID"] if p else "")
    elif a[0] == "state":
        state(a[1:])
    elif a[0] == "upload":
        (s1, r1), (s2, r2) = upload(a[1:]); print("upload: HTTP %d %s | process: HTTP %d %s" % (s1, json.dumps(r1)[:120], s2, json.dumps(r2)[:160]))


if __name__ == "__main__":
    main()
