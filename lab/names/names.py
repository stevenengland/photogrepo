#!/usr/bin/env python3
"""names.py - lab prototype: every app has its own names for the photos, the master keeps its own (stdlib only, root).

A view is an overlay of three parts:   write layer of the app  /  names layer  ::  master (data-only layer)
The names layer holds one entry per photo: name, size, time, owner, and a pointer to the file in the master, but no data.
The app sees only what the names layer lists. So
    an app renames a photo         -> only its own name table changes, the master and the other apps do not
    somebody renames in the master -> only the pointer changes, apps with policy "stable" see nothing at all
Every photo has an id that survives renames and new versions. State: one JSON file. The names layer itself holds the same
table (pointer and id in xattrs), so it can be read back if the state file is lost.

Everything happens in `cycle()`, called while the apps are frozen or stopped: read the master, read the write layers,
change the master (trash, ingest), then build a new names layer and a new, clean write layer for every app.
Not in here: locking, freezing, mounting, the decision commands for conflicts, Immich's own upload folder.
"""
import hashlib, json, os, shutil, stat, sys, time
SIDE = {".xmp", ".yml", ".yaml", ".json"}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def is_side(p): return os.path.splitext(p)[1].lower() in SIDE
def under(p, d): return p.startswith(d + "/")
def attrs(s, d): os.chown(d, s.st_uid, s.st_gid); os.chmod(d, stat.S_IMODE(s.st_mode)); os.utime(d, ns=(s.st_atime_ns, s.st_mtime_ns))


class Names:
    """apps: {app: {"policy": "stable"|"follow", "owner": (uid, gid) or None = as in the master}}"""
    def __init__(self, repo, state, apps, ns="trusted"):
        self.repo, self.orig, self.sf, self.apps, self.ns = repo, repo + "/originals", state, apps, ns
        for d in ("originals", "trash", "derived", "meta"): os.makedirs("%s/%s" % (repo, d), exist_ok=True)
        self.st = json.load(open(state)) if os.path.exists(state) else {"next": 1, "cycle": 0, "photos": {}, "apps": {}}
        for a in apps: self.st["apps"].setdefault(a, {"names": {}, "own": [], "gone": {}, "shown": {}, "versions": {}, "held": {}})

    def save(self):
        with open(self.sf + ".tmp", "w") as f: json.dump(self.st, f); f.flush(); os.fsync(f.fileno())
        os.replace(self.sf + ".tmp", self.sf)

    def log(self, **kw):
        with open(os.path.dirname(self.sf) + "/names-journal.jsonl", "a") as f: f.write(json.dumps(dict(cycle=self.st["cycle"], t=round(time.time(), 3), **kw)) + "\n")

    # ---- the master: which photo is where
    def read_master(self):
        P = self.st["photos"]; at = {x["m"]: i for i, x in P.items() if x["m"]}; seen = {}
        def err(e): raise e                              # an unreadable master is never an empty master
        for d, _, fs in os.walk(self.orig, onerror=err):
            for n in fs:
                if not n.endswith(".pg-tmp"): p = os.path.join(d, n); s = os.stat(p); seen[os.path.relpath(p, self.orig)] = s
        if at and not seen: raise IOError("master is empty, refusing to go on")
        new, missing = [], [i for p, i in at.items() if p not in seen]
        for p, s in seen.items():
            i = at.get(p)
            if not i: new.append(p); continue
            x = P[i]
            if x["size"] == s.st_size and x["mtime"] // 10**9 == s.st_mtime_ns // 10**9: continue       # SFTP and SMB cut fractions of a second
            h = sha(os.path.join(self.orig, p))
            if h != x["sha"]: self.log(a="new-content", id=i, p=p, sha=h, was=x["sha"])
            x.update(size=s.st_size, mtime=s.st_mtime_ns, sha=h, uid=s.st_uid, gid=s.st_gid)
        dead = {}
        for i in sorted((i for i, x in P.items() if not x["m"]), key=int): dead.setdefault(P[i]["sha"], []).append(i)
        miss = {}
        for i in missing: miss.setdefault(P[i]["sha"], []).append(i)
        for p in sorted(new):
            s = seen[p]; h = sha(os.path.join(self.orig, p)); c = miss.get(h) or dead.get(h)
            if c:                                        # same content: the photo was renamed, or it is back
                i = min(c, key=lambda i: (os.path.basename(P[i]["last"]) != os.path.basename(p), os.path.dirname(P[i]["last"]) != os.path.dirname(p), -int(i))); c.remove(i)
                self.log(a="master-rename" if i in missing else "back", id=i, frm=P[i]["last"], p=p); P[i].update(m=p, last=p, size=s.st_size)
                if i in missing: missing.remove(i)
            else: self.add(p, h, s)
        for i in missing: self.log(a="gone-from-master", id=i, p=P[i]["m"]); P[i]["m"] = None

    def add(self, p, h, s):
        i = str(self.st["next"]); self.st["next"] += 1
        self.st["photos"][i] = {"m": p, "last": p, "sha": h, "size": s.st_size, "mtime": s.st_mtime_ns, "uid": s.st_uid, "gid": s.st_gid}; self.log(a="new", id=i, p=p, sha=h); return i

    def copy_in(self, src, rel, h, root=None):
        dst = os.path.join(root or self.orig, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.lexists(dst): raise FileExistsError(dst)
        with open(src, "rb") as i, open(dst + ".pg-tmp", "wb") as f: shutil.copyfileobj(i, f, 1 << 20); f.flush(); os.fsync(f.fileno())
        s = os.stat(src); os.utime(dst + ".pg-tmp", ns=(s.st_atime_ns, s.st_mtime_ns)); os.chmod(dst + ".pg-tmp", 0o644)
        if sha(dst + ".pg-tmp") != h: raise IOError("copy differs: " + src)
        os.rename(dst + ".pg-tmp", dst); return os.stat(dst)

    # ---- a write layer: what did the app do
    def scan(self, up):
        files, wh, opq, dirs = {}, [], [], {}
        for d, ds, fs in os.walk(up):
            r = os.path.relpath(d, up); r = "" if r == "." else r + "/"
            for n in ds:
                q = os.path.join(d, n); dirs[r + n] = os.stat(q)
                try: os.getxattr(q, self.ns + ".overlay.opaque") == b"y" and opq.append(r + n)
                except OSError: pass
            for n in fs:
                s = os.lstat(os.path.join(d, n))
                if stat.S_ISCHR(s.st_mode) and s.st_rdev == 0: wh.append(r + n)
                elif stat.S_ISREG(s.st_mode): files[r + n] = s
        return files, wh, opq, dirs

    def tag(self, p):
        try: return os.getxattr(p, self.ns + ".photogrepo.id").decode()
        except OSError: return None

    def read_app(self, app, up):
        """-> what to do; changes only this app's name table"""
        A = self.st["apps"][app]; P = self.st["photos"]; files, wh, opq, dirs = self.scan(up); W = set(wh); shown = A["shown"]
        def hidden(p): return p not in files and (p in W or any(under(p, d) for d in W) or any(under(p, d) for d in opq))
        gone = {p: i for p, (i, h) in shown.items() if i not in A["held"] and hidden(p)}; todo = {"new": [], "version": {}, "side": {}, "delete": []}; back = {}
        for p, i in gone.items(): back.setdefault(shown[p][1], []).append(p)
        for p in sorted(files):
            src = os.path.join(up, p)
            if is_side(p) and p not in gone: todo["side"][p] = src; continue
            h = sha(src)
            if p in shown:
                if h != P[shown[p][0]]["sha"] and h != shown[p][1] or A["versions"].get(shown[p][0]) == h: todo["version"][shown[p][0]] = (src, h)
                elif h == P[shown[p][0]]["sha"]: A["versions"].pop(shown[p][0], None)                    # the app put the original back
                continue
            t = self.tag(src); q = next((q for q in gone if gone[q] == t), None) if t else None      # the id travels with the file, even if it was edited too
            q = q or min(back.get(h, []), key=lambda q: (os.path.basename(q) != os.path.basename(p), os.path.dirname(q) != os.path.dirname(p), q), default=None)
            if q is None: todo["new"].append((p, src, h)); continue
            i = gone.pop(q); back[shown[q][1]].remove(q)
            A["names"][i] = p; i in A["own"] or A["own"].append(i); A["gone"][q] = i; self.log(a="app-rename", app=app, id=i, frm=q, p=p, master=P[i]["m"])
            if h != P[i]["sha"]: todo["version"][i] = (src, h)
        todo["delete"] = [(i, shown[p][1]) for p, i in gone.items()]; todo["dirs"] = dirs
        return todo

    # ---- names
    def free(self, app, want, i, used, dirs):
        """The wanted name, or a numbered one if another photo has it, or had it: apps mix up photos that share a name over time."""
        gone = self.st["apps"][app]["gone"]; r, e = os.path.splitext(want); n = 1; p = want
        while p in used or p in dirs or gone.get(p, i) != i: n += 1; p = "%s (%d)%s" % (r, n, e)
        return p

    def assign(self, app):
        """Give every photo in the master a name in this app. -> {path: id}"""
        A, P = self.st["apps"][app], self.st["photos"]; N = A["names"]; follow = self.apps[app]["policy"] == "follow"; own = set(A["own"])
        live = {i for i, x in P.items() if x["m"]}; photo_at = {P[i]["m"]: i for i in live}
        for i in [i for i in N if i not in live]: A["gone"][N.pop(i)] = i; A["versions"].pop(i, None); A["held"].pop(i, None)
        if follow:
            for i in [i for i in N if i not in own and N[i] != P[i]["m"] and not (N[i].startswith(os.path.splitext(P[i]["m"])[0] + " ("))]: A["gone"][N.pop(i)] = i
        used = {N[i]: i for i in N}; dirs = set()
        for p in used:
            while "/" in p: p = p.rsplit("/", 1)[0]; dirs.add(p)
        pend = sorted((i for i in live if i not in N), key=int); sides = []
        for i in pend:
            m = P[i]["m"]
            if is_side(m) and os.path.splitext(m)[0] in photo_at: sides.append(i); continue
            last = next((q for q, j in reversed(list(A["gone"].items())) if j == i), None) if not follow else None       # a photo that is back gets its old name back
            p = N[i] = self.free(app, last or m, i, used, dirs); used[p] = i; A["gone"].pop(p, None)
        for i in list(N) + sides:                        # a sidecar in the master is always named after its photo
            m = P[i]["m"]; b = photo_at.get(os.path.splitext(m)[0]) if is_side(m) else None
            if b and N.get(i) != N[b] + os.path.splitext(m)[1]: used.pop(N.get(i), None); N[i] = N[b] + os.path.splitext(m)[1]; used[N[i]] = i
        A["own"] = [i for i in A["own"] if i in N]; return {p: i for i, p in N.items()}

    def build(self, app, layer):
        """The names layer: directories and data-less entries that point into the master."""
        P = self.st["photos"]; owner = self.apps[app].get("owner"); made = {""}; os.makedirs(layer); table = self.assign(app)
        for p, i in table.items():
            d = os.path.dirname(p); x = P[i]; u, g = owner or (x["uid"], x["gid"])
            if d not in made:
                q = ""
                for c in d.split("/"):
                    q = q + "/" + c if q else c
                    if q not in made: os.mkdir("%s/%s" % (layer, q)); os.chown("%s/%s" % (layer, q), u, g); made.add(q)
            f = "%s/%s" % (layer, p); fd = os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644); os.ftruncate(fd, x["size"]); os.fchown(fd, u, g)
            for k, v in (("overlay.metacopy", b""), ("overlay.redirect", b"/" + os.fsencode(x["m"])), ("photogrepo.id", i.encode())): os.setxattr(fd, "%s.%s" % (self.ns, k), v)
            os.close(fd); os.utime(f, ns=(x["mtime"], x["mtime"]))
        if owner: os.chown(layer, *owner)
        return table

    # ---- one pass
    def cycle(self, uppers, new):
        """uppers: {app: write layer or None}; new: {app: (names layer to build, write layer to build)}. -> summary"""
        S = self.st; P = S["photos"]; S["cycle"] += 1; out = {k: [] for k in ("trash", "ingest", "version", "held", "side")}; first = not P
        self.read_master()
        if first:
            for a in self.apps: S["apps"][a]["shown"] = {x["m"]: [i, x["sha"]] for i, x in P.items()}; S["apps"][a]["names"] = {i: x["m"] for i, x in P.items()}
        T = {a: self.read_app(a, u) for a, u in uppers.items() if u}
        for a, t in T.items():
            V = S["apps"][a]["versions"]
            for i, (src, h) in t["version"].items():
                if not os.path.exists("%s/derived/%s" % (self.repo, h)): self.copy_in(src, "%s/%s" % (h, os.path.basename(S["apps"][a]["names"][i])), h, self.repo + "/derived")
                V[i] = h; out["version"].append((a, S["apps"][a]["names"][i])); self.log(a="version", app=a, id=i, sha=h, of=P[i]["sha"])
        for a, t in T.items():
            A = S["apps"][a]
            for i, h in t["delete"]:
                x = P[i]
                if not x["m"]: continue
                if h not in (x["sha"], A["versions"].get(i)) or any(i in S["apps"][b]["versions"] for b in S["apps"] if b != a):
                    A["held"][i] = h; out["held"].append((a, x["m"])); self.log(a="conflict", app=a, id=i, p=x["m"]); continue
                dst = "%s/trash/%06d/%s" % (self.repo, S["cycle"], x["m"]); os.makedirs(os.path.dirname(dst), exist_ok=True)
                self.log(a="trash", app=a, id=i, p=x["m"], name=A["names"].get(i)); os.rename("%s/%s" % (self.orig, x["m"]), dst); out["trash"].append((a, x["m"])); x["m"] = None
        for a, t in T.items():
            A = S["apps"][a]
            for p, src, h in t["new"]:
                r, e = os.path.splitext(p); q = p; n = 1
                while os.path.lexists("%s/%s" % (self.orig, q)): n += 1; q = "%s (%d)%s" % (r, n, e)
                i = self.add(q, h, self.copy_in(src, q, h)); A["names"][i] = p; A["gone"].pop(p, None); out["ingest"].append((a, p)); self.log(a="ingest", app=a, id=i, p=q)
                q != p and A["own"].append(i)
        for a in self.apps:
            A = S["apps"][a]; lay, up = new[a]; old = dict(A["shown"]); table = self.build(a, lay); os.makedirs(up); A["shown"] = {p: [i, A["versions"].get(i) or P[i]["sha"]] for p, i in table.items()}
            if not uppers.get(a): continue
            t = T[a]; dirs = t["dirs"]; attrs(os.stat(uppers[a]), up)
            def keep(src, p, i=None):                            # an entry that stays in the write layer; directories look as the app left them
                q = ""
                for c in p.split("/")[:-1]:
                    q = q + "/" + c if q else c
                    if not os.path.isdir("%s/%s" % (up, q)):
                        os.mkdir("%s/%s" % (up, q)); z = dirs.get(q) or (os.stat("%s/%s" % (lay, q)) if os.path.isdir("%s/%s" % (lay, q)) else None); z and attrs(z, "%s/%s" % (up, q))
                if src: shutil.copyfile(src, "%s/%s" % (up, p)); i and os.setxattr("%s/%s" % (up, p), self.ns + ".photogrepo.id", i.encode()); attrs(os.stat(src), "%s/%s" % (up, p))
                else: os.mknod("%s/%s" % (up, p), stat.S_IFCHR, 0)
            for i, h in A["versions"].items():
                src = t["version"][i][0] if i in t["version"] else None
                if src: keep(src, A["names"][i], i)
            for i in A["held"]: keep(None, A["names"][i])
            for p, src in t["side"].items():
                b, e = os.path.splitext(p); i = (old.get(b) or [None])[0] or next((j for j, q in A["names"].items() if q == b), None)
                if i and i not in A["names"]: self.log(a="sidecar-leaves", app=a, p=p); continue          # its photo is gone; the copy in meta/ stays
                q = A["names"][i] + e if i else p; d = "%s/meta/%s/%s" % (self.repo, a, (i + e) if i else "path/" + p); os.makedirs(os.path.dirname(d), exist_ok=True)
                if not os.path.exists(d) or sha(d) != sha(src): shutil.copy2(src, d + ".pg-tmp"); os.replace(d + ".pg-tmp", d); out["side"].append((a, q))
                keep(src, q)
            for q in dirs:                               # empty directories the app made
                if not any(os.path.isdir("%s/%s" % (r, q)) for r in (lay, up)) and not any(under(p, q) for p in old): keep(None, q + "/x"); os.unlink("%s/%s/x" % (up, q))
        self.save(); return out

    # ---- on request
    def adopt(self, app, path):
        """Take over one app's name into the master, on purpose. Apps with "stable" names do not notice."""
        A = self.st["apps"][app]; i = next(i for i, p in A["names"].items() if p == path); x = self.st["photos"][i]; dst = "%s/%s" % (self.orig, path)
        if os.path.lexists(dst): raise FileExistsError(dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True); self.log(a="adopt", app=app, id=i, frm=x["m"], p=path); os.rename("%s/%s" % (self.orig, x["m"]), dst); x["m"] = x["last"] = path; self.save()

    def align(self, app):
        """Give up this app's own names; it gets the master's again."""
        A = self.st["apps"][app]; A["names"], A["own"], A["gone"] = {}, [], {}; self.save()

    def differences(self, app):
        P = self.st["photos"]; return sorted((p, P[i]["m"]) for i, p in self.st["apps"][app]["names"].items() if P[i]["m"] and p != P[i]["m"])


def read_layer(layer, ns="trusted"):
    """{app path: (master path, id)} straight from a names layer: the way back if the state file is lost"""
    out = {}
    for d, _, fs in os.walk(layer):
        for n in fs: p = os.path.join(d, n); out[os.path.relpath(p, layer)] = (os.fsdecode(os.getxattr(p, ns + ".overlay.redirect"))[1:], os.getxattr(p, ns + ".photogrepo.id").decode())
    return out
