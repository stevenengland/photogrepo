#!/usr/bin/env python3
"""Kill `apply` before every single change it makes, run it again, compare with an undisturbed run.

    sudo python3 test_interrupt.py [name-filter]          RECONCILE=... tests another version

Per kill point: nothing may be lost, and after running apply again the master must hold the same files,
the trash the same versions (one may be there twice, as name.2 if both runs fell into one second) and the write layers the same entries.
"""
import json, os, re, shutil, subprocess, sys
import test_conflicts as t

KILLER = os.path.join(t.HERE, "killer.py")
# name -> (per app actions, extra arguments)
CASES = {
    "trash":                  ({"a": "rm p/one.jpg p/two.jpg"}, []),
    "trash-directory":        ({"a": "rm -r d"}, []),
    "ingest":                 ({"a": "w p/new.jpg n1; w p/new2.jpg n2"}, []),
    "ingest-new-directory":   ({"a": "mkdir n; w n/1.jpg n1; w n/2.jpg n2"}, []),
    "ingest-renamed-new-directory": ({"a": "mkdir t; w t/1.jpg n1; w t/2.jpg n2; mv t n", "b": "mkdir t; w t/3.jpg n3; mv t n"}, []),
    "same-new-directory-in-two-apps": ({"a": "mkdir n; w n/1.jpg n1", "b": "mkdir n; w n/2.jpg n2"}, []),
    "recreated-directory":    ({"a": "rm -r d; mkdir d; w d/fresh.jpg f1; w d/fresh2.jpg f2", "b": "w d/other.jpg o"}, []),
    "deleted-directory-other-app-adds": ({"b": "rm -r d", "a": "w d/other.jpg o"}, []),
    "rename":                 ({"a": "mv p/one.jpg p/new.jpg; mv p/two.jpg keep/two.jpg"}, []),
    "rename-dir":             ({"a": "cp -a d d-new; rm -r d"}, []),
    "rename-dir-changed":     ({"a": "cp -a d d-new; rm -r d; rm d-new/2.jpg; w d-new/1.jpg c1; w d-new/9.jpg n9"}, []),
    "rename-into-recreated-directory": ({"a": "rm -r d; mkdir d; mv p/one.jpg d/one.jpg"}, []),
    "rename-dir-other-app-changed": ({"a": "cp -a d d-new; rm -r d", "b": "w d/1.jpg c1; w d/2.jpg.xmp side"}, []),
    "conflict-delete-modify": ({"a": "rm p/one.jpg", "b": "w p/one.jpg c1"}, ["--on-conflict", "delete"]),
    "conflict-delete-modify-other-order": ({"b": "rm p/one.jpg", "a": "w p/one.jpg c1"}, ["--on-conflict", "delete"]),
    "conflict-delete-rename": ({"a": "rm p/one.jpg", "b": "mv p/one.jpg p/new.jpg"}, ["--on-conflict", "delete"]),
    "conflict-delete-rename-dir": ({"a": "rm d/1.jpg", "b": "cp -a d d-new; rm -r d"}, ["--on-conflict", "delete"]),
    "conflict-keep-rename-dir": ({"a": "rm d/1.jpg", "b": "cp -a d d-new; rm -r d"}, ["--on-conflict", "keep"]),
    "conflict-keep-modify":   ({"a": "rm p/one.jpg", "b": "w p/one.jpg c1"}, ["--on-conflict", "keep"]),
    "own-library":            ({}, []),
}


def outcome(l):
    repo = {f: h for f, h in t.tree(l.repo, skip=("state",)).items() if not isinstance(h, list)}
    names = sorted(set((re.sub(r"\.\d+$", "", f.split("/", 2)[2]), h) for f, h in repo.items() if f.startswith("trash/") and not f.endswith(".pg-tmp")))
    return {"originals": {f: h for f, h in repo.items() if f.startswith("originals/")}, "trash": names,
            "derived+meta": {f: h for f, h in repo.items() if f.split("/")[0] in ("derived", "meta")},
            "write layers": {a: {f: h for f, h in t.tree(l.upper(a)).items() if h != ["dir"]} for a in l.apps}}


def run(name):
    acts, extra = CASES[name]; l = t.Lab("interrupt/" + name)
    if name == "own-library":
        land = l.dir + "/landing"; os.makedirs(land); l.landing = ["--landing", "a=" + land]
        open(land + "/old.jpg", "w").write("old upload"); l.apply(); os.unlink(land + "/old.jpg")
        for n in "12": open(land + "/up%s.jpg" % n, "w").write("upload " + n); l.must_survive["up" + n] = t.sha(b"upload " + n.encode())
        l.must_survive["old"] = t.sha(b"old upload")
    for app, script in acts.items(): l.act(app, script)
    saved = l.dir + ".saved"; subprocess.run(["cp", "-a", l.dir, saved], check=True)
    def reset(): shutil.rmtree(l.dir); subprocess.run(["cp", "-a", saved, l.dir], check=True)
    args = [sys.executable, KILLER, "0", t.TOOL, "apply", "--repo", l.repo] + [x for a in l.apps for x in ("--upper", "%s=%s" % (a, l.upper(a)))] + l.landing + extra
    try:
        r = subprocess.run(args, capture_output=True, text=True); steps = int(r.stderr.split("steps ")[1]); l.apply(*extra); want = outcome(l)
        bad = {}
        for n in range(1, steps + 1):
            reset(); args[2] = str(n)
            if subprocess.run(args, capture_output=True).returncode != 9: bad[n] = "did not die"; continue
            again = [subprocess.run([sys.executable] + args[3:], capture_output=True, text=True) for _ in (1, 2)]
            if any(x.returncode for x in again): bad[n] = "apply fails afterwards: " + again[0].stderr.strip().splitlines()[-1]; continue
            have = set(h for h in t.tree(l.dir).values() if not isinstance(h, list)); got = outcome(l)
            lost = [k for k, h in l.must_survive.items() if h not in have]
            diff = {k: (sorted(set(got[k]) ^ set(want[k])) or "content") if k != "write layers" else got[k] for k in want if got[k] != want[k]}
            left = [f for f in t.tree(l.repo + "/originals") if f.endswith(".pg-tmp")]
            seen = {a: sorted(x for x in l.run("expect", apps=[a]).split("\n") if x) == l.seen(a) for a in l.apps}
            if lost or diff or left or not all(seen.values()): bad[n] = {"lost": lost, "differs": diff, "temp files": left, "views": seen}
        l.check("%d kill points, each ends like an undisturbed run" % steps, not bad, "%d bad: %s" % (len(bad), json.dumps(bad)[:900]))
        l.lost = [n for n, b in bad.items() if isinstance(b, dict) and b["lost"]]
        l.check("nothing lost at any kill point", not l.lost, l.lost)
    finally:
        shutil.rmtree(saved, ignore_errors=True); l.done()


if __name__ == "__main__":
    for name in CASES:
        if (sys.argv[1] if len(sys.argv) > 1 else "") in name:
            try: run(name)
            except Exception as e: t.results.append(False); print("FAIL  interrupt/%s %s: %s" % (name, type(e).__name__, str(e)[:800]))
    print("SUMMARY %d checks, %d failed" % (len(t.results), t.results.count(False))); sys.exit(1 if False in t.results else 0)
