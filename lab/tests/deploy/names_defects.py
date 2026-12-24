#!/usr/bin/env python3
"""Defects a review of names.py expected, tried without any mount (write layers built by hand).   sudo ./names_defects.py"""
import os, stat, sys, tempfile, traceback
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/../../names"); import names
def put(p, t): os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(t)
class T:
    def __init__(s):
        s.d = tempfile.mkdtemp(dir="/srv/pglab/scratch", prefix="nd."); s.n = 0; s.o = s.d + "/r/originals/"; [put(s.o + "%s.jpg" % x, "photo " + x) for x in "abc"]; s.go()
    def up(s, a): return "%s/%s-u%d" % (s.d, a, s.n)
    def go(s):
        old = {a: s.up(a) if s.n else None for a in "xy"}; s.n += 1
        N = names.Names(s.d + "/r", s.d + "/s.json", {"x": {"policy": "stable"}, "y": {"policy": "follow"}})
        r = N.cycle(old, {a: ("%s/%s-n%d" % (s.d, a, s.n), s.up(a)) for a in "xy"}); s.N = N; return {k: v for k, v in r.items() if v}
    def wh(s, a, p): os.mknod(s.up(a) + "/" + p, stat.S_IFCHR, 0)
    def see(s, a): return {p: open(s.o + m).read() for p, (m, i) in sorted(names.read_layer("%s/%s-n%d" % (s.d, a, s.n)).items())}
def case(t, f):
    print("==", t)
    try: f(T())
    except Exception as e: print("   FAILS: " + traceback.format_exception_only(e)[-1].strip())
def reused(t):
    os.rename(t.o + "a.jpg", t.o + "z.jpg"); put(t.o + "a.jpg", "ANOTHER PICTURE"); os.utime(t.o + "a.jpg", (1, 1)); t.go(); print("   stable app now sees:", t.see("x"))
def held(t):
    put(t.up("y") + "/a.jpg", "edited by y"); t.go(); t.wh("x", "a.jpg"); print("   pass:", t.go()); os.unlink(t.up("x") + "/a.jpg"); put(t.up("x") + "/a.jpg", "new file of x"); print("   pass:", t.go())
def part(t): put(t.up("x") + "/up.jpg.part", "upload"); t.go(); p = t.up("x"); put(p + "/up.jpg", "upload"); t.wh("x", "up.jpg.part"); t.go(); print("   master:", sorted(os.listdir(t.o)))
def trash(t): t.wh("x", "a.jpg"); t.go(); put(t.o + "a.jpg", "second a"); t.go(); t.N.st["cycle"] = 1; t.N.save(); t.wh("x", "a (2).jpg") if "a (2).jpg" in t.see("x") else t.wh("x", "a.jpg"); r = t.go(); print("   pass:", r, " in the trash:", [open(os.path.join(d, f)).read() for d, _, fs in os.walk(t.d + "/r/trash") for f in fs], "(two were deleted)")
case("8  a.jpg renamed to z.jpg in the master, another picture saved as a.jpg, then one pass", reused); case("9  open conflict, then the app that deleted saves a file under that name", held); case("6  upload as .part, taken in, then renamed", part); case("10 pass counter goes back, same path trashed again", trash)
