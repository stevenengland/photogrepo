#!/usr/bin/env python3
"""The master is reorganised by another client while the live pass lists it: is every listing one that really existed?  sudo ./p4g_listing_race.py"""
import sys, os, shutil, subprocess, time; sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import live
D = "/srv/pglab/nasdisk/ext4/live-list"; RW = "/srv/pglab/nas/nfs4-ext4/live-list"; shutil.rmtree(D, ignore_errors=True)
for i in range(40): os.makedirs("%s/originals/d%02d" % (D, i)); [open("%s/originals/d%02d/f%d.jpg" % (D, i, k), "w").write("%d-%d" % (i, k)) for k in range(10)]
c = subprocess.Popen([sys.executable, "-c", "import os,random,time\nos.chdir('%s/originals'); n=0\nwhile True:\n  n+=1; a=random.choice(os.listdir('.')); os.rename(a, a[:3]+'-%%d'%%n); time.sleep(random.random()*.3)" % RW])
def old(l):
    out = {}
    for d, _, fs in os.walk(l.orig):
        for n in fs: p = os.path.join(d, n); out[p] = l.hsh(p)
    return out
l = live.Live(RW, {}); r = {"before": [0, 0, 0], "now": [0, 0, 0]}
for name, f, sec in (("before", lambda: old(l), 15), ("now", l.master, 15)):
    t = time.time()
    while time.time() - t < sec:
        r[name][0] += 1
        try: x = f(); r[name][1] += len(x) != 400 or len(set(x.values())) != 400
        except OSError: r[name][2] += 1
    print("%-7s %d listings of 400 files, incomplete or double without an error: %d, stopped with an error: %d" % (name, *r[name]))
c.kill(); c.wait(); shutil.rmtree(D)
