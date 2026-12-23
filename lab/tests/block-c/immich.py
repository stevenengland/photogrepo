#!/usr/bin/env python3
"""Small Immich API client for the lab (stdlib only). The web UI talks to the same REST API;
the tests use it to trigger the actions a user would click.

    immich.py init                      create the admin user and an API key (stored outside the repo)
    immich.py call METHOD PATH [JSON]   raw call, prints the JSON response
    immich.py wait [timeout]            wait until all job queues are idle
    immich.py find NAME                 assets whose originalFileName contains NAME (incl. trashed/offline)
    immich.py upload FILE [KEY]         upload a file (optionally through a shared-link key)
"""
import json, mimetypes, os, secrets, sys, time, urllib.error, urllib.request, uuid

BASE = os.environ.get("IMMICH_URL", "http://127.0.0.1:2283/api")
CRED = os.environ.get("IMMICH_CRED", "/srv/pglab/apps/immich/lab-admin.json")


def cred():
    return json.load(open(CRED)) if os.path.exists(CRED) else {}


def call(method, path, body=None, headers=None, raw=None, auth=True):
    h = {"Accept": "application/json"}
    if auth and cred().get("apiKey"):
        h["x-api-key"] = cred()["apiKey"]
    data = raw
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            t = r.read()
            return r.status, (json.loads(t) if t and "json" in r.headers.get("Content-Type", "") else t.decode("utf-8", "replace"))
    except urllib.error.URLError as e:
        if not isinstance(e, urllib.error.HTTPError):
            sys.exit("immich not reachable at %s: %s" % (BASE, e.reason))
        t = e.read().decode("utf-8", "replace")
        try: t = json.loads(t)
        except ValueError: pass
        return e.code, t


def init():
    c = cred()
    if c.get("apiKey"):
        return c
    c = {"email": "admin@lab.invalid", "password": secrets.token_urlsafe(16)}
    s, r = call("POST", "/auth/admin-sign-up", dict(email=c["email"], password=c["password"], name="Lab Admin"), auth=False)
    assert s in (200, 201), (s, r)
    c["userId"] = r["id"]
    s, r = call("POST", "/auth/login", dict(email=c["email"], password=c["password"]), auth=False)
    assert s in (200, 201), (s, r)
    tok = r["accessToken"]
    s, r = call("POST", "/api-keys", dict(name="lab", permissions=["all"]), headers={"Authorization": "Bearer " + tok}, auth=False)
    assert s in (200, 201), (s, r)
    c["apiKey"] = r["secret"]
    fd = os.open(CRED, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    return c


def queues():
    s, r = call("GET", "/queues")
    assert s == 200, (s, r)
    return r


def wait(timeout=900, quiet=False):
    t0 = time.time(); idle = 0
    while time.time() - t0 < timeout:
        busy = {q["name"]: q["statistics"]["active"] + q["statistics"]["waiting"] + q["statistics"]["delayed"] for q in queues()}
        busy = {k: v for k, v in busy.items() if v}
        idle = idle + 1 if not busy else 0
        if idle >= 3:
            if not quiet: print("queues idle after %.0f s" % (time.time() - t0))
            return True
        time.sleep(2)
    print("TIMEOUT waiting for queues: %s" % busy)
    return False


def find(name, **kw):
    items, page = [], 1
    while page:
        body = dict(originalFileName=name, withDeleted=True, withExif=True, size=250, page=page); body.update(kw)
        s, r = call("POST", "/search/metadata", body)
        assert s == 200, (s, r)
        items += r["assets"]["items"]; page = r["assets"].get("nextPage")
        page = int(page) if page else None
    return items


def upload(path, key=None):
    b = uuid.uuid4().hex
    st = os.stat(path); ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(st.st_mtime))
    parts = []
    for k, v in (("fileCreatedAt", ts), ("fileModifiedAt", ts), ("filename", os.path.basename(path))):
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode())
    ct = mimetypes.guess_type(path)[0] or "application/octet-stream"
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"assetData\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (b, os.path.basename(path), ct)).encode())
    parts.append(open(path, "rb").read()); parts.append(("\r\n--%s--\r\n" % b).encode())
    q = "?key=" + key if key else ""
    return call("POST", "/assets" + q, raw=b"".join(parts), headers={"Content-Type": "multipart/form-data; boundary=" + b}, auth=not key)


def main():
    a = sys.argv[1:]
    if a[0] == "init":
        c = init(); print("admin user %s, api key stored in %s" % (c["userId"], CRED))
    elif a[0] == "call":
        s, r = call(a[1], a[2], json.loads(a[3]) if len(a) > 3 else None)
        print("HTTP %d" % s); print(json.dumps(r, indent=1) if not isinstance(r, str) else r)
    elif a[0] == "wait":
        sys.exit(0 if wait(int(a[1]) if len(a) > 1 else 900) else 1)
    elif a[0] == "find":
        for x in find(a[1]):
            print(x["id"], x["originalPath"], "trashed" if x.get("isTrashed") else "", "offline" if x.get("isOffline") else "")
    elif a[0] == "upload":
        s, r = upload(a[1], a[2] if len(a) > 2 else None); print("HTTP %d %s" % (s, json.dumps(r)))


if __name__ == "__main__":
    main()
