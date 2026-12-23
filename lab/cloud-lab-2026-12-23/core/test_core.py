#!/usr/bin/env python3
"""Automated tests for the photogrepo core prototype.

Run:  python3 test_core.py        (prints PASS/FAIL per case, writes _work/test_results.json)
 or:  python3 -m pytest -q test_core.py
Everything happens under ./_work (synthetic data only).
"""
import hashlib
import json
import os
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "_work")
CLI = [sys.executable, os.path.join(HERE, "photogrepo.py")]
sys.path.insert(0, HERE)
import photogrepo as pg  # noqa: E402

try:
    from PIL import Image, ImageDraw, ImageEnhance
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

BIG = 20 * 1024 * 1024 + 1234  # ~20 MB, deliberately not block aligned
NOTES = {}                     # measurements collected for RESULTS.md


# ----------------------------------------------------------------------------- helpers
def run(*args, env=None, rc=0):
    e = dict(os.environ)
    e.update(env or {})
    p = subprocess.run(CLI + [str(a) for a in args] + ["--json"], capture_output=True, text=True, env=e)
    if rc is not None and p.returncode != rc:
        raise AssertionError("rc=%s (wanted %s) for %s\nstdout=%s\nstderr=%s"
                             % (p.returncode, rc, args, p.stdout[-800:], p.stderr[-800:]))
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except ValueError:
        out = {}
    out["_rc"], out["_stderr"] = p.returncode, p.stderr
    return out


def sha(path):
    return pg.sha256_file(path)


def fresh(name):
    d = os.path.join(WORK, name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(os.path.join(d, "landing"))
    run("init", "--repo", os.path.join(d, "repo"))
    return os.path.join(d, "repo"), os.path.join(d, "landing")


def rows(repo, where="1=1", args=()):
    db = sqlite3.connect(os.path.join(repo, "meta", "manifest.sqlite"))
    db.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in db.execute("SELECT * FROM files WHERE %s ORDER BY id" % where, args)]
    finally:
        db.close()


def journal(repo, action=None):
    db = sqlite3.connect(os.path.join(repo, "meta", "manifest.sqlite"))
    db.row_factory = sqlite3.Row
    try:
        q = "SELECT * FROM journal" + (" WHERE action=?" if action else "") + " ORDER BY id"
        return [dict(r) for r in db.execute(q, (action,) if action else ())]
    finally:
        db.close()


def disk_files(base):
    out = []
    for dp, _, fns in os.walk(base):
        out += [os.path.relpath(os.path.join(dp, f), base) for f in fns]
    return sorted(out)


def write(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def damage(path, offset, data):
    with open(path, "r+b") as f:
        f.seek(offset)
        f.write(data)


def flip_bit(path, offset, bit=0):
    with open(path, "r+b") as f:
        f.seek(offset)
        b = f.read(1)[0]
        f.seek(offset)
        f.write(bytes([b ^ (1 << bit)]))


def make_jpeg(path, seed, exif_dt=None, mtime=None, quality=90, tweak=None):
    rnd = random.Random(seed)
    im = Image.new("RGB", (640, 480))
    dr = ImageDraw.Draw(im)
    for y in range(0, 480, 4):
        dr.rectangle([0, y, 640, y + 4], fill=(y // 2, (seed * 40 + y // 3) % 256, 255 - y // 2))
    for _ in range(12):
        x, y = rnd.randrange(600), rnd.randrange(440)
        box = [x, y, x + rnd.randrange(30, 200), y + rnd.randrange(30, 200)]
        col = tuple(rnd.randrange(256) for _ in range(3))
        (dr.ellipse if rnd.random() < 0.5 else dr.rectangle)(box, fill=col)
    if tweak:
        im = tweak(im)
    kw = {}
    if exif_dt:
        ex = Image.Exif()
        ex[0x8769] = {36867: exif_dt}
        kw["exif"] = ex
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, "JPEG", quality=quality, **kw)
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


_corpus = None


def corpus():
    """300 small random files with camera-like names, 5 files of ~20 MB, 4 real JPEGs with EXIF dates."""
    global _corpus
    if _corpus:
        return _corpus
    base = os.path.join(WORK, "corpus")
    shutil.rmtree(base, ignore_errors=True)
    rnd = random.Random(42)
    exts = [".JPG", ".jpg", ".CR2", ".NEF", ".HEIC", ".MOV", ".MP4", ".DNG", ".PNG"]
    t0 = 1609459200  # 2021-01-01
    small = []
    for i in range(300):
        name = "%s_%04d%s" % (rnd.choice(["IMG", "DSC", "PXL", "VID"]), i, rnd.choice(exts))
        small.append(write(os.path.join(base, "small", name), os.urandom(rnd.randrange(1000, 48000)),
                           t0 + rnd.randrange(0, 3 * 365 * 86400)))
    big = [write(os.path.join(base, "big", "BIG_%d.MOV" % i), os.urandom(BIG), t0 + i * 40 * 86400) for i in range(5)]
    jpeg = []
    if HAVE_PIL:
        for i, dt in enumerate(["2015:03:14 09:26:53", "2016:08:01 18:00:00", "2018:12:24 20:15:00",
                                "2019:07:04 12:00:00"]):
            jpeg.append(make_jpeg(os.path.join(base, "jpeg", "EXIF_%d.jpg" % i), 100 + i, dt, mtime=t0 + 86400 * 400))
    _corpus = {"small": small, "big": big, "jpeg": jpeg}
    return _corpus


def put(landing, files, sub=""):
    for f in files:
        os.makedirs(os.path.join(landing, sub), exist_ok=True)
        shutil.copy2(f, os.path.join(landing, sub, os.path.basename(f)))


def assert_consistent(repo):
    """manifest <-> disk agree exactly and every active file hashes to its manifest hash."""
    act = rows(repo, "status='active'")
    assert sorted(r["relpath"] for r in act) == disk_files(os.path.join(repo, "originals")), "manifest != disk"
    for r in act:
        assert sha(os.path.join(repo, "originals", r["relpath"])) == r["hash"], "hash mismatch " + r["relpath"]
    return act


# ----------------------------------------------------------------------------- tests
def test_01_ingest_basic_and_idempotent():
    c = corpus()
    repo, land = fresh("t01")
    allf = c["small"] + c["big"] + c["jpeg"]
    src_hashes = sorted(sha(f) for f in allf)
    put(land, allf)
    nbytes = sum(os.path.getsize(f) for f in allf)
    out = run("ingest", "--repo", repo, "--landing", land, "--origin", "test-drop")
    assert out["ingested"] == len(allf) and out["duplicate"] == 0, out
    NOTES["ingest_files"] = len(allf)
    NOTES["ingest_mb"] = round(nbytes / 1e6, 1)
    NOTES["ingest_seconds"] = out["seconds"]
    NOTES["ingest_mb_s"] = round(nbytes / 1e6 / out["seconds"], 1)
    assert disk_files(land) == [], "landing not emptied"
    act = assert_consistent(repo)
    assert sorted(r["hash"] for r in act) == src_hashes
    assert all(r["origin"] == "test-drop" and r["status"] == "active" for r in act)
    for r in act:  # originals/YYYY/MM/<name>
        y, m, name = r["relpath"].split("/")
        assert len(y) == 4 and len(m) == 2 and name == r["original_name"], r["relpath"]
    if HAVE_PIL:  # EXIF date wins over mtime (mtime of the JPEGs is 2022-02)
        got = {r["original_name"]: (r["relpath"], r["date_source"]) for r in act if r["original_name"].startswith("EXIF_")}
        assert got["EXIF_0.jpg"] == ("2015/03/EXIF_0.jpg", "exif"), got
        assert got["EXIF_3.jpg"] == ("2019/07/EXIF_3.jpg", "exif"), got
    # idempotent: nothing to do on an empty landing dir
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["ingested"] == 0 and out["duplicate"] == 0
    # idempotent: the very same files dropped again are all recognised, nothing new on disk
    put(land, allf)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["ingested"] == 0 and out["duplicate"] == len(allf), out
    assert disk_files(land) == []
    assert len(assert_consistent(repo)) == len(allf)
    assert run("verify", "--repo", repo)["clean"]


def test_02_exact_duplicate_different_name():
    repo, land = fresh("t02")
    data = os.urandom(70000)
    write(os.path.join(land, "holiday.jpg"), data, 1650000000)
    run("ingest", "--repo", repo, "--landing", land)
    write(os.path.join(land, "sub", "copy of holiday (2).jpeg"), data, 1700000000)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["duplicate"] == 1 and out["ingested"] == 0, out
    assert disk_files(os.path.join(repo, "originals")) == ["2022/04/holiday.jpg"]
    assert disk_files(land) == []
    j = journal(repo, "duplicate")
    assert len(j) == 1 and j[0]["hash"] == hashlib.sha256(data).hexdigest()
    assert json.loads(j[0]["details"])["existing_relpath"] == "2022/04/holiday.jpg"
    # two identical files arriving in the same run: one ingested, one duplicate
    d2 = os.urandom(5000)
    write(os.path.join(land, "a.jpg"), d2, 1650000000)
    write(os.path.join(land, "b.jpg"), d2, 1650000000)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert (out["ingested"], out["duplicate"]) == (1, 1), out
    # an empty file is rejected, journaled and left in landing (never ingested, never deleted)
    write(os.path.join(land, "empty.jpg"), b"")
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["ingested"] == 0 and out["error_or_skipped"] == 1 and disk_files(land) == ["empty.jpg"]
    assert len(journal(repo, "ingest_rejected")) == 1


def test_03_name_collision_different_content():
    repo, land = fresh("t03")
    a, b, c, d = (os.urandom(30000) for _ in range(4))
    write(os.path.join(land, "IMG_0001.JPG"), a, 1650000000)
    run("ingest", "--repo", repo, "--landing", land)
    write(os.path.join(land, "IMG_0001.JPG"), b, 1650000500)          # later run, same name
    run("ingest", "--repo", repo, "--landing", land)
    write(os.path.join(land, "cam1", "IMG_0001.JPG"), c, 1650000600)  # same run, two sub dirs
    write(os.path.join(land, "cam2", "IMG_0001.JPG"), d, 1650000700)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["ingested"] == 2, out
    files = disk_files(os.path.join(repo, "originals"))
    assert files == ["2022/04/IMG_0001.JPG", "2022/04/IMG_0001_1.JPG", "2022/04/IMG_0001_2.JPG",
                     "2022/04/IMG_0001_3.JPG"], files
    o = os.path.join(repo, "originals", "2022/04")
    assert sha(os.path.join(o, "IMG_0001.JPG")) == hashlib.sha256(a).hexdigest(), "first file was overwritten"
    assert {sha(os.path.join(repo, "originals", f)) for f in files} == {hashlib.sha256(x).hexdigest() for x in (a, b, c, d)}
    # group level collision: RAW+JPEG where only the JPEG name is taken -> both get the same new stem
    write(os.path.join(land, "IMG_0001.JPG"), os.urandom(1000), 1650000800)
    write(os.path.join(land, "IMG_0001.CR2"), os.urandom(1000), 1650000800)
    run("ingest", "--repo", repo, "--landing", land)
    new = [f for f in disk_files(os.path.join(repo, "originals")) if f not in files]
    assert new == ["2022/04/IMG_0001_4.CR2", "2022/04/IMG_0001_4.JPG"], new
    assert_consistent(repo)
    # filesystems without hardlinks (SMB/FAT): simulated by making os.link fail -> rename fallback, still no overwrite
    d = os.path.join(WORK, "t03", "nolink")
    os.makedirs(d)
    x, y, z = (write(os.path.join(d, n), n.encode()) for n in ("x", "y", "z"))
    real_link = os.link
    try:
        def no_link(*a, **k):
            raise PermissionError(1, "Operation not permitted")
        os.link = no_link
        assert pg.link_noreplace(x, y) is False and open(y, "rb").read() == b"y" and os.path.exists(x)
        assert pg.link_noreplace(x, os.path.join(d, "fresh")) is True and not os.path.exists(x)
    finally:
        os.link = real_link
    assert pg.link_noreplace(z, y) is False and open(y, "rb").read() == b"y"


def test_04_interrupted_ingest():
    c = corpus()
    srcs = c["small"][:5] + [c["big"][0]]
    want = sorted(sha(f) for f in srcs)
    seen = {}
    for point in ["after_intent", "mid_copy", "after_copy", "after_rename", "after_manifest"]:
        repo, land = fresh("t04_" + point)
        put(land, srcs)
        nth = 1 if point == "mid_copy" else 3   # mid_copy only triggers on the multi-chunk 20 MB file
        out = run("ingest", "--repo", repo, "--landing", land, env={"PHOTOGREPO_CRASH_AT": "%s:%d" % (point, nth)}, rc=77)
        orig = os.path.join(repo, "originals")
        # state right after the crash
        visible = [f for f in disk_files(orig) if not os.path.basename(f).startswith(pg.TMP_PREFIX)]
        temps = [f for f in disk_files(orig) if os.path.basename(f).startswith(pg.TMP_PREFIX)]
        for f in visible:  # nothing half-written is visible under a final name
            assert sha(os.path.join(orig, f)) in want, "%s: partial file visible as %s" % (point, f)
        in_repo = {sha(os.path.join(orig, f)) for f in visible}
        in_land = {sha(os.path.join(land, f)) for f in disk_files(land)}
        assert in_repo | in_land == set(want), "%s: a file was lost" % point
        n_manifest = len(rows(repo))
        seen[point] = {"visible_final": len(visible), "temp_files": len(temps), "manifest_rows": n_manifest,
                       "left_in_landing": len(in_land)}
        if point == "mid_copy":
            assert len(temps) == 1 and os.path.getsize(os.path.join(orig, temps[0])) < BIG, "expected partial temp"
        if point == "after_rename":  # the 'copied but not in manifest' window
            assert len(visible) == n_manifest + 1, seen[point]
        # re-run recovers
        out = run("ingest", "--repo", repo, "--landing", land)
        assert out["recovered_ops"] == 1, out
        act = assert_consistent(repo)
        assert sorted(r["hash"] for r in act) == want, "%s: wrong set after recovery" % point
        assert len(rows(repo)) == len(srcs), "%s: duplicate manifest rows" % point
        assert disk_files(land) == [], "%s: landing not empty" % point
        assert not [f for f in disk_files(orig) if pg.TMP_PREFIX in f], "%s: temp left behind" % point
        assert len(journal(repo, "ingest")) == len(srcs), "%s: journal ingest count" % point
        if point == "after_rename":
            rec = [j for j in journal(repo, "ingest") if json.loads(j["details"]).get("recovered")]
            assert len(rec) == 1, "roll-forward not journaled"
        if point in ("after_intent", "mid_copy", "after_copy"):
            assert len(journal(repo, "ingest_rollback")) == 1
        assert run("verify", "--repo", repo)["clean"]
    NOTES["crash_points"] = seen
    # real SIGKILL at an arbitrary moment during a 300 file ingest, twice in a row
    repo, land = fresh("t04_sigkill")
    put(land, c["small"])
    want = sorted(sha(f) for f in c["small"])
    killed_at = []
    for delay in (0.25, 0.2):
        p = subprocess.Popen(CLI + ["ingest", "--repo", repo, "--landing", land], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        time.sleep(delay)
        p.send_signal(signal.SIGKILL)
        p.wait()
        killed_at.append(len(rows(repo)))
    assert 0 < killed_at[0] < 300, "kill did not land mid-run (%s) - timing dependent" % killed_at
    run("ingest", "--repo", repo, "--landing", land)
    act = assert_consistent(repo)
    assert sorted(r["hash"] for r in act) == want and len(rows(repo)) == 300 and disk_files(land) == []
    NOTES["sigkill_rows_at_kill"] = killed_at


def test_05_grouping_and_group_trash_restore():
    repo, land = fresh("t05")
    t = 1650000000
    names = ["IMG_1.CR2", "IMG_1.JPG", "IMG_1.JPG.xmp", "IMG_1.xmp", "IMG_2.HEIC", "IMG_2.MOV", "IMG_3.JPG"]
    data = {n: os.urandom(4000 + i) for i, n in enumerate(names)}
    same_xmp = b"<x:xmpmeta>identical default sidecar</x:xmpmeta>"
    data.update({"IMG_7.JPG": os.urandom(3000), "IMG_7.xmp": same_xmp, "IMG_8.JPG": os.urandom(3000), "IMG_8.xmp": same_xmp})
    for n, d in data.items():   # sidecars get a much later mtime: must still land next to their photo
        write(os.path.join(land, n), d, t + (200 * 86400 if n.endswith(".xmp") else 0))
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["ingested"] == len(data), out    # identical sidecars of different photos are both kept
    by = {r["original_name"]: r for r in rows(repo)}
    g1 = {by[n]["group_id"] for n in names[:4]}
    g2 = {by[n]["group_id"] for n in names[4:6]}
    assert len(g1) == 1 and len(g2) == 1 and g1 != g2, (g1, g2)
    assert by["IMG_3.JPG"]["group_id"] not in g1 | g2
    assert by["IMG_7.xmp"]["group_id"] == by["IMG_7.JPG"]["group_id"] != by["IMG_8.xmp"]["group_id"]
    assert {os.path.dirname(by[n]["relpath"]) for n in names[:4]} == {"2022/04"}
    # trash via the RAW -> whole group goes, others stay
    out = run("trash", "--repo", repo, by["IMG_1.CR2"]["hash"], "--reason", "blurry", "--requested-by", "immich:anna")
    assert sorted(out["trashed"]) == sorted("2022/04/" + n for n in names[:4]), out
    assert disk_files(os.path.join(repo, "trash")) == sorted("2022/04/" + n for n in names[:4])
    st = {r["original_name"]: r["status"] for r in rows(repo)}
    assert all(st[n] == "trash" for n in names[:4]) and all(st[n] == "active" for n in names[4:])
    assert not any(os.path.exists(os.path.join(repo, "originals", "2022/04", n)) for n in names[:4])
    assert run("verify", "--repo", repo)["clean"]
    # restore via a sidecar -> whole group back at its original paths
    out = run("restore", "--repo", repo, by["IMG_1.JPG.xmp"]["hash"])
    assert len(out["restored"]) == 4
    assert all(r["status"] == "active" and r["trash_deadline"] is None for r in rows(repo))
    assert disk_files(os.path.join(repo, "trash")) == []
    assert_consistent(repo)
    for n in names[:4]:
        assert sha(os.path.join(repo, "originals", "2022/04", n)) == hashlib.sha256(data[n]).hexdigest()
    # ambiguous hash (the two identical sidecars) must be refused, id: works
    out = run("trash", "--repo", repo, hashlib.sha256(same_xmp).hexdigest(), rc=2)
    assert "ambiguous" in out["_stderr"]
    # RAW arrives later than its already ingested JPEG twin -> joins the existing group
    write(os.path.join(land, "IMG_3.JPG"), data["IMG_3.JPG"], t)
    write(os.path.join(land, "IMG_3.CR2"), os.urandom(5000), t + 400 * 86400)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert (out["ingested"], out["duplicate"]) == (1, 1), out
    g3 = rows(repo, "original_name LIKE 'IMG_3.%'")
    assert len(g3) == 2 and g3[0]["group_id"] == g3[1]["group_id"]
    assert {os.path.dirname(r["relpath"]) for r in g3} == {"2022/04"}
    # interrupted group trash is rolled forward, never left half-done
    run("trash", "--repo", repo, by["IMG_2.MOV"]["hash"], env={"PHOTOGREPO_CRASH_AT": "trash_mid:1"}, rc=77)
    assert len(disk_files(os.path.join(repo, "trash"))) == 1 and len(rows(repo, "status='trash'")) == 0
    run("status", "--repo", repo)
    out = run("verify", "--repo", repo)     # any mutating command replays the intent first
    assert out["clean"], out
    assert len(rows(repo, "status='trash'")) == 2 and len(disk_files(os.path.join(repo, "trash"))) == 2


def test_06_derive_lineage_not_duplicates():
    repo, land = fresh("t06")
    if HAVE_PIL:
        make_jpeg(os.path.join(land, "PARENT.jpg"), 7, "2020:05:05 10:00:00")
    else:
        write(os.path.join(land, "PARENT.jpg"), os.urandom(50000), 1588672800)
    run("ingest", "--repo", repo, "--landing", land)
    parent = rows(repo)[0]
    edit = os.path.join(WORK, "t06", "edits", "PARENT.jpg")   # an "edited" version under the SAME name
    if HAVE_PIL:
        make_jpeg(edit, 7, quality=80, tweak=lambda im: ImageEnhance.Brightness(im).enhance(1.06))
    else:
        write(edit, os.urandom(40000))
    out = run("derive", "--repo", repo, "--file", edit, "--from", parent["hash"], "--origin", "photoprism-edit")
    assert out["result"] == "derived" and out["relpath"] == "2020/05/PARENT_1.jpg", out
    act = assert_consistent(repo)
    assert len(act) == 2, "parent and child must both be active"
    child = [r for r in act if r["hash"] != parent["hash"]][0]
    assert child["derived_from"] == parent["hash"] and child["group_id"] != parent["group_id"]
    assert len(journal(repo, "derive")) == 1 and len(journal(repo, "duplicate")) == 0
    if HAVE_PIL:
        # an unrelated re-encode of the same picture arrives through normal ingest (no lineage)
        make_jpeg(os.path.join(land, "whatsapp_copy.jpg"), 7, "2020:05:05 10:00:00", quality=60)
        run("ingest", "--repo", repo, "--landing", land)
        d = run("dupes", "--repo", repo)
        rel = {frozenset((p["a_hash"], p["b_hash"])) for p in d["related"]}
        near = {frozenset((p["a_hash"], p["b_hash"])) for p in d["near_duplicates"]}
        pc = frozenset((parent["hash"], child["hash"]))
        assert pc in rel and pc not in near, d
        assert any(parent["hash"] in s for s in near), "detector should still flag the unrelated re-encode: %s" % d
        NOTES["dupes_example"] = {"related": len(d["related"]), "near_duplicates": len(d["near_duplicates"])}
    # derive of a second generation keeps the chain; no-op edit (identical bytes) is a duplicate, not a child
    edit2 = write(os.path.join(WORK, "t06", "edits", "crop2.jpg"), os.urandom(20000))
    out = run("derive", "--repo", repo, "--file", edit2, "--from", child["hash"])
    assert out["result"] == "derived"
    shutil.copy(os.path.join(repo, "originals", parent["relpath"]), os.path.join(WORK, "t06", "edits", "noop.jpg"))
    out = run("derive", "--repo", repo, "--file", os.path.join(WORK, "t06", "edits", "noop.jpg"), "--from", parent["hash"])
    assert out["result"] == "duplicate"
    # trashing the child leaves the parent alone
    run("trash", "--repo", repo, child["hash"])
    st = {r["hash"]: r["status"] for r in rows(repo)}
    assert st[child["hash"]] == "trash" and st[parent["hash"]] == "active"


def test_07_trash_restore_purge():
    repo, land = fresh("t07")
    a, b = os.urandom(123456), os.urandom(65432)
    write(os.path.join(land, "keep.jpg"), a, 1650000000)
    write(os.path.join(land, "gone.jpg"), b, 1650000000)
    run("ingest", "--repo", repo, "--landing", land)
    run("parity", "--repo", repo)
    ha, hb = hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest()
    par_b = os.path.join(repo, "parity", hb[:2], hb + ".par")
    assert os.path.exists(par_b)
    # round trip
    run("trash", "--repo", repo, ha, "--reason", "test")
    assert sha(os.path.join(repo, "trash", "2022/04/keep.jpg")) == ha
    assert not os.path.exists(os.path.join(repo, "originals", "2022/04/keep.jpg"))
    run("restore", "--repo", repo, ha)
    assert sha(os.path.join(repo, "originals", "2022/04/keep.jpg")) == ha
    r = rows(repo, "hash=?", (ha,))[0]
    assert r["status"] == "active" and r["relpath"] == "2022/04/keep.jpg"
    # trash -> purge
    t0 = time.time()
    out = run("trash", "--repo", repo, hb, "--reason", "user delete", "--requested-by", "immich:bob")
    r = rows(repo, "hash=?", (hb,))[0]
    dl = pg.parse_ts(r["trash_deadline"])
    assert abs(dl - (t0 + 90 * 86400)) < 60, "deadline should be now + 90 days"
    assert r["trash_reason"] == "user delete" and r["trash_requested_by"] == "immich:bob"
    out = run("purge", "--repo", repo, "--now", pg.now_iso(t0 + 89 * 86400))
    assert out["purged"] == [] and out["still_in_trash"] == 1
    assert os.path.exists(os.path.join(repo, "trash", "2022/04/gone.jpg"))
    out = run("purge", "--repo", repo, "--now", pg.now_iso(t0 + 91 * 86400))
    assert out["purged"] == ["2022/04/gone.jpg"], out
    assert disk_files(os.path.join(repo, "trash")) == []
    r = rows(repo, "hash=?", (hb,))[0]
    assert r["status"] == "deleted" and r["deleted_at"], "manifest row must survive as tombstone"
    assert not os.path.exists(par_b), "parity of purged file should be removed"
    assert len(journal(repo, "purge")) == 1 and journal(repo, "purge")[0]["hash"] == hb
    out = run("restore", "--repo", repo, hb, rc=2)   # too late
    assert_consistent(repo)
    assert run("verify", "--repo", repo)["clean"]
    # policy check: content that sits in trash is re-uploaded -> restored (config reingest_trashed=restore)
    run("trash", "--repo", repo, ha)
    write(os.path.join(land, "keep_again.jpg"), a, 1650000000)
    out = run("ingest", "--repo", repo, "--landing", land)
    assert out["restored_from_trash"] == 1 and rows(repo, "hash=?", (ha,))[0]["status"] == "active", out


def test_08_verify_detects_damage():
    c = corpus()
    repo, land = fresh("t08")
    put(land, c["small"][:40])
    run("ingest", "--repo", repo, "--landing", land)
    out = run("verify", "--repo", repo, rc=0)
    assert out["clean"] and out["checked"] == 40
    act = rows(repo)
    o = os.path.join(repo, "originals")
    flip_bit(os.path.join(o, act[3]["relpath"]), 777, 5)                       # one flipped bit
    with open(os.path.join(o, act[7]["relpath"]), "r+b") as f:                 # truncated
        f.truncate(act[7]["size"] - 100)
    os.unlink(os.path.join(o, act[11]["relpath"]))                             # deleted
    write(os.path.join(o, "2022/01/stranger.jpg"), b"who put this here")       # unknown
    run("trash", "--repo", repo, act[20]["hash"])
    flip_bit(os.path.join(repo, "trash", act[20]["relpath"]), 10)              # trash is scrubbed too
    out = run("verify", "--repo", repo, rc=1)
    assert out["missing"] == ["active:" + act[11]["relpath"]], out["missing"]
    cor = {x["path"]: x for x in out["corrupted"]}
    assert set(cor) == {"active:" + act[3]["relpath"], "active:" + act[7]["relpath"], "trash:" + act[20]["relpath"]}, cor
    assert cor["active:" + act[7]["relpath"]]["actual_size"] == act[7]["size"] - 100
    assert out["unknown"] == ["originals/2022/01/stranger.jpg"], out["unknown"]
    assert out["ok"] == 36 and not out["clean"]
    for a in ("verify_missing", "verify_corrupt", "verify_unknown"):
        assert journal(repo, a), "no journal entry " + a


def test_09_parity_repair_and_limits():
    c = corpus()
    repo, land = fresh("t09")
    put(land, c["big"][:4] + c["small"][:20])
    run("ingest", "--repo", repo, "--landing", land)
    out = run("parity", "--repo", repo)
    assert out["created"] == 24 and not out["skipped_corrupt"], out
    NOTES["parity_run"] = {k: out[k] for k in ("created", "data_bytes", "parity_bytes", "overhead_pct", "seconds", "mb_per_s")}
    big = rows(repo, "size=?", (BIG,))
    o = os.path.join(repo, "originals")
    p = [os.path.join(o, r["relpath"]) for r in big]
    NOTES["parity_overhead_20mb_pct"] = round(100.0 * os.path.getsize(
        os.path.join(repo, "parity", big[0]["hash"][:2], big[0]["hash"] + ".par")) / BIG, 2)
    S = -(-(-(-BIG // 4096)) // 32)     # blocks per region for a 20 MB file (=161)
    # recoverable damage
    for off in (5, 7_000_000, BIG - 3):
        flip_bit(p[0], off, 3)                                  # three flipped bits, far apart
    damage(p[1], 4096 * 1000 + 1500, bytes(4096))               # zeroed 4 KiB, straddling two blocks
    damage(p[2], 3_000_001, bytes(1_000_000))                   # 1 MB burst (interleaving makes this fixable)
    small = rows(repo, "size<?", (BIG,))[0]
    flip_bit(os.path.join(o, small["relpath"]), 100)            # small files are protected as well
    out = run("verify", "--repo", repo, rc=1)                   # report only: nothing is changed
    assert len(out["corrupted"]) == 4 and not out["repaired"]
    assert sha(p[0]) != big[0]["hash"]
    t = time.time()
    out = run("verify", "--repo", repo, "--repair", rc=0)
    NOTES["repair_verify_seconds"] = round(time.time() - t, 2)
    assert len(out["repaired"]) == 4 and not out["unrecoverable"] and out["clean"], out
    for r, path in zip(big, p):
        assert sha(path) == r["hash"], "hash differs after repair"
    assert sha(os.path.join(o, small["relpath"])) == small["hash"]
    assert len(journal(repo, "repair")) == 4
    assert run("verify", "--repo", repo)["clean"]
    # truncation (tail missing) is repairable while it stays within the parity budget
    with open(p[0], "r+b") as f:
        f.truncate(BIG - 200_000)
    out = run("verify", "--repo", repo, "--repair", rc=0)
    assert len(out["repaired"]) == 1 and sha(p[0]) == big[0]["hash"]
    # limits ------------------------------------------------------------------
    damage(p[3], 2_000_000, bytes(3_000_000))                   # 3 MB burst > 2*S blocks (~1.3 MB)
    for k in range(3):                                          # only 12 KiB, but 3 blocks of ONE stripe
        damage(p[2], (k * S + 17) * 4096, bytes(4096))
    before = (sha(p[3]), sha(p[2]))
    out = run("verify", "--repo", repo, "--repair", rc=1)
    assert len(out["unrecoverable"]) == 2 and not out["repaired"] and not out["clean"], out
    assert (sha(p[3]), sha(p[2])) == before, "unrecoverable files must be left untouched"
    assert not [f for f in disk_files(o) if pg.TMP_PREFIX in f]
    assert len(journal(repo, "repair_failed")) == 2
    NOTES["unrecoverable_detail"] = [u["detail"] for u in out["unrecoverable"]]
    # the parity data itself is scrubbed and rebuilt from the (verified) file
    par = os.path.join(repo, "parity", big[1]["hash"][:2], big[1]["hash"] + ".par")
    damage(par, 1024 + 50_000, b"\xff" * 300)
    out = run("verify", "--repo", repo, rc=1)
    assert out["parity_damaged"] == [big[1]["relpath"]], out["parity_damaged"]
    out = run("verify", "--repo", repo, "--repair", rc=1)       # rc 1 because of the two unrecoverable files
    assert out["parity_rebuilt"] == [big[1]["relpath"]]
    assert pg.parity_selfcheck(par, big[1]["hash"]) == 0
    # parity refuses to "protect" an already corrupted file
    out = run("parity", "--repo", repo, "--force", rc=1)
    assert len(out["skipped_corrupt"]) == 2, out


def test_09b_erasure_code_unit():
    """exhaustive-ish check of the GF(256) code itself on small in-memory configurations."""
    rnd = random.Random(1)
    d = os.path.join(WORK, "t09b")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    cases = 0
    for prm in ({"block": 64, "data": 8, "parity": 2, "smax": 4}, {"block": 128, "data": 5, "parity": 3, "smax": 8}):
        for size in (1, 63, 64, 65, 700, 2048, 2049, 5000, 9999):
            data = os.urandom(size)
            h = hashlib.sha256(data).hexdigest()
            f, par, out = (os.path.join(d, x) for x in ("f", "f.par", "f.out"))
            write(f, data)
            pg.parity_create(f, par, h, size, prm)
            nb = -(-size // prm["block"])
            for _ in range(25):
                bad = rnd.sample(range(nb), min(nb, rnd.randrange(1, prm["parity"] + 1)))
                buf = bytearray(data)
                for b in bad:
                    o = b * prm["block"]
                    buf[o] ^= 0xFF
                write(f, bytes(buf))
                res = pg.parity_repair(f, par, out)
                assert res["status"] == "repaired" and open(out, "rb").read() == data, (prm, size, bad, res)
                cases += 1
            write(f, data)
    NOTES["erasure_unit_cases"] = cases


def test_10_journal_covers_every_action():
    repo, land = fresh("t10")
    env = {"PHOTOGREPO_ACTOR": "svc:test"}
    a, b = os.urandom(300000), os.urandom(200000)
    write(os.path.join(land, "A.jpg"), a, 1650000000)
    write(os.path.join(land, "B.jpg"), b, 1650000000)
    write(os.path.join(land, "A_copy.jpg"), a, 1650000000)
    ha, hb = hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest()
    run("ingest", "--repo", repo, "--landing", land, "--origin", "dropfolder", env=env)
    edit = write(os.path.join(WORK, "t10", "edit.jpg"), os.urandom(1000))
    hc = sha(edit)
    run("derive", "--repo", repo, "--file", edit, "--from", ha, env=env)
    run("parity", "--repo", repo, env=env)
    flip_bit(os.path.join(repo, "originals", "2022/04/A.jpg"), 1234)
    run("verify", "--repo", repo, env=env, rc=1)
    run("verify", "--repo", repo, "--repair", env=env)
    run("trash", "--repo", repo, hb, "--reason", "r", "--requested-by", "x", env=env)
    run("restore", "--repo", repo, hb, env=env)
    run("trash", "--repo", repo, hb, env=env)
    run("purge", "--repo", repo, "--now", pg.now_iso(time.time() + 100 * 86400), env=env)
    j = journal(repo)
    have = {(e["action"], e["hash"]) for e in j}
    need = [("init", None), ("ingest", ha), ("ingest", hb), ("duplicate", ha), ("derive", hc),
            ("parity_create", ha), ("verify_corrupt", ha), ("verify", None), ("repair", ha),
            ("trash", hb), ("restore", hb), ("purge", hb)]
    missing = [n for n in need if n not in have]
    assert not missing, "journal lacks %s" % missing
    for e in j:
        assert e["ts"] and e["actor"] and isinstance(json.loads(e["details"]), dict)
    assert {e["actor"] for e in j if e["action"] != "init"} == {"svc:test"}
    assert [e["id"] for e in j] == sorted(e["id"] for e in j)
    NOTES["journal_actions_seen"] = sorted({e["action"] for e in j})


TESTS = [
    ("1  ingest basic + idempotent re-run", test_01_ingest_basic_and_idempotent),
    ("2  exact duplicate, different name", test_02_exact_duplicate_different_name),
    ("3  name collision, different content", test_03_name_collision_different_content),
    ("4  interrupted ingest (5 crash points + SIGKILL)", test_04_interrupted_ingest),
    ("5  grouping RAW+JPEG+sidecar, group trash/restore", test_05_grouping_and_group_trash_restore),
    ("6  derive / lineage, not flagged as duplicates", test_06_derive_lineage_not_duplicates),
    ("7  trash->restore, trash->purge after deadline", test_07_trash_restore_purge),
    ("8  verify: bit flip, truncation, missing, unknown", test_08_verify_detects_damage),
    ("9  parity repair + unrecoverable limit", test_09_parity_repair_and_limits),
    ("9b erasure code unit check (random erasures)", test_09b_erasure_code_unit),
    ("10 journal has an entry for each action", test_10_journal_covers_every_action),
]


def main():
    os.makedirs(WORK, exist_ok=True)
    only = sys.argv[1:]
    results, t_all = [], time.time()
    t = time.time()
    corpus()
    print("corpus generated in %.1fs (Pillow/EXIF: %s, exiftool: %s)" % (time.time() - t, HAVE_PIL, bool(pg.EXIFTOOL)))
    for name, fn in TESTS:
        if only and not any(name.split()[0] == o for o in only):
            continue
        t = time.time()
        try:
            fn()
            status, err = "PASS", ""
        except Exception as e:  # noqa: BLE001
            status, err = "FAIL", "%s: %s" % (type(e).__name__, str(e)[:1500])
            traceback.print_exc()
        dt = round(time.time() - t, 2)
        print("%s  %-52s %6.2fs %s" % (status, name, dt, err.splitlines()[0][:200] if err else ""))
        results.append({"test": name, "status": status, "seconds": dt, "error": err})
    ok = sum(r["status"] == "PASS" for r in results)
    print("%d/%d passed in %.1fs" % (ok, len(results), time.time() - t_all))
    with open(os.path.join(WORK, "test_results.json"), "w") as f:
        json.dump({"results": results, "notes": NOTES, "pillow": HAVE_PIL, "exiftool": bool(pg.EXIFTOOL)}, f, indent=1)
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
