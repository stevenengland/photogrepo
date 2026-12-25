#!/usr/bin/env python3
"""svc.py - lab test: the whole service path (freeze, pass, refresh master, swap, unfreeze) from INSIDE a container.
    svc.py renew        settings by environment:
REPO  repository, writable          DATA  originals for the views: a read-only path, or nfs4:<server>:<path> = fresh mount per renewal
WORK  local disk for layers+state   VIEWS shared directory, one <app>/view per app    APPS app=container,...
NS    trusted|user                  OWNER uid:gid shown to the apps      RC  rclone rc socket (optional)     FREEZE=0 without docker.sock"""
import http.client, json, os, socket, subprocess, sys, time, urllib.parse
sys.dont_write_bytecode = True
import names, swapview
E = os.environ; W = E["WORK"]; V = E["VIEWS"]; NS = E.get("NS", "trusted"); APPS = dict(x.split("=") for x in E["APPS"].split(","))
OWN = tuple(map(int, E["OWNER"].split(":"))) if E.get("OWNER") else None
# not redirect_dir=nofollow: kernels with commit cbf4ccabcbfd (Nov 2026, marked for stable) refuse it together with a data-only layer
OPTS = {"trusted": "xino=off,index=off,metacopy=off,redirect_dir=off", "user": "xino=off,index=off,metacopy=off,userxattr"}
class U(http.client.HTTPConnection):
    def __init__(s, p): super().__init__("localhost"); s.p = p
    def connect(s): s.sock = socket.socket(socket.AF_UNIX); s.sock.connect(s.p)
def post(sock, path, body=None):
    c = U(sock); c.request("POST", path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"}); r = c.getresponse(); d = r.read()
    if r.status >= 300: raise SystemExit("%s: %d %s" % (path, r.status, d.decode()[:200]))
    return d
def freeze(on):
    if E.get("FREEZE") != "0":
        for c in APPS.values(): post("/var/run/docker.sock", "/containers/%s/%s" % (c, "pause" if on else "unpause"))
def renew():
    g = W + "/gen"; old = int(open(g).read()) if os.path.exists(g) else 0; n = old + 1; t = time.time(); old and freeze(True)
    try:
        N = names.Names(E["REPO"], W + "/names.json", {a: {"policy": "stable" if a == "a" else "follow", "owner": OWN} for a in APPS}, NS)
        p = lambda a, k, i: "%s/%s/%s%d" % (W, a, k, i)
        for a in APPS: os.makedirs("%s/%s" % (W, a), exist_ok=True); os.makedirs("%s/%s/view" % (V, a), exist_ok=True)
        r = N.cycle({a: p(a, "u", old) if old else None for a in APPS}, {a: (p(a, "n", n), p(a, "u", n)) for a in APPS}); d = E["DATA"]
        if OWN and not old:
            for a in APPS: os.chown(p(a, "u", n), *OWN)
        if d.startswith("nfs4:"):
            _, srv, path = d.split(":"); d = "/run/master-%d" % n; os.makedirs(d); subprocess.run(["mount", "-t", "nfs4", "-o", "ro,vers=4.2,addr=" + srv, srv + ":" + path, d], check=True); d += "/originals"
        if E.get("RC"): post(E["RC"], "/vfs/refresh", {"recursive": "true"})
        for a in APPS:
            os.makedirs(p(a, "w", n)); how = swapview.swap("%s/%s/view" % (V, a), p(a, "n", n) + "::" + d, p(a, "u", n), p(a, "w", n), OPTS[NS])
        open(g, "w").write(str(n))
    finally: old and freeze(False)
    print("generation %d, views %s, %.2f s: %s" % (n, how, time.time() - t, {k: v for k, v in r.items() if v} or "nothing from the apps"))
if __name__ == "__main__": renew()
