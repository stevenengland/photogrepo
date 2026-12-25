#!/usr/bin/env python3
"""live.py - throwaway test code: carry the changes of the apps into the master WHILE the views stay mounted.

A pass only READS the write layers and only changes the master. What it has dealt with is remembered in a
ledger, because the entry stays in the write layer and would otherwise be taken for a new action later.
A generation change ("cut") builds a new, clean write layer next to the old one and swaps the view to it.

Rules: an app's delete or change only counts against the version that app's view showed (its "base", recorded
when the view was mounted). Anything else is a conflict: nothing is touched, it is reported.
    new file -> originals/   delete -> trash/<pass>/   rename (same content) -> rename   changed media -> derived/<sha>/
    an app changing its own upload before the next cut -> the newer content replaces it, the older goes to trash/
    sidecar -> meta/<app>/, stays in the write layer
"""
import errno, fcntl, hashlib, json, os, shutil, stat, sys, time
SIDE = {".xmp", ".yml", ".yaml", ".json"}


class Changing(IOError): pass
def writer_open(p):
    """True while any process has the file open for writing (also through an overlay on top of it)."""
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK); fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK); return False
    except OSError as e:
        if e.errno in (errno.EAGAIN, errno.EACCES): return True
        raise
    finally: os.close(fd)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def is_wh(st): return stat.S_ISCHR(st.st_mode) and st.st_rdev == 0
def is_side(p): return os.path.splitext(p)[1].lower() in SIDE
def under(p, d): return p.startswith(d + "/")


class Live:
    def __init__(self, repo, uppers, quiet=0.0, statefile=None, follow_sidecars=False):
        self.follow = follow_sidecars
        self.repo, self.uppers, self.quiet = repo, dict(uppers), quiet
        self.orig = repo + "/originals"; self.sf = statefile or repo + "/state/live.json"
        for d in ("originals", "trash", "derived", "meta", "state"): os.makedirs("%s/%s" % (repo, d), exist_ok=True)
        self.st = json.load(open(self.sf)) if os.path.exists(self.sf) else {"n": 0, "ledger": {}, "base": {}, "held": {}}
        # hashes of master files, kept between passes. On a FUSE mount (rclone) inode numbers change and times have whole seconds: there the
        # key is path, size and time, and a file changed in the last 3 s is hashed again every time
        self.fuse = any(l.split()[1] != "/" and os.path.realpath(self.orig).startswith(l.split()[1] + "/") and l.split()[2].startswith("fuse") for l in open("/proc/mounts"))
        self.cf = self.sf + ".hashes"; self.cache = {}
        if self.fuse and os.path.exists(self.cf): self.cache = {tuple(k): h for k, h in json.load(open(self.cf))}
        for a in uppers: self.st["ledger"].setdefault(a, {}); self.st["base"].setdefault(a, {}); self.st.setdefault("held", {}).setdefault(a, {})

    def save(self):
        t = self.sf + ".tmp"
        with open(t, "w") as f: json.dump(self.st, f); f.flush(); os.fsync(f.fileno())
        os.replace(t, self.sf)
        if self.fuse:
            with open(self.cf + ".tmp", "w") as f: json.dump([[k, h] for k, h in self.cache.items() if k[0].startswith(self.orig)], f)
            os.replace(self.cf + ".tmp", self.cf)

    def journal(self, **kw):
        with open(self.repo + "/state/live-journal.jsonl", "a") as f: f.write(json.dumps(dict(n=self.st["n"], t=round(time.time(), 3), **kw)) + "\n")

    def hsh(self, p):
        s = os.stat(p); k = (p, 0 if self.fuse else s.st_ino, s.st_size, s.st_mtime_ns)
        if self.fuse and abs(time.time() - s.st_mtime) < 3: return sha(p)
        if k not in self.cache: self.cache[k] = sha(p)
        return self.cache[k]

    def listing(self):
        out = {}
        def err(e): raise e
        for d, _, fs in os.walk(self.orig, onerror=err):
            for n in fs:
                if not n.endswith(".pg-tmp"): p = os.path.join(d, n); x = os.stat(p); out[os.path.relpath(p, self.orig)] = (x.st_size, x.st_mtime_ns)
        return out

    def master(self):
        """{path: sha256} of one moment: other clients may rename or replace files while this runs, then it starts again"""
        for i in range(40):
            try:
                a = self.listing(); out = {p: self.hsh("%s/%s" % (self.orig, p)) for p in a}
                if self.listing() == a: return out
            except OSError as e:
                if e.errno not in (errno.ENOENT, errno.ESTALE, errno.ENOTDIR): raise
            time.sleep(.05 * (i + 1))
        raise Changing("the master does not come to rest")

    def scan(self, up):
        """-> files {path: stat}, whiteouts [path], opaque dirs [path], dirs [path]"""
        files, wh, opq, dirs = {}, [], [], []
        for d, ds, fs in os.walk(up):
            r = os.path.relpath(d, up); r = "" if r == "." else r + "/"
            for n in ds:
                dirs.append(r + n)
                for ns in ("trusted", "user"):
                    try:
                        if os.getxattr(os.path.join(d, n), ns + ".overlay.opaque") == b"y": opq.append(r + n)
                    except OSError: pass
            for n in fs:
                s = os.lstat(os.path.join(d, n))
                if is_wh(s): wh.append(r + n)
                elif stat.S_ISREG(s.st_mode): files[r + n] = s
        return files, wh, opq, dirs

    # ---- master changes
    def copy_in(self, src, dst, h, first=None):
        """first: done once the copy is complete and checked, just before it gets its name (moves an older version away)"""
        if not first and os.path.lexists(dst): raise FileExistsError(dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True); t = dst + ".pg-tmp"
        with open(src, "rb") as i, open(t, "wb") as f: shutil.copyfileobj(i, f, 1 << 20); f.flush(); os.fsync(f.fileno())
        s = os.stat(src); os.utime(t, ns=(s.st_atime_ns, s.st_mtime_ns)); os.chmod(t, 0o644)
        if sha(t) != h: os.unlink(t); raise Changing(src)
        if first: first()
        os.rename(t, dst)

    def trash(self, app, p, h):
        dst = "%s/trash/%06d/%s/%s" % (self.repo, self.st["n"], app, p); os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename("%s/%s" % (self.orig, p), dst); self.journal(app=app, a="trash", p=p, sha=h)

    # ---- the live pass
    def run(self, apps=None):
        """-> dict of what was done; 'pending': files still being written, 'conflict', 'masked': ledger entries that hide something newer"""
        self.st["n"] += 1; done = {k: [] for k in ("ingest", "trash", "rename", "derived", "meta", "pending", "conflict", "masked")}
        M = self.master()
        for app in (apps or self.uppers):
            up, L, B = self.uppers[app], self.st["ledger"][app], self.st["base"][app]
            files, wh, opq, _ = self.scan(up); now = time.time()
            H = self.st["held"][app]; gone = {}
            # an upload that was already ingested and is no longer in the write layer: the app deleted or renamed its own file
            # (no whiteout appears, because the overlay never saw it in the master)
            for p, e in L.items():
                if e["k"] == "file" and e.get("own") and p not in files and p not in wh and not any(under(p, w) for w in wh): gone[p] = p
            for p in [p for p, e in L.items() if (e["k"] == "wh" and p not in wh) or (e["k"] == "file" and p not in files) or (e["k"] == "opq" and p not in opq)]: del L[p]
            # deletes: what this view hides and its base had
            for p in wh:
                if L.get(p, {}).get("k") == "wh":
                    if p in M or any(under(q, p) for q in M): done["masked"].append((app, p))
                    continue
                for q in [q for q in B if q == p or under(q, p)]: gone[q] = p
            for p in opq:
                seen = L.get(p, {}).get("gone", [])
                for q in [q for q in B if under(q, p) and q not in files and q not in seen]: gone[q] = p
                if any(under(q, p) and q not in files and q not in gone for q in M): done["masked"].append((app, p))
            dele = {}
            for q, via in gone.items():
                if q not in M: continue
                if q in H: continue
                if M[q] != B[q]: H[q] = M[q]; done["conflict"].append((app, "delete", q)); continue
                dele[q] = B[q]
            # files
            for p, s in sorted(files.items()):
                fp = [s.st_size, s.st_mtime_ns, s.st_ino]; e = L.get(p)
                if e and e["k"] == "file" and e["fp"] == fp:
                    if not e.get("keep") and M.get(p) != e["sha"]: done["masked"].append((app, p))
                    continue
                src = "%s/%s" % (up, p)
                if now - s.st_mtime < self.quiet and now >= s.st_mtime or writer_open(src): done["pending"].append((app, p)); continue
                h = self.hsh(src); s2 = os.stat(src)
                if [s2.st_size, s2.st_mtime_ns, s2.st_ino] != fp: done["pending"].append((app, p)); continue
                dst = "%s/%s" % (self.orig, p); keep = own = False; H.pop(p, None)
                if is_side(p):
                    if not (p in B and h == B[p]):
                        d = "%s/meta/%s/%s" % (self.repo, app, p); os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copy2(src, d); done["meta"].append((app, p)); keep = True
                elif M.get(p) == h: own = bool(e and e.get("own"))
                elif e and e.get("own") and M.get(p) == e["sha"]:         # the app went on writing its own upload: replace what was ingested
                    try: self.copy_in(src, dst, h, lambda: self.trash(app, p, e["sha"]))
                    except Changing: done["pending"].append((app, p)); continue
                    M[p] = B[p] = h; own = True; done["ingest"].append((app, p)); self.journal(app=app, a="ingest-newer", p=p, sha=h)
                elif p in M or p in B or e and e.get("keep"):                                   # the app changed a file it saw, or the name is taken
                    if h != B.get(p):
                        d = "%s/derived/%s/%s" % (self.repo, h, os.path.basename(p))
                        if not os.path.exists(d):
                            try: self.copy_in(src, d, h)
                            except Changing: done["pending"].append((app, p)); continue
                        keep = True; done["derived"].append((app, p)); self.journal(app=app, a="derived", p=p, sha=h, of=B.get(p))
                        if p not in B: done["conflict"].append((app, "name taken", p))
                        elif p not in M: done["conflict"].append((app, "changed here, gone from the master", p))
                else:
                    src_m = next((q for q, x in dele.items() if x == h and q in M), None)
                    if src_m:
                        os.makedirs(os.path.dirname(dst), exist_ok=True); os.rename("%s/%s" % (self.orig, src_m), dst)
                        del dele[src_m]; M.pop(src_m); B.pop(src_m, None); done["rename"].append((app, src_m, p)); self.journal(app=app, a="rename", p=p, frm=src_m, sha=h)
                    else:
                        try: self.copy_in(src, dst, h)
                        except Changing: done["pending"].append((app, p)); continue
                        done["ingest"].append((app, p)); self.journal(app=app, a="ingest", p=p, sha=h)
                    M[p] = B[p] = h; own = True
                L[p] = {"k": "file", "fp": fp, "sha": h, "keep": keep, "own": own}
            for q, h in dele.items():
                try: same = self.hsh("%s/%s" % (self.orig, q)) == h
                except FileNotFoundError: same = None
                if same: self.trash(app, q, h); done["trash"].append((app, q))
                elif same is False: H[q] = self.hsh("%s/%s" % (self.orig, q)); done["conflict"].append((app, "delete", q))      # replaced this very moment
                M.pop(q)
            seen_opq = {p: sorted(q for q in B if under(q, p) and q not in files) for p in opq}
            for q in gone: B.pop(q, None)                                 # consumed: the name is free again for this app
            for p in wh:
                L.setdefault(p, {"k": "wh"})
                for d, _, _ in list(os.walk("%s/%s" % (self.orig, p), topdown=False)):
                    if not os.listdir(d): os.rmdir(d)
            for p in opq: L[p] = {"k": "opq", "gone": sorted(set(L.get(p, {}).get("gone", [])) | set(seen_opq[p]))}
        self.save(); return done

    def open_files(self):
        """files in the write layers that somebody has open for writing; as long as there are any, no cut: the writer would go on in the old layer"""
        r = []
        for a, up in self.uppers.items():
            for p in self.scan(up)[0]:
                try:
                    if writer_open("%s/%s" % (up, p)): r.append((a, p))
                except FileNotFoundError: r.append((a, p))                      # renamed or deleted this very moment: look again
        return r

    # ---- new write layer for a view, from the entries that have to stay
    def cut(self, app, newup):
        """Build a clean write layer: sidecars, changed media, undecided conflicts, unfinished files' parents. The old one is only read."""
        up, L = self.uppers[app], self.st["ledger"][app]; files, wh, opq, dirs = self.scan(up); M = self.master(); os.makedirs(newup)
        def cp(s, d): t = os.stat(s); os.chown(d, t.st_uid, t.st_gid); os.chmod(d, stat.S_IMODE(t.st_mode)); os.utime(d, ns=(t.st_atime_ns, t.st_mtime_ns))   # not copystat: as root it also copies trusted.overlay.*
        def parents(p):
            q = ""                                                              # attributes as in the old layer
            for x in p.split("/")[:-1]:
                q = q + "/" + x if q else x
                if not os.path.isdir("%s/%s" % (newup, q)): os.mkdir("%s/%s" % (newup, q)); cp("%s/%s" % (up, q), "%s/%s" % (newup, q))
        keep = {}; moved = {}
        if self.follow:                                                         # a sidecar goes with its photo when the photo got a new path in the master
            snap = self.st.get("snap", {}).get(app, {}); new = {h: q for q, h in M.items() if q not in snap}
            for p in files:
                b = p[:-len(os.path.splitext(p)[1])]
                if is_side(p) and b in snap and b not in M and snap[b] in new: moved[p] = new[snap[b]] + os.path.splitext(p)[1]; self.journal(app=app, a="sidecar-follows", p=moved[p], frm=p)
        for p in files:
            if L.get(p, {}).get("keep") or p not in L:
                if p in moved: os.makedirs(os.path.dirname("%s/%s" % (newup, moved[p])), exist_ok=True)
                else: parents(p)
                q = moved.get(p, p); d = "%s/%s" % (newup, q); shutil.copyfile("%s/%s" % (up, p), d); cp("%s/%s" % (up, p), d)      # no overlay xattrs are copied
                if p in L and L[p].get("keep"): s = os.stat(d); keep[q] = dict(L[p], fp=[s.st_size, s.st_mtime_ns, s.st_ino])
        H = self.st["held"][app] = {p: h for p, h in self.st["held"][app].items() if p in M and p not in files}
        for p in H: os.makedirs(os.path.dirname("%s/%s" % (newup, p)), exist_ok=True); os.mknod("%s/%s" % (newup, p), stat.S_IFCHR, os.makedev(0, 0)); keep[p] = {"k": "wh"}
        for p in dirs:                                                          # empty directories the app made
            if not os.path.isdir("%s/%s" % (self.orig, p)) and not os.path.exists("%s/%s" % (newup, p)) and not any(under(q, p) for q in files): parents(p + "/x")
        t = os.stat(up); os.chown(newup, t.st_uid, t.st_gid); os.chmod(newup, stat.S_IMODE(t.st_mode))
        self.uppers[app] = newup; self.st["ledger"][app] = keep; self.st["base"][app] = M; self.st.setdefault("snap", {})[app] = dict(M); self.save()

    def set_base(self, app): self.st["base"][app] = self.master(); self.st.setdefault("snap", {})[app] = dict(self.st["base"][app]); self.save()


if __name__ == "__main__":
    if sys.argv[1] == "writer-open": print("still open for writing" if writer_open(sys.argv[2]) else "no writer, complete")
