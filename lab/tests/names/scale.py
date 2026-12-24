#!/usr/bin/env python3
"""How long does a pass take with a large library?   sudo ./scale.py N      small files, master on local ext4 and seen through NFS"""
import os, resource, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H + "/../../names", H + "/../live"]
import names, swapview
n = int(sys.argv[1]); P = "/srv/pglab"; W = tempfile.mkdtemp(prefix="names-scale-", dir=P + "/local/ext4"); NAS = tempfile.mkdtemp(prefix="names-scale-", dir=P + "/nasdisk/ext4"); os.chmod(NAS, 0o755)
def tm(label, f): t = time.time(); r = f(); print("  %-62s %7.2f s" % (label, time.time() - t), flush=True); return r
def nm(i): return "%d/%02d/IMG_%06d.jpg" % (2000 + i % 25, 1 + i // 25 % 12, i)
try:
    for i in range(n): p = "%s/originals/%s" % (NAS, nm(i)); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write("photo %d" % i)
    print("%d files" % n)
    for lab, repo in (("local", NAS), ("NFS v4.2", P + "/nas/nfs4-ext4/" + os.path.basename(NAS))):
        w = "%s/%s" % (W, lab.split()[0]); os.makedirs(w); N = names.Names(repo, w + "/names.json", {"a": {"policy": "stable"}}); g = [0]; v = w + "/v"; os.makedirs(v)
        def cyc():
            g[0] += 1; k = g[0]; N.cycle({"a": "%s/u%d" % (w, k - 1) if k > 1 else None}, {"a": ("%s/n%d" % (w, k), "%s/u%d" % (w, k))})
        def mount(): os.makedirs("%s/w%d" % (w, g[0])); swapview.swap(v, "%s/n%d::%s/originals" % (w, g[0], NAS), "%s/u%d" % (w, g[0]), "%s/w%d" % (w, g[0]))
        print("master on " + lab); tm("first pass (hash everything, build the names layer)", cyc); tm("mount", mount)
        tm("list and stat the whole view", lambda: subprocess.run("find %s -type f -printf '%%s\\n' | wc -l" % v, shell=True, check=True, stdout=subprocess.DEVNULL))
        os.rename("%s/%s" % (v, nm(5)), v + "/2005/renamed.jpg"); a = "%s/originals/%s" % (repo, nm(7)); os.rename(a, a + ".new.jpg")
        tm("pass after one rename in the app and one in the master", cyc); tm("swap", mount); assert os.path.exists(v + "/2005/renamed.jpg") and open("%s/%s" % (v, nm(7))).read() == "photo 7" and not os.path.exists("%s/originals/2005/renamed.jpg" % NAS); os.rename(a + ".new.jpg", a)
        print("  names layer on disk: %s, state file %.0f MB" % (subprocess.run(["du", "-sh", "%s/n%d" % (w, g[0])], stdout=subprocess.PIPE, text=True).stdout.split()[0], os.path.getsize(w + "/names.json") / 1e6)); subprocess.run(["umount", v])
    print("peak memory of the process: %.0f MB" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024))
finally: subprocess.run("umount %s/*/v 2>/dev/null" % W, shell=True); shutil.rmtree(W); shutil.rmtree(NAS)
