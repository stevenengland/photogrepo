#!/usr/bin/env python3
"""photogrepo core prototype (throwaway lab code).

Master repo of originals on any ordinary Linux filesystem, with the things
ZFS/btrfs would give us done in software:
  * content hashes + scrub        -> `verify`
  * self-healing                  -> `parity` + `verify --repair`
  * undelete / retention          -> `trash` / `restore` / `purge`
  * audit trail                   -> `journal` table (every command appends)

Only stdlib is required. Optional: Pillow (EXIF date + perceptual hash),
exiftool (EXIF date, if on PATH), blake3 / reedsolo (benchmarks only).
"""
import argparse
import collections
import contextlib
import datetime
import errno
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

EXIFTOOL = shutil.which("exiftool")
CHUNK = 1 << 20
TMP_PREFIX = ".pgtmp-"
SIDECAR_EXTS = {".xmp", ".aae", ".json"}
PIL_EXTS = {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".webp"}
DEFAULT_CONFIG = {
    "schema": 1,
    "hash_algo": "sha256",
    "retention_days": 90,
    "reingest_trashed": "restore",  # or "skip"
    "parity": {"block": 4096, "data": 32, "parity": 2, "smax": 512},
    "near_dup_distance": 4,
}

SCHEMA = """
CREATE TABLE files(
  id INTEGER PRIMARY KEY,
  hash TEXT NOT NULL,
  relpath TEXT NOT NULL,              -- relative to originals/
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  origin TEXT,
  original_name TEXT,
  ingested_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('active','trash','deleted')),
  group_id TEXT NOT NULL,
  is_sidecar INTEGER NOT NULL DEFAULT 0,
  derived_from TEXT,                  -- parent content hash (lineage)
  taken_at TEXT, date_source TEXT, phash TEXT,
  trash_relpath TEXT, trashed_at TEXT, trash_deadline TEXT,
  trash_reason TEXT, trash_requested_by TEXT, deleted_at TEXT,
  parity_at TEXT, verified_at TEXT);
CREATE UNIQUE INDEX files_relpath_live ON files(relpath) WHERE status IN ('active','trash');
CREATE INDEX files_hash ON files(hash);
CREATE INDEX files_group ON files(group_id);
CREATE TABLE journal(
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, channel TEXT,
  action TEXT NOT NULL, hash TEXT, details TEXT NOT NULL);
CREATE TABLE pending(          -- write-ahead intents for multi-step file operations
  id INTEGER PRIMARY KEY, op TEXT NOT NULL, started_at TEXT NOT NULL, details TEXT NOT NULL);
CREATE TABLE ingest_plan(      -- keeps group id / target name stable across interrupted runs
  landing_dir TEXT NOT NULL, stem TEXT NOT NULL, details TEXT NOT NULL,
  PRIMARY KEY(landing_dir, stem));
"""


# ----------------------------------------------------------------------------
# small helpers
# ----------------------------------------------------------------------------
def now_iso(ts=None):
    ts = time.time() if ts is None else ts
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s):
    try:
        return float(s)
    except ValueError:
        pass
    d = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d.timestamp()


def die(msg, code=2):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)


_crash_counts = collections.Counter()


def crash(point):
    """Test hook: PHOTOGREPO_CRASH_AT=<point>[:<nth>] hard-kills the process there."""
    spec = os.environ.get("PHOTOGREPO_CRASH_AT")
    if not spec:
        return
    name, _, nth = spec.partition(":")
    if name == point:
        _crash_counts[point] += 1
        if _crash_counts[point] == int(nth or 1):
            os._exit(77)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass  # some network filesystems refuse fsync on directories


def link_noreplace(tmp, final):
    """Atomically give `tmp` the name `final` without ever overwriting. False if final exists."""
    try:
        os.link(tmp, final)
    except FileExistsError:
        return False
    except OSError as e:
        if e.errno not in (errno.EPERM, errno.ENOTSUP, errno.ENOSYS, errno.EMLINK, errno.EACCES):
            raise
        # filesystem without hardlinks (SMB, FAT, some FUSE): check + rename (not race free;
        # acceptable because the repo lock makes this service the only writer)
        if os.path.lexists(final):
            return False
        os.rename(tmp, final)
        return True
    os.unlink(tmp)
    return True


def split_name(name):
    """'IMG_1.jpg.xmp' -> ('IMG_1', '.jpg.xmp'); 'IMG_1.CR2' -> ('IMG_1', '.CR2')."""
    base, rest = name, ""
    root, ext = os.path.splitext(base)
    if ext.lower() in SIDECAR_EXTS and root:
        base, rest = root, ext
        root, ext = os.path.splitext(base)
    if ext and len(ext) <= 6 and root:
        base, rest = root, ext + rest
    return base, rest


def is_sidecar(name):
    return os.path.splitext(name)[1].lower() in SIDECAR_EXTS


def exif_date(path):
    """DateTimeOriginal as naive datetime, or None. exiftool if present, else Pillow."""
    raw = None
    if EXIFTOOL:
        try:
            raw = subprocess.run([EXIFTOOL, "-s3", "-DateTimeOriginal", path], capture_output=True,
                                 text=True, timeout=30).stdout.strip()
        except Exception:
            raw = None
    elif Image is not None and os.path.splitext(path)[1].lower() in PIL_EXTS:
        try:
            with Image.open(path) as im:
                raw = im.getexif().get_ifd(0x8769).get(36867)
        except Exception:
            raw = None
    if not raw:
        return None
    try:
        d = datetime.datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    return d if 1970 <= d.year <= 2100 else None


def dhash(path):
    """64-bit difference hash (stand-in for a real near-duplicate detector)."""
    if Image is None or os.path.splitext(path)[1].lower() not in PIL_EXTS:
        return None
    try:
        with Image.open(path) as im:
            g = im.convert("L").resize((9, 8), Image.LANCZOS)
            px = list(g.getdata())
    except Exception:
        return None
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
    return "%016x" % bits


# ----------------------------------------------------------------------------
# parity: systematic Cauchy Reed-Solomon erasure code over GF(2^8), block-wise
#   * file is cut into 4 KiB blocks, every block has an 8-byte blake2b checksum
#     (tells us WHICH blocks are bad -> erasures, so K parity blocks fix K bad blocks)
#   * a segment (<= data*smax blocks = 64 MiB) is cut into `data` contiguous regions of
#     S blocks; stripe s = block s of every region; `parity` parity blocks per stripe.
#     => contiguous damage of up to parity*S blocks is recoverable (interleaving),
#        and the arithmetic runs on whole regions (bytes.translate + big-int XOR).
# ----------------------------------------------------------------------------
GF_EXP = [0] * 512
GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    GF_EXP[_i] = _x
    GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    GF_EXP[_i] = GF_EXP[_i - 255]
_MULTAB = {}


def gf_mul(a, b):
    return 0 if a == 0 or b == 0 else GF_EXP[GF_LOG[a] + GF_LOG[b]]


def gf_inv(a):
    return GF_EXP[255 - GF_LOG[a]]


def multab(c):
    t = _MULTAB.get(c)
    if t is None:
        t = _MULTAB[c] = bytes(gf_mul(c, v) for v in range(256))
    return t


def cauchy(j, i, k):
    """coefficient of data region i in parity row j (x_j = j, y_i = k + i, disjoint sets)."""
    return gf_inv(j ^ (k + i))


def gf_matinv(m):
    n = len(m)
    a = [list(r) + [1 if i == j else 0 for j in range(n)] for i, r in enumerate(m)]
    for c in range(n):
        p = next(r for r in range(c, n) if a[r][c])
        a[c], a[p] = a[p], a[c]
        inv = gf_inv(a[c][c])
        a[c] = [gf_mul(v, inv) for v in a[c]]
        for r in range(n):
            if r != c and a[r][c]:
                f = a[r][c]
                a[r] = [v ^ gf_mul(f, w) for v, w in zip(a[r], a[c])]
    return [r[n:] for r in a]


def mul_region(buf, c):
    return int.from_bytes(bytes(buf).translate(multab(c)), "little")


def bsum(b):
    return hashlib.blake2b(b, digest_size=8).digest()


PAR_MAGIC = b"PGPAR1\n"
PAR_HDR = 1024


class ParityError(Exception):
    pass


def seg_layout(size, p):
    B, N, SMAX = p["block"], p["data"], p["smax"]
    segs, off = [], 0
    while off < size:
        ln = min(N * SMAX * B, size - off)
        nb = -(-ln // B)
        segs.append((off, ln, nb, -(-nb // N)))
        off += ln
    return segs


def _par_header(hash_, size, p):
    body = PAR_MAGIC + json.dumps({"hash": hash_, "size": size, "params": p}, sort_keys=True).encode()
    body = body.ljust(PAR_HDR - 32, b"\0")
    return body + hashlib.sha256(body).digest()


def encode_segment(data, S, p):
    """-> list of `parity` parity regions (each S*block bytes) for one segment."""
    B, K = p["block"], p["parity"]
    RB = S * B
    nreg = -(-len(data) // RB)
    out = []
    for j in range(K):
        acc = 0
        for i in range(nreg):
            acc ^= mul_region(data[i * RB:(i + 1) * RB], cauchy(j, i, K))
        out.append(acc.to_bytes(RB, "little"))
    return out


def parity_create(src, par, hash_, size, p):
    """Write parity file for src. Refuses if src does not match hash_ (never protect garbage)."""
    B = p["block"]
    os.makedirs(os.path.dirname(par), exist_ok=True)
    tmp = par + ".tmp"
    hdr = _par_header(hash_, size, p)
    h = hashlib.sha256()
    dck, pck = [], []
    with open(src, "rb") as f, open(tmp, "wb") as out:
        out.write(hdr)
        for off, ln, nb, S in seg_layout(size, p):
            data = f.read(ln)
            if len(data) != ln:
                break
            h.update(data)
            mv = memoryview(data)
            dck.extend(bsum(mv[b * B:(b + 1) * B]) for b in range(nb))
            for pj in encode_segment(data, S, p):
                out.write(pj)
                mvp = memoryview(pj)
                pck.extend(bsum(mvp[s * B:(s + 1) * B]) for s in range(S))
        extra = f.read(1)
        if extra or h.hexdigest() != hash_:
            out.close()
            os.unlink(tmp)
            raise ParityError("source does not match manifest hash; parity not written")
        table = b"".join(dck) + b"".join(pck)
        table += hashlib.sha256(table).digest()
        out.write(table + table + hdr)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, par)
    fsync_dir(os.path.dirname(par))
    return os.path.getsize(par)


def parity_load(par):
    """-> (meta, table, parity_len). Header and checksum table are each stored twice."""
    fsize = os.path.getsize(par)
    with open(par, "rb") as f:
        meta = None
        for pos in (0, fsize - PAR_HDR):
            if pos < 0:
                continue
            f.seek(pos)
            raw = f.read(PAR_HDR)
            if len(raw) == PAR_HDR and raw.startswith(PAR_MAGIC) and \
                    hashlib.sha256(raw[:-32]).digest() == raw[-32:]:
                meta = json.loads(raw[len(PAR_MAGIC):-32].rstrip(b"\0"))
                break
        if meta is None:
            raise ParityError("both parity headers unreadable")
        p = meta["params"]
        segs = seg_layout(meta["size"], p)
        nd = sum(s[2] for s in segs)
        npar = sum(s[3] for s in segs) * p["parity"]
        plen = npar * p["block"]
        tlen = (nd + npar) * 8
        for copy in (0, 1):
            f.seek(PAR_HDR + plen + copy * (tlen + 32))
            raw = f.read(tlen + 32)
            if len(raw) == tlen + 32 and hashlib.sha256(raw[:tlen]).digest() == raw[tlen:]:
                return meta, raw[:tlen], plen
    raise ParityError("both checksum tables unreadable")


def parity_selfcheck(par, hash_=None):
    """-> number of damaged parity blocks (0 = fine); raises ParityError if unusable."""
    meta, table, plen = parity_load(par)
    if hash_ and meta["hash"] != hash_:
        raise ParityError("parity file belongs to another hash")
    p = meta["params"]
    B = p["block"]
    nd = sum(s[2] for s in seg_layout(meta["size"], p))
    bad, idx = 0, nd
    with open(par, "rb") as f:
        f.seek(PAR_HDR)
        left = plen
        while left > 0:
            buf = f.read(min(left, 256 * B))
            buf = buf.ljust(min(left, 256 * B), b"\0")
            mv = memoryview(buf)
            for o in range(0, len(buf), B):
                if bsum(mv[o:o + B]) != table[idx * 8:idx * 8 + 8]:
                    bad += 1
                idx += 1
            left -= len(buf)
    return bad


def parity_repair(path, par, out_path):
    """Rebuild `path` into out_path using parity. Never touches `path`.
    -> dict(status='repaired'|'unrecoverable'|'parity_unusable', ...)"""
    try:
        meta, table, _ = parity_load(par)
    except (ParityError, OSError) as e:
        return {"status": "parity_unusable", "detail": str(e)}
    p = meta["params"]
    B, K = p["block"], p["parity"]
    segs = seg_layout(meta["size"], p)
    nd_total = sum(s[2] for s in segs)
    di, pi, poff = 0, nd_total, PAR_HDR
    h = hashlib.sha256()
    bad_data = bad_par = 0
    with open(path, "rb") as f, open(par, "rb") as pf, open(out_path, "wb") as out:
        for off, ln, nb, S in segs:
            f.seek(off)
            data = bytearray(f.read(ln))
            data.extend(bytes(ln - len(data)))  # truncated file -> missing blocks are erasures
            mv = memoryview(data)
            bad = [b for b in range(nb) if bsum(mv[b * B:(b + 1) * B]) != table[(di + b) * 8:(di + b) * 8 + 8]]
            del mv
            RB = S * B
            pf.seek(poff)
            pdata = pf.read(K * RB).ljust(K * RB, b"\0")
            if bad:
                bad_data += len(bad)
                pmv = memoryview(pdata)
                badp = set()
                for j in range(K):
                    for s in range(S):
                        o = j * RB + s * B
                        if bsum(pmv[o:o + B]) != table[(pi + j * S + s) * 8:(pi + j * S + s) * 8 + 8]:
                            badp.add((j, s))
                bad_par += len(badp)
                nreg = -(-nb // S)
                stripes = collections.defaultdict(list)
                for b in bad:
                    stripes[b % S].append(b // S)
                for s, E in sorted(stripes.items()):
                    J = [j for j in range(K) if (j, s) not in badp]
                    if len(E) > len(J):
                        return {"status": "unrecoverable", "bad_data_blocks": bad_data, "bad_parity_blocks": bad_par,
                                "detail": "segment@%d stripe %d: %d damaged data blocks, %d usable parity blocks"
                                          % (off, s, len(E), len(J))}
                    J = J[:len(E)]
                    syn = []
                    for j in J:
                        acc = int.from_bytes(pdata[j * RB + s * B:j * RB + (s + 1) * B], "little")
                        for i in range(nreg):
                            b = i * S + s
                            if i in E or b >= nb:
                                continue
                            acc ^= mul_region(data[b * B:(b + 1) * B], cauchy(j, i, K))
                        syn.append(acc.to_bytes(B, "little"))
                    minv = gf_matinv([[cauchy(j, i, K) for i in E] for j in J])
                    for bi, i in enumerate(E):
                        acc = 0
                        for a in range(len(J)):
                            if minv[bi][a]:
                                acc ^= mul_region(syn[a], minv[bi][a])
                        b = i * S + s
                        blen = min(B, ln - b * B)
                        data[b * B:b * B + blen] = acc.to_bytes(B, "little")[:blen]
            out.write(data)
            h.update(data)
            di += nb
            pi += K * S
            poff += K * RB
        out.flush()
        os.fsync(out.fileno())
    if h.hexdigest() != meta["hash"]:
        return {"status": "unrecoverable", "bad_data_blocks": bad_data, "bad_parity_blocks": bad_par,
                "detail": "sha256 mismatch after reconstruction"}
    return {"status": "repaired", "bad_data_blocks": bad_data, "bad_parity_blocks": bad_par}


# ----------------------------------------------------------------------------
# repository
# ----------------------------------------------------------------------------
class Repo:
    def __init__(self, root, actor="cli", channel=None):
        self.root = os.path.abspath(root)
        self.orig = os.path.join(self.root, "originals")
        self.trash = os.path.join(self.root, "trash")
        self.meta = os.path.join(self.root, "meta")
        self.parity = os.path.join(self.root, "parity")
        self.dbpath = os.path.join(self.meta, "manifest.sqlite")
        self.cfgpath = os.path.join(self.meta, "config.json")
        self.actor, self.channel = actor, channel
        self.db = None
        self.cfg = dict(DEFAULT_CONFIG)

    # -- plumbing -------------------------------------------------------------
    def connect(self):
        self.db = sqlite3.connect(self.dbpath, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=DELETE")  # WAL needs shared memory: not for NFS/SMB
        self.db.execute("PRAGMA synchronous=FULL")

    def open(self):
        if not os.path.exists(self.dbpath):
            die("not a photogrepo repo (run init): " + self.root)
        self.connect()
        with open(self.cfgpath) as f:
            self.cfg.update(json.load(f))
        return self

    def lock(self):
        self._lockf = open(os.path.join(self.meta, "lock"), "w")
        try:
            fcntl.flock(self._lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            die("repo is locked by another photogrepo process")

    @contextlib.contextmanager
    def txn(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def journal(self, action, hash_=None, **details):
        self.db.execute("INSERT INTO journal(ts,actor,channel,action,hash,details) VALUES(?,?,?,?,?,?)",
                        (now_iso(), self.actor, self.channel, action, hash_, json.dumps(details, sort_keys=True)))

    def path_of(self, row):
        if row["status"] == "trash":
            return os.path.join(self.trash, row["trash_relpath"])
        return os.path.join(self.orig, row["relpath"])

    def par_path(self, h):
        return os.path.join(self.parity, h[:2], h + ".par")

    def resolve(self, ref, statuses):
        q = ",".join("?" * len(statuses))
        if ref.startswith("id:"):
            rows = self.db.execute("SELECT * FROM files WHERE id=? AND status IN (%s)" % q,
                                   [int(ref[3:])] + list(statuses)).fetchall()
        else:
            if len(ref) < 8:
                die("hash prefix too short (min 8 chars)")
            rows = self.db.execute("SELECT * FROM files WHERE hash LIKE ? AND status IN (%s)" % q,
                                   [ref + "%"] + list(statuses)).fetchall()
        if not rows:
            die("no %s file matches %s" % ("/".join(statuses), ref))
        if len(rows) > 1:
            die("ambiguous reference %s, use one of: %s" % (ref, ", ".join("id:%d" % r["id"] for r in rows)))
        return rows[0]

    def free(self, rel):
        if os.path.lexists(os.path.join(self.orig, rel)):
            return False
        return self.db.execute("SELECT 1 FROM files WHERE relpath=? AND status IN ('active','trash')",
                               (rel,)).fetchone() is None

    # -- write-ahead intents ---------------------------------------------------
    def pend(self, op, details):
        cur = self.db.execute("INSERT INTO pending(op,started_at,details) VALUES(?,?,?)",
                              (op, now_iso(), json.dumps(details)))
        return cur.lastrowid

    def recover(self):
        """Roll interrupted operations forward (or back). Runs at the start of every mutating command."""
        n = 0
        for p in self.db.execute("SELECT * FROM pending ORDER BY id").fetchall():
            d = json.loads(p["details"])
            if p["op"] == "ingest":
                self._recover_ingest(p["id"], d)
            else:
                getattr(self, "_apply_" + p["op"])(p["id"], d, recovered=True)
            n += 1
        return n

    def _recover_ingest(self, pid, d):
        final = os.path.join(self.orig, d["relpath"])
        tmp = os.path.join(self.orig, d["tmp"])
        row = self.db.execute("SELECT id FROM files WHERE relpath=? AND hash=? AND status IN ('active','trash')",
                              (d["relpath"], d["hash"])).fetchone()
        outcome = "committed"
        if row is None:
            if os.path.isfile(final) and self.free_in_manifest(d["relpath"]) and sha256_file(final) == d["hash"]:
                with self.txn():
                    self._insert_row(d["row"], d["relpath"])
                    self.journal(d.get("action", "ingest"), d["hash"], relpath=d["relpath"], recovered=True,
                                 size=d["row"]["size"], origin=d["row"]["origin"],
                                 derived_from=d["row"]["derived_from"], group_id=d["row"]["group_id"])
                outcome = "rolled_forward"
            else:
                outcome = "rolled_back"
                self.journal("ingest_rollback", d["hash"], relpath=d["relpath"], src=d["src"])
        if os.path.lexists(tmp):
            os.unlink(tmp)
        if outcome != "rolled_back" and d.get("consume", True) and os.path.isfile(d["src"]) \
                and sha256_file(d["src"]) == d["hash"]:
            os.unlink(d["src"])
        self.db.execute("DELETE FROM pending WHERE id=?", (pid,))
        return outcome

    def free_in_manifest(self, rel):
        return self.db.execute("SELECT 1 FROM files WHERE relpath=? AND status IN ('active','trash')",
                               (rel,)).fetchone() is None

    def _insert_row(self, r, relpath):
        self.db.execute(
            "INSERT INTO files(hash,relpath,size,mtime,origin,original_name,ingested_at,status,group_id,"
            "is_sidecar,derived_from,taken_at,date_source,phash) VALUES(?,?,?,?,?,?,?,'active',?,?,?,?,?,?)",
            (r["hash"], relpath, r["size"], r["mtime"], r["origin"], r["original_name"], now_iso(),
             r["group_id"], r["is_sidecar"], r["derived_from"], r["taken_at"], r["date_source"], r["phash"]))

    # -- ingest ----------------------------------------------------------------
    def probe(self, path):
        """verify readable + stable, hash. -> info dict or None (problem journaled)."""
        name = os.path.basename(path)
        try:
            st1 = os.stat(path)
            h = sha256_file(path)
            st2 = os.stat(path)
        except OSError as e:
            self.journal("ingest_error", None, path=path, error=str(e))
            return None
        if (st1.st_size, st1.st_mtime_ns) != (st2.st_size, st2.st_mtime_ns):
            self.journal("ingest_skipped", h, path=path, reason="file changed while reading (still uploading?)")
            return None
        if st2.st_size == 0:
            self.journal("ingest_rejected", h, path=path, reason="empty file")
            return None
        return {"path": path, "name": name, "hash": h, "size": st2.st_size, "mtime": st2.st_mtime,
                "atime_ns": st2.st_atime_ns, "mtime_ns": st2.st_mtime_ns,
                "sidecar": is_sidecar(name), "rest": split_name(name)[1]}

    def find_dup(self, inf, group_id):
        if inf["sidecar"]:  # identical sidecars of different photos are NOT duplicates
            return self.db.execute("SELECT * FROM files WHERE hash=? AND status='active' AND group_id=?",
                                   (inf["hash"], group_id)).fetchone()
        return self.db.execute("SELECT * FROM files WHERE hash=? AND status='active' AND is_sidecar=0",
                               (inf["hash"],)).fetchone()

    def ingest_group(self, landing_dir, stem, members, origin):
        res = collections.Counter()
        members = sorted(members, key=lambda p: (is_sidecar(p), p))
        infos = []
        for p in members:
            inf = self.probe(p)
            if inf is None:
                res["error_or_skipped"] += 1
            else:
                infos.append(inf)
        if not infos:
            return res
        prow = self.db.execute("SELECT details FROM ingest_plan WHERE landing_dir=? AND stem=?",
                               (landing_dir, stem)).fetchone()
        if prow:
            plan = json.loads(prow["details"])
        else:
            plan = self.make_plan(stem, infos)
            self.db.execute("INSERT INTO ingest_plan(landing_dir,stem,details) VALUES(?,?,?)",
                            (landing_dir, stem, json.dumps(plan)))
        for inf in infos:
            res[self.ingest_one(inf, plan, origin)] += 1
        if not any(os.path.lexists(p) for p in members):
            self.db.execute("DELETE FROM ingest_plan WHERE landing_dir=? AND stem=?", (landing_dir, stem))
        return res

    def make_plan(self, stem, infos):
        adopt = None
        for inf in infos:
            if not inf["sidecar"]:
                adopt = self.find_dup(inf, None)
                if adopt:
                    break
        if adopt:  # part of this group is already in the repo: join it instead of forking a new group
            group_id = adopt["group_id"]
            target_dir = os.path.dirname(adopt["relpath"])
            base = split_name(os.path.basename(adopt["relpath"]))[0]
            taken, src = adopt["taken_at"], adopt["date_source"]
        else:
            group_id = "g-" + uuid.uuid4().hex[:16]
            base = stem
            d = None
            for inf in infos:
                d = exif_date(inf["path"])
                if d:
                    break
            if d:
                src = "exif"
            else:
                prim = [i for i in infos if not i["sidecar"]] or infos
                d = datetime.datetime.fromtimestamp(min(i["mtime"] for i in prim), datetime.timezone.utc)
                src = "mtime"
            taken = d.strftime("%Y-%m-%dT%H:%M:%S")
            target_dir = "%04d/%02d" % (d.year, d.month)
        new = [i for i in infos if not self.find_dup(i, group_id)]
        k = 0
        while True:  # one suffix for the whole group so RAW/JPEG/sidecar keep a common stem
            cand = base if k == 0 else "%s_%d" % (base, k)
            if all(self.free("%s/%s%s" % (target_dir, cand, i["rest"])) for i in new):
                break
            k += 1
        return {"group_id": group_id, "target_dir": target_dir, "target_stem": cand,
                "taken_at": taken, "date_source": src}

    def ingest_one(self, inf, plan, origin, derived_from=None, consume=True, action="ingest"):
        h, src = inf["hash"], inf["path"]
        dup = self.find_dup(inf, plan["group_id"])
        if dup:
            self.journal("duplicate", h, path=src, name=inf["name"], existing_id=dup["id"],
                         existing_relpath=dup["relpath"], origin=origin, during=action)
            if consume:
                os.unlink(src)
            return "duplicate"
        if not inf["sidecar"]:
            tr = self.db.execute("SELECT * FROM files WHERE hash=? AND status='trash' AND is_sidecar=0",
                                 (h,)).fetchone()
            if tr:
                if self.cfg["reingest_trashed"] == "restore":
                    self.restore_group(tr, why="re-ingested via " + str(origin))
                    self.journal("reingest_restored", h, path=src, origin=origin)
                    out = "restored_from_trash"
                else:
                    self.journal("reingest_skipped_trashed", h, path=src, origin=origin)
                    out = "skipped_trashed"
                if consume:
                    os.unlink(src)
                return out
        tdir = os.path.join(self.orig, plan["target_dir"])
        os.makedirs(tdir, exist_ok=True)
        name, k = plan["target_stem"] + inf["rest"], 0
        while not self.free(plan["target_dir"] + "/" + name):  # safety net; plan normally guarantees it
            k += 1
            name = "%s~%d%s" % (plan["target_stem"], k, inf["rest"])
        rel = plan["target_dir"] + "/" + name
        tmprel = "%s/%s%s-%s" % (plan["target_dir"], TMP_PREFIX, h[:16], uuid.uuid4().hex[:8])
        tmp = os.path.join(self.orig, tmprel)
        row = {"hash": h, "size": inf["size"], "mtime": inf["mtime"], "origin": origin,
               "original_name": inf["name"], "group_id": plan["group_id"], "is_sidecar": int(inf["sidecar"]),
               "derived_from": derived_from, "taken_at": plan["taken_at"], "date_source": plan["date_source"],
               "phash": dhash(src)}
        d = {"src": src, "hash": h, "relpath": rel, "tmp": tmprel, "row": row, "consume": consume,
             "action": action}
        pid = self.pend("ingest", d)
        crash("after_intent")
        hc, written, half = hashlib.sha256(), 0, False
        with open(src, "rb") as fi, open(tmp, "xb") as fo:
            while True:
                b = fi.read(CHUNK)
                if not b:
                    break
                fo.write(b)
                hc.update(b)
                written += len(b)
                if not half and written * 2 >= inf["size"] and written < inf["size"]:
                    half = True
                    fo.flush()
                    crash("mid_copy")
            fo.flush()
            os.fsync(fo.fileno())
            try:  # drop page cache so the read-back below really comes from the device
                os.posix_fadvise(fo.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except (OSError, AttributeError):
                pass
        if hc.hexdigest() != h or sha256_file(tmp) != h:
            os.unlink(tmp)
            self.db.execute("DELETE FROM pending WHERE id=?", (pid,))
            self.journal("ingest_error", h, path=src, error="copy verification failed (source changed or bad write)")
            return "error_or_skipped"
        os.utime(tmp, ns=(inf["atime_ns"], inf["mtime_ns"]))
        crash("after_copy")
        while not link_noreplace(tmp, os.path.join(self.orig, rel)):
            k += 1
            rel = "%s/%s~%d%s" % (plan["target_dir"], plan["target_stem"], k, inf["rest"])
            d["relpath"] = rel
            self.db.execute("UPDATE pending SET details=? WHERE id=?", (json.dumps(d), pid))
        fsync_dir(tdir)
        crash("after_rename")
        with self.txn():
            self._insert_row(row, rel)
            self.journal(action, h, relpath=rel, size=inf["size"], origin=origin, src=src,
                         group_id=plan["group_id"], derived_from=derived_from, date_source=plan["date_source"])
        crash("after_manifest")
        if consume:
            os.unlink(src)
        self.db.execute("DELETE FROM pending WHERE id=?", (pid,))
        return "derived" if derived_from else "ingested"

    # -- trash / restore / purge ----------------------------------------------
    def trash_group(self, row, reason, requested_by, now=None):
        now = time.time() if now is None else now
        members = self.db.execute("SELECT * FROM files WHERE group_id=? AND status='active' ORDER BY id",
                                  (row["group_id"],)).fetchall()
        items = []
        for m in members:
            trel, k = m["relpath"], 0
            while os.path.lexists(os.path.join(self.trash, trel)):
                k += 1
                trel = "%s.~%d" % (m["relpath"], k)
            items.append({"id": m["id"], "hash": m["hash"], "relpath": m["relpath"], "trash_relpath": trel})
        d = {"items": items, "reason": reason, "requested_by": requested_by, "trashed_at": now_iso(now),
             "deadline": now_iso(now + self.cfg["retention_days"] * 86400), "via": row["hash"]}
        self._apply_trash(self.pend("trash", d), d)
        return d

    def _apply_trash(self, pid, d, recovered=False):
        for it in d["items"]:
            src, dst = os.path.join(self.orig, it["relpath"]), os.path.join(self.trash, it["trash_relpath"])
            if os.path.lexists(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.rename(src, dst)  # same filesystem by construction (trash/ lives inside the repo)
                fsync_dir(os.path.dirname(dst))
                fsync_dir(os.path.dirname(src))
            crash("trash_mid")
        with self.txn():
            for it in d["items"]:
                self.db.execute(
                    "UPDATE files SET status='trash',trash_relpath=?,trashed_at=?,trash_deadline=?,trash_reason=?,"
                    "trash_requested_by=? WHERE id=? AND status='active'",
                    (it["trash_relpath"], d["trashed_at"], d["deadline"], d["reason"], d["requested_by"], it["id"]))
                self.journal("trash", it["hash"], relpath=it["relpath"], reason=d["reason"],
                             requested_by=d["requested_by"], deadline=d["deadline"], group_via=d["via"],
                             recovered=recovered)
            self.db.execute("DELETE FROM pending WHERE id=?", (pid,))

    def restore_group(self, row, why=None):
        members = self.db.execute("SELECT * FROM files WHERE group_id=? AND status='trash' ORDER BY id",
                                  (row["group_id"],)).fetchall()
        for m in members:
            if os.path.lexists(os.path.join(self.orig, m["relpath"])):
                die("cannot restore: %s is occupied in originals" % m["relpath"])
        d = {"items": [{"id": m["id"], "hash": m["hash"], "relpath": m["relpath"],
                        "trash_relpath": m["trash_relpath"]} for m in members], "why": why, "via": row["hash"]}
        self._apply_restore(self.pend("restore", d), d)
        return d

    def _apply_restore(self, pid, d, recovered=False):
        for it in d["items"]:
            src, dst = os.path.join(self.trash, it["trash_relpath"]), os.path.join(self.orig, it["relpath"])
            if os.path.lexists(src) and not os.path.lexists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.rename(src, dst)
                fsync_dir(os.path.dirname(dst))
            crash("restore_mid")
        with self.txn():
            for it in d["items"]:
                self.db.execute(
                    "UPDATE files SET status='active',trash_relpath=NULL,trashed_at=NULL,trash_deadline=NULL,"
                    "trash_reason=NULL,trash_requested_by=NULL WHERE id=? AND status='trash'", (it["id"],))
                self.journal("restore", it["hash"], relpath=it["relpath"], why=d["why"], group_via=d["via"],
                             recovered=recovered)
            self.db.execute("DELETE FROM pending WHERE id=?", (pid,))

    def _apply_purge(self, pid, d, recovered=False):
        for it in d["items"]:
            p = os.path.join(self.trash, it["trash_relpath"])
            if os.path.lexists(p):
                os.unlink(p)
                fsync_dir(os.path.dirname(p))
                with contextlib.suppress(OSError):  # tidy now-empty trash directories
                    os.removedirs(os.path.dirname(p))
            crash("purge_mid")
        os.makedirs(self.trash, exist_ok=True)
        with self.txn():
            for it in d["items"]:
                self.db.execute("UPDATE files SET status='deleted',deleted_at=? WHERE id=? AND status='trash'",
                                (d["now"], it["id"]))
                self.journal("purge", it["hash"], relpath=it["relpath"], deadline=it["deadline"], now=d["now"],
                             recovered=recovered)
            self.db.execute("DELETE FROM pending WHERE id=?", (pid,))
        for it in d["items"]:  # parity is keyed by content hash: drop it only when no live row needs it
            if not self.db.execute("SELECT 1 FROM files WHERE hash=? AND status IN ('active','trash')",
                                   (it["hash"],)).fetchone():
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(self.par_path(it["hash"]))

    # -- lineage ---------------------------------------------------------------
    def root_of(self, h):
        seen = set()
        while h not in seen:
            seen.add(h)
            r = self.db.execute("SELECT derived_from FROM files WHERE hash=? AND derived_from IS NOT NULL",
                                (h,)).fetchone()
            if not r:
                break
            h = r["derived_from"]
        return h

    def related(self, a, b):
        return self.root_of(a) == self.root_of(b)


# ----------------------------------------------------------------------------
# commands
# ----------------------------------------------------------------------------
def cmd_init(a):
    r = Repo(a.repo, a.actor, "init")
    if os.path.exists(r.dbpath):
        die("repo already initialised: " + r.root)
    for d in (r.orig, r.trash, r.meta, r.parity):
        os.makedirs(d, exist_ok=True)
    cfg = dict(DEFAULT_CONFIG)
    cfg["retention_days"] = a.retention_days
    with open(r.cfgpath, "w") as f:
        json.dump(cfg, f, indent=1)
    r.connect()
    r.db.executescript(SCHEMA)
    r.journal("init", None, root=r.root, config=cfg, exiftool=bool(EXIFTOOL), pillow=Image is not None)
    return {"repo": r.root, "config": cfg}, 0


def cmd_ingest(a):
    r = Repo(a.repo, a.actor, "ingest").open()
    r.lock()
    recovered = r.recover()
    landing = os.path.abspath(a.landing)
    groups = collections.OrderedDict()
    for dp, dns, fns in os.walk(landing):
        dns[:] = sorted(d for d in dns if not d.startswith("."))
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            if fn.startswith(".") or os.path.islink(p) or not os.path.isfile(p):
                continue
            groups.setdefault((dp, split_name(fn)[0]), []).append(p)
    res = collections.Counter()
    t0 = time.time()
    for (dp, stem), members in groups.items():
        res.update(r.ingest_group(dp, stem, members, a.origin))
    out = {"landing": landing, "origin": a.origin, "recovered_ops": recovered, "seconds": round(time.time() - t0, 3),
           "ingested": res["ingested"], "duplicate": res["duplicate"],
           "restored_from_trash": res["restored_from_trash"], "skipped_trashed": res["skipped_trashed"],
           "error_or_skipped": res["error_or_skipped"]}
    r.journal("ingest_run", None, **out)
    return out, 0


def cmd_derive(a):
    r = Repo(a.repo, a.actor, "derive").open()
    r.lock()
    r.recover()
    parent = r.db.execute("SELECT * FROM files WHERE hash LIKE ? AND status IN ('active','trash') ORDER BY id",
                          (getattr(a, "from") + "%",)).fetchone()
    if not parent:
        die("parent %s not found (active or trash)" % getattr(a, "from"))
    inf = r.probe(os.path.abspath(a.file))
    if inf is None:
        die("derive source unreadable, unstable or empty: " + a.file)
    target_dir = os.path.dirname(parent["relpath"])
    stem, k = split_name(inf["name"])[0], 0
    cand = stem
    while not r.free("%s/%s%s" % (target_dir, cand, inf["rest"])):
        k += 1
        cand = "%s_%d" % (stem, k)
    # own group on purpose: trashing an edit must never drag the original along
    plan = {"group_id": "g-" + uuid.uuid4().hex[:16], "target_dir": target_dir, "target_stem": cand,
            "taken_at": parent["taken_at"], "date_source": "parent"}
    res = r.ingest_one(inf, plan, a.origin, derived_from=parent["hash"], consume=not a.keep_source, action="derive")
    row = r.db.execute("SELECT relpath FROM files WHERE hash=? AND status='active'", (inf["hash"],)).fetchone()
    return {"result": res, "hash": inf["hash"], "derived_from": parent["hash"],
            "relpath": row["relpath"] if row else None}, 0


def cmd_trash(a):
    r = Repo(a.repo, a.actor, "trash").open()
    r.lock()
    r.recover()
    d = r.trash_group(r.resolve(a.hash, ["active"]), a.reason, a.requested_by,
                      parse_ts(a.now) if a.now else None)
    return {"trashed": [i["relpath"] for i in d["items"]], "deadline": d["deadline"]}, 0


def cmd_restore(a):
    r = Repo(a.repo, a.actor, "restore").open()
    r.lock()
    r.recover()
    d = r.restore_group(r.resolve(a.hash, ["trash"]), why="cli")
    return {"restored": [i["relpath"] for i in d["items"]]}, 0


def cmd_purge(a):
    r = Repo(a.repo, a.actor, "purge").open()
    r.lock()
    r.recover()
    now = now_iso(parse_ts(a.now) if a.now else None)
    rows = r.db.execute("SELECT * FROM files WHERE status='trash' AND trash_deadline<=? ORDER BY id", (now,)).fetchall()
    kept = r.db.execute("SELECT COUNT(*) FROM files WHERE status='trash'").fetchone()[0] - len(rows)
    d = {"now": now, "items": [{"id": x["id"], "hash": x["hash"], "relpath": x["relpath"],
                                "trash_relpath": x["trash_relpath"], "deadline": x["trash_deadline"]} for x in rows]}
    if rows:
        r._apply_purge(r.pend("purge", d), d)
    r.journal("purge_run", None, now=now, purged=len(rows), still_in_trash=kept)
    return {"now": now, "purged": [x["relpath"] for x in rows], "still_in_trash": kept}, 0


def cmd_parity(a):
    r = Repo(a.repo, a.actor, "parity").open()
    r.lock()
    r.recover()
    rows = r.db.execute("SELECT * FROM files WHERE status IN ('active','trash') ORDER BY id").fetchall()
    out = {"created": 0, "present": 0, "skipped_corrupt": [], "data_bytes": 0, "parity_bytes": 0}
    seen, t0 = set(), time.time()
    for row in rows:
        if row["hash"] in seen:
            continue
        seen.add(row["hash"])
        par = r.par_path(row["hash"])
        if os.path.exists(par) and not a.force:
            out["present"] += 1
            continue
        try:
            n = parity_create(r.path_of(row), par, row["hash"], row["size"], r.cfg["parity"])
        except (ParityError, OSError) as e:
            out["skipped_corrupt"].append(row["relpath"])
            r.journal("parity_skipped", row["hash"], relpath=row["relpath"], error=str(e))
            continue
        out["created"] += 1
        out["data_bytes"] += row["size"]
        out["parity_bytes"] += n
        with r.txn():
            r.db.execute("UPDATE files SET parity_at=? WHERE hash=?", (now_iso(), row["hash"]))
            r.journal("parity_create", row["hash"], relpath=row["relpath"], parity_bytes=n, size=row["size"])
    out["seconds"] = round(time.time() - t0, 3)
    out["overhead_pct"] = round(100.0 * out["parity_bytes"] / out["data_bytes"], 2) if out["data_bytes"] else None
    out["mb_per_s"] = round(out["data_bytes"] / 1e6 / max(out["seconds"], 1e-6), 1)
    r.journal("parity_run", None, **out)
    return out, (1 if out["skipped_corrupt"] else 0)


def cmd_verify(a):
    r = Repo(a.repo, a.actor, "verify").open()
    r.lock()
    r.recover()
    rows = r.db.execute("SELECT * FROM files WHERE status IN ('active','trash') ORDER BY id").fetchall()
    out = {"checked": 0, "ok": 0, "bytes": 0, "missing": [], "corrupted": [], "repaired": [], "unrecoverable": [],
           "unknown": [], "parity_missing": 0, "parity_damaged": [], "parity_rebuilt": []}
    known, good, ok_ids, t0 = set(), {}, [], time.time()
    for row in rows:
        p = r.path_of(row)
        known.add(os.path.normpath(p))
        out["checked"] += 1
        tag = "%s:%s" % (row["status"], row["trash_relpath"] if row["status"] == "trash" else row["relpath"])
        if not os.path.isfile(p):
            out["missing"].append(tag)
            r.journal("verify_missing", row["hash"], path=tag)
            continue
        size = os.path.getsize(p)
        h = sha256_file(p)
        out["bytes"] += size
        if h == row["hash"]:
            out["ok"] += 1
            ok_ids.append(row["id"])
            good[row["hash"]] = row
            continue
        info = {"path": tag, "expected_size": row["size"], "actual_size": size, "actual_hash": h}
        out["corrupted"].append(info)
        r.journal("verify_corrupt", row["hash"], **info)
        if not a.repair:
            continue
        par = r.par_path(row["hash"])
        tmp = os.path.join(os.path.dirname(p), TMP_PREFIX + "repair-" + row["hash"][:16])
        if os.path.exists(par):
            res = parity_repair(p, par, tmp)
        else:
            res = {"status": "no_parity", "detail": "no parity file for this hash"}
        if res["status"] == "repaired":
            os.replace(tmp, p)
            os.utime(p, (row["mtime"], row["mtime"]))
            fsync_dir(os.path.dirname(p))
            out["repaired"].append(tag)
            ok_ids.append(row["id"])
            good[row["hash"]] = row
            r.journal("repair", row["hash"], path=tag, **res)
        else:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            out["unrecoverable"].append({"path": tag, **res})
            r.journal("repair_failed", row["hash"], path=tag, **res)
    for base, label in ((r.orig, "originals"), (r.trash, "trash")):
        for dp, _, fns in os.walk(base):
            for fn in fns:
                p = os.path.normpath(os.path.join(dp, fn))
                if p not in known:
                    tag = "%s/%s" % (label, os.path.relpath(p, base))
                    out["unknown"].append(tag)
                    r.journal("verify_unknown", None, path=tag, stale_temp=fn.startswith(TMP_PREFIX))
    for h, row in good.items():  # scrub the parity data too
        par = r.par_path(h)
        if not os.path.exists(par):
            out["parity_missing"] += 1
            continue
        try:
            nbad = parity_selfcheck(par, h)
        except (ParityError, OSError):
            nbad = -1
        if nbad:
            out["parity_damaged"].append(row["relpath"])
            r.journal("verify_parity_damaged", h, relpath=row["relpath"], bad_blocks=nbad)
            if a.repair:
                parity_create(r.path_of(row), par, h, row["size"], r.cfg["parity"])
                out["parity_rebuilt"].append(row["relpath"])
                r.journal("parity_create", h, relpath=row["relpath"], rebuilt=True)
    with r.txn():
        ts = now_iso()
        r.db.executemany("UPDATE files SET verified_at=? WHERE id=?", [(ts, i) for i in ok_ids])
    out["seconds"] = round(time.time() - t0, 3)
    out["mb_per_s"] = round(out["bytes"] / 1e6 / max(out["seconds"], 1e-6), 1)
    problems = len(out["missing"]) + len(out["corrupted"]) - len(out["repaired"]) + len(out["unknown"]) \
        + len(out["parity_damaged"]) - len(out["parity_rebuilt"])
    out["clean"] = problems == 0
    r.journal("verify", None, repair=a.repair, **{k: (len(v) if isinstance(v, list) else v) for k, v in out.items()})
    return out, (0 if problems == 0 else 1)


def cmd_dupes(a):
    """Near-duplicate candidates (dHash) among active files; lineage-related pairs are labelled, not flagged."""
    r = Repo(a.repo, a.actor, "dupes").open()
    rows = r.db.execute("SELECT * FROM files WHERE status='active' AND phash IS NOT NULL ORDER BY id").fetchall()
    thr = r.cfg["near_dup_distance"]
    out = {"near_duplicates": [], "related": []}
    for i, x in enumerate(rows):
        for y in rows[i + 1:]:
            dist = bin(int(x["phash"], 16) ^ int(y["phash"], 16)).count("1")
            if dist <= thr:
                pair = {"a": x["relpath"], "b": y["relpath"], "a_hash": x["hash"], "b_hash": y["hash"], "distance": dist}
                out["related" if r.related(x["hash"], y["hash"]) else "near_duplicates"].append(pair)
    return out, 0


def cmd_journal(a):
    r = Repo(a.repo, a.actor, "journal").open()
    rows = r.db.execute("SELECT * FROM (SELECT * FROM journal ORDER BY id DESC LIMIT ?) ORDER BY id", (a.tail,)).fetchall()
    return {"entries": [dict(x) for x in rows]}, 0


def cmd_status(a):
    r = Repo(a.repo, a.actor, "status").open()
    c = {x["status"]: {"files": x["n"], "bytes": x["b"]} for x in
         r.db.execute("SELECT status, COUNT(*) n, SUM(size) b FROM files GROUP BY status")}
    c["pending_ops"] = r.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
    c["journal_entries"] = r.db.execute("SELECT COUNT(*) FROM journal").fetchone()[0]
    return c, 0


def cmd_bench(a):
    """Throughput numbers for this machine (CPU bound, data in RAM unless stated)."""
    out = {}
    buf = os.urandom(64 << 20)
    reps = 4

    def rate(fn, nbytes):
        t = time.perf_counter()
        fn()
        return round(nbytes / 1e6 / (time.perf_counter() - t), 1)

    def run_hash(mk):
        def go():
            h = mk()
            mv = memoryview(buf)
            for _ in range(reps):
                for o in range(0, len(buf), CHUNK):
                    h.update(mv[o:o + CHUNK])
            h.hexdigest()
        return go
    out["sha256_mb_s"] = rate(run_hash(hashlib.sha256), reps * len(buf))
    out["blake2b_mb_s"] = rate(run_hash(hashlib.blake2b), reps * len(buf))
    try:
        import blake3
        out["blake3_1thread_mb_s"] = rate(run_hash(blake3.blake3), reps * len(buf))
        out["blake3_multithread_mb_s"] = rate(lambda: [blake3.blake3(buf, max_threads=blake3.blake3.AUTO).hexdigest()
                                                         for _ in range(reps)], reps * len(buf))
    except ImportError:
        out["blake3"] = "not installed"
    p = DEFAULT_CONFIG["parity"]
    seg = buf[:p["data"] * p["smax"] * p["block"]]
    S = -(-(len(seg) // p["block"]) // p["data"])
    out["parity_encode_only_mb_s"] = rate(lambda: [encode_segment(seg, S, p) for _ in range(3)], 3 * len(seg))
    mv = memoryview(seg)
    out["block_checksums_mb_s"] = rate(lambda: [bsum(mv[o:o + 4096]) for o in range(0, len(seg), 4096)], len(seg))
    if a.workdir:
        os.makedirs(a.workdir, exist_ok=True)
        f = os.path.join(a.workdir, "bench.bin")
        with open(f, "wb") as fo:
            for _ in range(4):
                fo.write(buf)
            fo.flush()
            os.fsync(fo.fileno())
            os.posix_fadvise(fo.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        n = os.path.getsize(f)
        res = {}
        out["sha256_file_cold_mb_s"] = rate(lambda: res.update(h=sha256_file(f)), n)
        out["sha256_file_warm_mb_s"] = rate(lambda: sha256_file(f), n)
        out["parity_create_file_mb_s"] = rate(lambda: res.update(p=parity_create(f, f + ".par", res["h"], n, p)), n)
        out["parity_overhead_pct_256mb"] = round(100.0 * res["p"] / n, 2)
        out["parity_selfcheck_mb_s_of_data"] = rate(lambda: parity_selfcheck(f + ".par"), n)
        os.unlink(f)
        os.unlink(f + ".par")
    try:
        import reedsolo
        rs = reedsolo.RSCodec(16)  # RS(255,239), ~6.7% overhead - comparable to our 2/32
        sample = buf[:1 << 20]
        out["reedsolo_purepy_encode_mb_s"] = round(rate(lambda: rs.encode(sample), len(sample)), 3)
        out["reedsolo_gf_tables_match"] = all(
            reedsolo.gf_mul(x, y) == gf_mul(x, y) for x in range(0, 256, 5) for y in range(256))
    except ImportError:
        out["reedsolo"] = "not installed"
    return out, 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, repo=True):
        p = sub.add_parser(name)
        if repo:
            p.add_argument("--repo", required=True)
        p.add_argument("--actor", default=os.environ.get("PHOTOGREPO_ACTOR", "cli"))
        p.add_argument("--json", action="store_true")
        p.set_defaults(fn=fn)
        return p

    p = add("init", cmd_init)
    p.add_argument("--retention-days", type=float, default=90)
    p = add("ingest", cmd_ingest)
    p.add_argument("--landing", required=True)
    p.add_argument("--origin", default="landing")
    p = add("derive", cmd_derive)
    p.add_argument("--file", required=True)
    p.add_argument("--from", required=True, dest="from")
    p.add_argument("--origin", default="derive")
    p.add_argument("--keep-source", action="store_true")
    p = add("trash", cmd_trash)
    p.add_argument("hash")
    p.add_argument("--reason")
    p.add_argument("--requested-by")
    p.add_argument("--now", help="test hook: pretend trashing happens at this time")
    p = add("restore", cmd_restore)
    p.add_argument("hash")
    p = add("purge", cmd_purge)
    p.add_argument("--now")
    p = add("verify", cmd_verify)
    p.add_argument("--repair", action="store_true")
    p = add("parity", cmd_parity)
    p.add_argument("--force", action="store_true")
    add("dupes", cmd_dupes)
    p = add("journal", cmd_journal)
    p.add_argument("--tail", type=int, default=30)
    add("status", cmd_status)
    p = add("bench", cmd_bench, repo=False)
    p.add_argument("--workdir")
    a = ap.parse_args(argv)
    out, code = a.fn(a)
    if a.json:
        print(json.dumps(out, sort_keys=True))
    elif a.cmd == "journal":
        for e in out["entries"]:
            print("%(ts)s %(actor)s/%(channel)s %(action)-18s %(hash).12s %(details)s" % {**e, "hash": e["hash"] or "-"})
    else:
        print(json.dumps(out, indent=1, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
