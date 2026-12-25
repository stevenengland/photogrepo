#!/usr/bin/env python3
"""First run of reconciler/cycle.sh with both real apps, on a COPY of master and write layers. cycle.sh itself is unchanged: it runs from a
scratch copy of lab/ whose .env files and PGLAB point to the copies.   sudo ./p5_cycle.py prepare|run|mvdir|clean     (daemon.py stopped)"""
from p3_live import *
C = "live-cyc"; B = P + "/scratch/cyc"; LAB = B + "/lab"; CD = P + "/nasdisk/ext4/" + C; CU = P + "/local/ext4/" + C; MA = P + "/nas/nfs4-ext4/%s/originals/" % C
VOL = "docker volume rm pg-immich_view pg-photoprism_view"
def ccompose(a, c): return sh("cd %s/apps/%s && docker compose -f compose.yml --env-file .env %s" % (LAB, a, c), ok=False)
def prepare():
    for a in CT: compose(a, "down -t 30")
    sh(VOL, ok=False); [shutil.rmtree(d, ignore_errors=True) for d in (B, CD, CU)]; os.makedirs(B + "/scratch"); os.makedirs(B + "/local"); os.makedirs(CU + "/views")
    sh("cp -a %s/../.. %s; cp -a %s %s; rm -rf %s/state %s/trash %s/meta %s/derived; mkdir -p %s/state" % (H, LAB, DISK, CD, CD, CD, CD, CD, CD))
    os.symlink(P + "/nas", B + "/nas"); os.symlink(P + "/apps", B + "/apps"); os.symlink(CU, B + "/local/ext4"); shutil.copy(P + "/scratch/immich-lib.id", B + "/scratch/")
    for a in CT:
        os.makedirs("%s/views/%s/work" % (CU, a)); sh("cp -a %s %s/views/%s/upper" % (ups(gen())[a], CU, a)); e = "%s/apps/%s/.env" % (LAB, a); t = open(e).read()
        t = t.replace(P + "/nas/nfs4ro-ext4/master/", P + "/nas/nfs4ro-ext4/%s/" % C).replace(P + "/local/ext4/views/", CU + "/views/"); open(e, "w").write(t)
    p = CU + "/views/immich/upper/2025/06/PORTRAIT_05_3.jpg"; os.path.lexists(p) and os.unlink(p)     # conflict of the live ledger from p4b; the reconciler keeps no such ledger, so it is decided here ("keep")
    print("copies: %s files in the master" % sh("cd %s/originals && find . -type f | wc -l" % CD))
def cycle(label, **env):
    print("\n### cycle.sh: " + label, flush=True); e = dict(os.environ, PGLAB=B, REPO_RW=P + "/nas/nfs4-ext4/" + C, **env); t = time.time()
    r = subprocess.run(["flock", P + "/scratch/caches.lock", LAB + "/reconciler/cycle.sh"], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); out = re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)
    for l in out.split("\n"): print("  " + (l if len(l) < 700 else l[:700] + " ..."))
    print("  rc=%d, %.0f s" % (r.returncode, time.time() - t), flush=True)
    for a in CT: # the listing again, from inside the running app
        d = sh("docker exec %s sh -c 'cd %s && find . -type f' | sed 's#^\\./##' | LC_ALL=C sort > %s/in; LC_ALL=C sort %s/scratch/expect-%s.txt | diff %s/in - | head" % (CT[a], "/mnt/view" if a == "immich" else "/photoprism/originals", B, B, a, B), ok=False)
        print("  %s, listing inside the running app against the expected one: %s" % (a, d or "identical"))
    im_wait()
def run():
    cycle("nothing changed, apps come up on the copies")
    ph = {n: newjpg("CY_%s.jpg" % n, "2026:05:%02d 10:00:00" % i) for i, n in enumerate(("madd", "imup", "ppup", "mrep"), 1)}; pw = pp.password(); W = "http://127.0.0.1:2342/originals/"; dav = lambda a: sh("curl -sS -o /dev/null -w '%%{http_code}' -u 'admin:%s' %s" % (pw, a))
    T = dict(m_add="2026/05/CY_madd.jpg", m_delete="2025/06/PORTRAIT_01_1.jpg", m_rename=("2025/06/PORTRAIT_01_2-new.jpg", "2025/06/PORTRAIT_01_2-again.jpg"), m_replace="2025/06/PORTRAIT_03_2.jpg", m_rendir=("2024/05-trip/IMG_0212.jpg", "2024/05-journey/IMG_0212.jpg"),
        i_delete="2025/06/PORTRAIT_03_3.jpg", i_rate="2025/06/PORTRAIT_05_1.jpg", p_move=("2025/06/PORTRAIT_03_4.jpg", "2025/06/PORTRAIT_03_4-pp.jpg"), p_upload="2026/05/CY_ppup.jpg", p_delete="2025/06/PORTRAIT_05_6.jpg", p_mvdir=("2023/12/IMG_0181.jpg", "2023/12-mv/IMG_0181.jpg"), conflict="2023/07/IMG_0140.jpg")
    b = {k: [(p, im_state(p), pp_state(p)) for p in ([v] if isinstance(v, str) else v)] for k, v in T.items()}
    uid = lambda p: re.search(r"uid=(\S+)", pp_state(p)).group(1)
    os.makedirs(MA + "2026/05", exist_ok=True); shutil.copyfile(ph["madd"], MA + T["m_add"]); os.unlink(MA + T["m_delete"]); os.rename(MA + T["m_rename"][0], MA + T["m_rename"][1]); shutil.copyfile(ph["mrep"], MA + T["m_replace"] + ".t"); os.rename(MA + T["m_replace"] + ".t", MA + T["m_replace"]); os.rename(MA + "2024/05-trip", MA + "2024/05-journey")
    s, r = immich.call("DELETE", "/assets", dict(ids=[im(T["i_delete"])["id"]], force=True)); assert s == 204; immich.call("PUT", "/assets/" + im(T["i_rate"])["id"], dict(rating=2, description="cycle")); s, r = immich.upload(ph["imup"]); assert s in (200, 201)
    print("\nPhotoPrism by WebDAV: move %s, upload %s" % (dav("-X MOVE -H 'Destination: %s%s' %s%s" % (W, T["p_move"][1], W, T["p_move"][0])), (dav("-X MKCOL %s2026/05" % W), dav("-T %s %s%s" % (ph["ppup"], W, T["p_upload"])))[1]))
    u = uid(T["p_delete"]); pp.call("POST", "/api/v1/batch/photos/archive", dict(photos=[u])); s, r = pp.call("POST", "/api/v1/batch/photos/delete", dict(photos=[u])); assert s == 200, r
    print("mv of a master directory inside PhotoPrism's view: %s" % (sh("docker exec pg_photoprism mv /photoprism/originals/2023/12 /photoprism/originals/2023/12-mv", ok=False) or "ok (copy and delete, the kernel refuses the rename)")); time.sleep(3); im_wait()
    cycle("changes in the master and in both apps")
    for k, x in b.items():
        print("\n%s" % k)
        for p, i, q in x: print("  %s\n    Immich     before %s\n               after  %s\n    PhotoPrism before %s\n               after  %s\n    master: %s" % (p, i, im_state(p), q, pp_state(p), "yes" if os.path.exists(MA + p) else "no"))
    print("\nImmich's upload in the master: %s" % sh("cd %s && find . -newer %s -path '*eingang*' -type f; true" % (MA, ph["imup"]))); print("trash/: %s" % sh("cd %s && find trash -type f 2>/dev/null | sort | tr '\\n' ' '" % CD))
    print("open conflicts: %s" % sh("PGLAB=%s REPO_RW=%s/nas/nfs4-ext4/%s %s/reconciler/cycle.sh conflicts" % (B, P, C, LAB), ok=False)[:600])
    cycle("again, nothing changed since")
def mvdir():
    """a program inside PhotoPrism's container renames a master directory; later the master renames a photo that has an Immich sidecar"""
    d, e = "2023/06", "2023/06-mv"; fs = sorted(os.listdir(MA + d)); p, q = "%s/%s" % (d, fs[0]), "%s/%s" % (e, fs[0]); immich.call("PUT", "/assets/" + im(p)["id"], dict(description="before mv", rating=5, isFavorite=True)); x, y = "2025/06/PORTRAIT_01_4.jpg", "2025/06/PORTRAIT_01_4-cyc.jpg"; time.sleep(3); im_wait()
    print("\n%d files in %s; %s\n  Immich %s\n  PhotoPrism %s\nsecond photo %s\n  Immich %s" % (len(fs), d, p, im_state(p), pp_state(p), x, im_state(x)))
    print("mv inside PhotoPrism's view: %s" % (sh("docker exec pg_photoprism mv /photoprism/originals/%s /photoprism/originals/%s" % (d, e), ok=False) or "ok")); os.rename(MA + x, MA + y)
    cycle("directory renamed inside an app's view, photo with an Immich sidecar renamed in the master")
    print("master: %s exists: %s, %s: %d files\n  Immich %s\n  PhotoPrism %s\nsecond photo, now %s\n  Immich %s\n  sidecar at the old name in the write layer: %s, at the new name: %s" % (d, os.path.exists(MA + d), e, len(os.listdir(MA + e)), im_state(q), pp_state(q), y, im_state(y), *[os.path.exists("%s/views/immich/upper/%s.xmp" % (CU, z)) for z in (x, y)]))
def clean():
    for a in CT: ccompose(a, "down -t 30")
    sh(VOL, ok=False); [shutil.rmtree(d, ignore_errors=True) for d in (B, CD, CU)]; print("scratch lab removed")
if __name__ == "__main__": dict(prepare=prepare, run=run, mvdir=mvdir, clean=clean)[sys.argv[1]]()
