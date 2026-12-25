#!/usr/bin/env python3
"""rclone write mount (--vfs-cache-mode off): one process lists and stats the tree again and again, another one creates and removes
directories. Does the mount keep answering?   sudo ./p6b_rw_hang.py DIR_CACHE_TIME [seconds] [extra rclone options]"""
import os, shutil, subprocess, sys, time
P = "/srv/pglab"; DC = sys.argv[1]; SEC = int(sys.argv[2]) if len(sys.argv) > 2 else 40; X = sys.argv[3:]; N = "live-hang-" + DC.replace(".", ""); T = P + "/nasdisk/ext4/" + N; M = "/mnt/pglab/" + N; S = "/run/%s.sock" % N
shutil.rmtree(T, ignore_errors=True)
for i in range(30): os.makedirs("%s/o/d%d/x" % (T, i)); [open("%s/o/d%d/x/f%d.jpg" % (T, i, k), "w").write("x" * 500) for k in range(12)]
u = subprocess.run(". %s/../../setup/lab.env; echo $SMB_USER" % os.path.dirname(os.path.abspath(__file__)), shell=True, capture_output=True, text=True).stdout.strip(); subprocess.run(["chown", "-R", u + ":", T]); os.makedirs(M, exist_ok=True)
r = subprocess.Popen(["rclone", "mount", "pgnas:" + T, M, "--config=/etc/pglab/rclone.conf", "--allow-other", "--default-permissions", "--vfs-cache-mode", "off", "--dir-cache-time", DC, "--contimeout", "5s", "--timeout", "10s", "--low-level-retries", "2", "--rc", "--rc-addr", "unix://" + S, "--rc-no-auth"] + X, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while not os.path.ismount(M): time.sleep(.1)
walk = "import os,time\nwhile True:\n  n=0\n  for d,_,f in os.walk('%s/o'):\n    for x in f:\n      try: os.stat(d+'/'+x); n+=1\n      except OSError: pass\n  open('%s/scratch/%s.w','w').write(str(time.time()))" % (M, P, N)
chg = "import os,shutil,time\ni=0\nwhile True:\n  i+=1; q='%s/o/n%%d'%%i; os.makedirs(q+'/x'); [open(q+'/x/f%%d.jpg'%%k,'w').write('y'*500) for k in range(5)]; shutil.rmtree(q); open('%s/scratch/%s.c','w').write(str(time.time()))" % (M, P, N)
ps = [subprocess.Popen([sys.executable, "-c", c], stderr=subprocess.DEVNULL) for c in (walk, chg)]; t = time.time(); age = lambda k: time.time() - max(t, os.path.getmtime("%s/scratch/%s.%s" % (P, N, k)) if os.path.exists("%s/scratch/%s.%s" % (P, N, k)) else 0); hang = None
while time.time() - t < SEC:
    time.sleep(1)
    if min(age("w"), age("c")) > 12: hang = time.time() - t - min(age("w"), age("c")); break
cpu = subprocess.run(["top", "-b", "-n1", "-d1", "-p", str(r.pid)], capture_output=True, text=True).stdout.strip().split("\n")[-1].split()[8]
print("--dir-cache-time %-5s %s: %s" % (DC, " ".join(X), "HANGS after %.0f s, nobody gets an answer for 12 s, rclone uses %s %% CPU" % (hang, cpu) if hang is not None else "answers all the time (%d s), last round trip %.1f s and %.1f s ago" % (SEC, age("w"), age("c"))))
if hang is not None:
    g = subprocess.run(["curl", "-s", "-m", "10", "--unix-socket", S, "http://localhost/debug/pprof/goroutine?debug=2"], capture_output=True, text=True).stdout
    for b in g.split("\n\n"):
        if ("running" in b.split("\n")[0] or "runnable" in b.split("\n")[0]) and "vfs" in b: print("   busy: " + " < ".join(l.split("(0x")[0].split("/")[-1] for l in b.split("\n")[1:] if not l.startswith("\t"))[:420]); break
r.kill(); [p.kill() for p in ps]; subprocess.run(["umount", "-l", M]); time.sleep(.5); shutil.rmtree(T); os.rmdir(M); [os.path.exists(f) and os.unlink(f) for f in ("%s/scratch/%s.w" % (P, N), "%s/scratch/%s.c" % (P, N), S)]
