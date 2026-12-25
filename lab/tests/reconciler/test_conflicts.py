#!/usr/bin/env python3
"""Tests of the conflict rules in lab/reconciler/reconcile.py. Needs root (real overlay mounts).

    sudo python3 test_conflicts.py [name-filter]
    RECONCILE=/path/to/other/reconcile.py  test another version

Every case builds a throwaway master and one write layer per app, changes files through a mounted
view, unmounts, runs reconcile.py, and then checks for every case:
  kept     each original and each version an app wrote still exists somewhere in the repo (by content)
  view     each view, mounted again, shows exactly the listing `reconcile.py expect` prints
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.environ.get("RECONCILE", os.path.join(HERE, "../../reconciler/reconcile.py"))
SAFE = "xino=off,index=off,metacopy=off,redirect_dir=nofollow"
results = []


def sha(b): return hashlib.sha256(b).hexdigest()


def tree(root, skip=()):
    """path -> content hash, or the kind of entry; includes overlay markers."""
    out = {}
    for d, dirs, files in os.walk(root):
        rel = os.path.relpath(d, root)
        if rel.split("/")[0] in skip: continue
        out[rel] = ["dir"] + [x for x in os.listxattr(d) if x.endswith(".opaque")]
        for n in files + [x for x in dirs if not os.path.isdir(os.path.join(d, x))]:
            p = os.path.join(d, n)
            out[os.path.normpath(os.path.join(rel, n))] = sha(open(p, "rb").read()) if os.path.isfile(p) else "whiteout"
    return out


class Lab:
    def __init__(self, name, apps=("a", "b"), opts=SAFE):
        self.name, self.apps, self.opts = name, apps, opts
        self.dir = tempfile.mkdtemp(prefix="pg-conflict-", dir="/var/tmp")
        self.repo = self.dir + "/repo"; self.view = self.dir + "/view"; os.makedirs(self.view)
        self.must_survive = {}
        for a in apps:
            os.makedirs("%s/%s/upper" % (self.dir, a)); os.makedirs("%s/%s/work" % (self.dir, a))
        for f in ("p/one.jpg", "p/two.jpg", "p/three.jpg", "d/1.jpg", "d/2.jpg", "d/sub/3.jpg", "keep/k.jpg"):
            self.master(f, "original " + f)
        self.landing = []
        self.run("plan")                                 # lets the tool create the empty repo directories

    def master(self, rel, text):
        p = self.repo + "/originals/" + rel; os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write(text); self.must_survive[rel] = sha(text.encode())

    def upper(self, app): return "%s/%s/upper" % (self.dir, app)

    def mount(self, app):
        subprocess.run(["mount", "-t", "overlay", "overlay", "-o", "lowerdir=%s/originals,upperdir=%s,workdir=%s/%s/work,%s"
                        % (self.repo, self.upper(app), self.dir, app, self.opts), self.view], check=True)

    def act(self, app, script):
        """Shell commands of the app inside its view; `w FILE TEXT` writes a version that must survive."""
        self.mount(app)
        try:
            subprocess.run(["bash", "-ec", 'w() { printf "%s" "$2" > "$1"; }; ' + script], cwd=self.view, check=True)
        finally:
            subprocess.run(["umount", self.view], check=True)
        for line in script.replace(";", "\n").splitlines():
            if line.strip().startswith("w "):
                _, f, text = line.strip().split(None, 2); self.must_survive[app + ":" + f + ":" + text] = sha(text.strip("'\"").encode())

    def run(self, cmd, *extra, apps=None, rc=0):
        args = [sys.executable, TOOL, cmd, "--repo", self.repo]
        for a in apps or self.apps: args += ["--upper", "%s=%s" % (a, self.upper(a))]
        r = subprocess.run(args + self.landing + list(extra), capture_output=True, text=True)
        if r.returncode != rc:
            raise AssertionError("%s: rc=%d instead of %d\n%s%s" % (cmd, r.returncode, rc, r.stdout[-1500:], r.stderr[-1500:]))
        return r.stdout

    def apply(self, *extra, **kw): return json.loads(self.run("apply", *extra, **kw))

    def state_of(self, path):
        out = self.run("conflicts")
        return [l.split("[state ")[1].rstrip("]") for l in out.splitlines() if l.startswith(path + " ")][0]

    def decide(self, path, take, state=None, rc=0):
        return self.run("decide", "--path", path, "--state", state or self.state_of(path), "--take", take, rc=rc)

    def journal(self): return [json.loads(l) for l in open(self.repo + "/state/journal.jsonl")]

    def snapshot(self): return tree(self.repo, skip=("state",)), {a: tree(self.upper(a)) for a in self.apps}

    def has(self, rel): return os.path.exists(self.repo + "/originals/" + rel)

    def trash(self):
        return sorted(f.split("/", 2)[2] for f, h in tree(self.repo).items() if f.startswith("trash/") and not isinstance(h, list))

    def seen(self, app):
        self.mount(app)
        try:
            return sorted(f for f, h in tree(self.view).items() if not isinstance(h, list))
        finally:
            subprocess.run(["umount", self.view], check=True)

    def check(self, what, ok, detail=""):
        results.append(bool(ok)); print("%s  %-46s %s%s" % ("PASS" if ok else "FAIL", self.name, what, "" if ok else "   " + str(detail)))

    def standard(self, step):
        have = set(h for h in tree(self.repo).values() if not isinstance(h, list))
        lost = [k for k, h in self.must_survive.items() if h not in have and not (h in set(x for a in self.apps for x in tree(self.upper(a)).values() if not isinstance(x, list)) and step != "settled")]
        self.check(step + ": every original and version still exists" + ("" if step == "settled" else " (repo or write layer)"), not lost, lost)
        for a in self.apps:
            want = self.run("expect", apps=[a]).split("\n")
            want = sorted(x for x in want if x); got = self.seen(a)
            self.check(step + ": view of %s as expected (%d files)" % (a, len(got)), want == got, set(want) ^ set(got))

    def nothing_more(self, *extra):
        before = self.snapshot(); self.apply(*extra); self.check("second run changes nothing", self.snapshot() == before)

    def done(self): shutil.rmtree(self.dir)


CASES = []
def case(f): CASES.append(f); return f


# ---- scenario -> (deleting app's action, other app's action, conflict path, paths deleted without conflict,
#                   file that must be in the master after keep, changed name in the trash after delete)
SCENARIOS = {
    "delete-vs-modify": ("rm p/one.jpg", "w p/one.jpg changed", "p/one.jpg", [], "p/one.jpg", "p/one.changed-by-%s.jpg"),
    "delete-vs-rename": ("rm p/one.jpg", "mv p/one.jpg p/new.jpg", "p/one.jpg", [], "p/new.jpg", None),
    "dir-delete-vs-modify": ("rm -r d", "w d/1.jpg changed; w d/added.jpg added", "d/1.jpg", ["d/2.jpg", "d/sub/3.jpg"], "d/1.jpg", "d/1.changed-by-%s.jpg"),
    "opaque-vs-modify": ("rm -r d; mkdir d; w d/fresh.jpg fresh; w d/fresh.jpg.xmp sidecar", "w d/1.jpg changed", "d/1.jpg", ["d/2.jpg", "d/sub/3.jpg"], "d/1.jpg", "d/1.changed-by-%s.jpg"),
}


def scenario(name, how, take, order, opts=SAFE):
    a, b = order                                         # a deletes, b changes; dict order decides who is applied first
    l = Lab("%s/%s/%s%s" % (name, how, "del-first" if a < b else "chg-first", "/userxattr" if opts != SAFE else ""), apps=tuple(sorted(order)), opts=opts)
    da, db, path, others, kept, changed = SCENARIOS[name]
    l.act(a, da); l.act(b, db); l.act(b, "rm keep/k.jpg")            # one unrelated delete that always goes through
    before = l.snapshot()
    extra = []
    if how == "policy" and take: extra = ["--on-conflict", take]
    if how == "decided": l.decide(path, take)
    r = l.apply(*extra)
    l.check("unrelated delete carried out", not l.has("keep/k.jpg"))
    if take is None:
        l.check("conflict reported and skipped", r["plan"]["conflicts"][0]["path"] == path and any(s[3] == "conflict" for s in r["result"]["skipped"]))
        l.check("originals of the conflict untouched", all(l.has(p) for p in [path] + others))
        now = l.snapshot()[1]
        l.check("deleting app's write layer untouched", now[a] == before[1][a], (before[1][a], now[a]))
        l.check("changed version still in the write layer", any(p.startswith(path.split("/")[0]) and now[b].get(p) == h for p, h in before[1][b].items() if h != "whiteout" and not isinstance(h, list)))
        l.standard("open")
    else:
        t = l.trash()
        l.check("other files of the directory in the trash", all(p in t and not l.has(p) for p in others), t) if others else None
        if take == "keep":
            l.check("file stays in the master as " + kept, l.has(kept))
            l.check("deleting app sees it again", kept in l.seen(a))
            l.check("original not in the trash", path not in t, t)
        else:
            l.check("gone from master and both views", not l.has(kept) and not l.has(path) and not {path, kept} & (set(l.seen(a)) | set(l.seen(b))))
            l.check("original in the trash", path in t, t)
            if changed: l.check("changed version in the trash beside it", changed % b in t, t)
        by = [j for j in l.journal() if j.get("conflict") == take]
        l.check("journal names the cause (%s)" % (by[0]["by"][:11] if by else "-"), by and all(j["by"].startswith("policy" if how == "policy" else "decision of") for j in by))
        l.standard("settled")
    l.nothing_more(*extra)
    if how == "decided": l.check("decision used up", not json.load(open(l.repo + "/state/decisions.json")))
    l.done()


for _n, _s in SCENARIOS.items():
    if not _s: continue
    for _o in (("a", "b"), ("b", "a")):
        for _h, _t in (("policy", None), ("policy", "keep"), ("policy", "delete"), ("decided", "keep"), ("decided", "delete")):
            def _f(n=_n, h=_h, t=_t, o=_o): scenario(n, h, t, o)
            _f.__name__ = "%s-%s-%s-%s" % (_n, _h, _t or "manual", _o[0]); CASES.append(_f)
for _t in (None, "keep", "delete"):
    def _f(t=_t): scenario("opaque-vs-modify", "policy", t, ("a", "b"), SAFE + ",userxattr")
    _f.__name__ = "opaque-userxattr-%s" % (_t or "manual"); CASES.append(_f)


@case
def outdated_decision():
    l = Lab("outdated-decision"); l.act("a", "rm p/one.jpg"); l.act("b", "w p/one.jpg v1")
    old = l.state_of("p/one.jpg"); l.decide("p/one.jpg", "delete")
    l.act("b", "w p/one.jpg v2-longer")
    del l.must_survive["b:p/one.jpg:v1"]                 # overwritten by the app itself, never handed over
    for extra in ([], ["--on-conflict", "delete"], ["--on-conflict", "keep"]):
        before = l.snapshot(); r = l.apply(*extra)
        l.check("not used%s" % (" (policy %s neither)" % extra[1] if extra else ""), l.snapshot() == before)
        l.check("reported as outdated", [o["path"] for o in r["plan"]["outdated_decisions"]] == ["p/one.jpg"])
    l.check("listing says OUTDATED", "OUTDATED" in l.run("conflicts"))
    l.check("old state id refused", "not recorded" in l.decide("p/one.jpg", "delete", state=old, rc=1))
    l.standard("open")
    l.decide("p/one.jpg", "delete"); l.apply()
    l.check("new decision carried out", l.trash() == ["p/one.changed-by-b.jpg", "p/one.jpg"], l.trash())
    l.standard("settled"); l.nothing_more(); l.done()


@case
def decision_without_conflict():
    l = Lab("decision-conflict-gone"); l.act("a", "rm p/one.jpg"); l.act("b", "w p/one.jpg v1"); l.decide("p/one.jpg", "delete")
    shutil.rmtree(l.upper("b") + "/p"); del l.must_survive["b:p/one.jpg:v1"]     # b's change is undone
    r = l.apply()
    l.check("reported and removed", r["plan"]["outdated_decisions"][0]["state_now"] is None and not json.load(open(l.repo + "/state/decisions.json")))
    l.check("plain delete goes to trash", l.trash() == ["p/one.jpg"]); l.standard("settled"); l.done()


@case
def clear_decision():
    l = Lab("clear-decision"); l.act("a", "rm p/one.jpg"); l.act("b", "w p/one.jpg v1"); l.decide("p/one.jpg", "delete")
    l.run("decide", "--path", "p/one.jpg", "--take", "clear"); before = l.snapshot(); l.apply()
    l.check("withdrawn decision not carried out", l.snapshot() == before); l.standard("open"); l.done()


@case
def decision_beats_policy():
    l = Lab("decision-beats-policy"); l.act("a", "rm p/one.jpg p/two.jpg"); l.act("b", "w p/one.jpg v1; w p/two.jpg v2")
    l.decide("p/one.jpg", "keep"); l.apply("--on-conflict", "delete")
    l.check("decided file kept, other one by policy", l.has("p/one.jpg") and not l.has("p/two.jpg")); l.standard("settled"); l.done()


@case
def threshold():
    for take in ("delete", "keep"):
        l = Lab("threshold/policy-" + take); l.act("a", "rm -r d; mkdir d; w d/fresh.jpg fresh; rm p/one.jpg"); l.act("b", "w d/1.jpg changed; w p/one.jpg changed2")
        l.decide("p/one.jpg", take); before = l.snapshot()
        r = l.apply("--on-conflict", take, "--max-deletes", "3", rc=1)       # 4 delete requests
        l.check("blocked", r["result"]["blocked"]); l.check("nothing changed", l.snapshot() == before); l.standard("open")
        l.apply("--on-conflict", take, "--max-deletes", "3", "--confirm-deletes")
        l.check("confirmed: carried out, decision survived the block", l.has("p/one.jpg") == l.has("d/1.jpg") == (take == "keep") and any(j.get("by", "") and j["by"].startswith("decision") for j in l.journal() if j["action"] in ("trash", "drop-delete")))
        l.standard("settled"); l.nothing_more("--on-conflict", take); l.done()


@case
def two_conflicts_in_one_directory():
    for name, act in (("dir-delete", "rm -r d"), ("opaque", "rm -r d; mkdir d; w d/fresh.jpg fresh")):
        l = Lab("two-in-one-directory/" + name); l.act("a", act); l.act("b", "w d/1.jpg c1; w d/2.jpg c2")
        l.decide("d/1.jpg", "delete"); before = l.snapshot(); l.apply()
        l.check("one open conflict holds the directory", l.snapshot() == before); l.standard("open")
        l.check("decision is still there", "d/1.jpg" in json.load(open(l.repo + "/state/decisions.json")))
        l.decide("d/2.jpg", "keep"); l.apply()
        l.check("both carried out", not l.has("d/1.jpg") and l.has("d/2.jpg") and not l.has("d/sub/3.jpg")); l.standard("settled"); l.nothing_more(); l.done()


@case
def rename_out_of_deleted_dir():
    for take in (None, "keep", "delete"):
        l = Lab("rename-out-of-deleted-dir/%s" % (take or "manual")); l.act("a", "rm d/1.jpg"); l.act("b", "mv d/1.jpg p/moved.jpg; rm -r d")
        before = l.snapshot(); l.apply(*(["--on-conflict", take] if take else []))
        if take is None: l.check("nothing touched", l.snapshot() == before)
        else: l.check("moved file %s" % ("kept at its new place" if take == "keep" else "gone, original in trash"), l.has("p/moved.jpg") == (take == "keep") and ("d/1.jpg" in l.trash()) == (take == "delete"), l.trash())
        l.standard("settled" if take else "open"); l.done()


@case
def own_library():
    for take in (None, "keep", "delete"):
        l = Lab("own-library-delete/%s" % (take or "manual")); land = l.dir + "/landing"; os.makedirs(land); open(land + "/up.jpg", "w").write("upload")
        l.landing = ["--landing", "a=" + land]; l.apply(); l.must_survive["up"] = sha(b"upload")
        os.unlink(land + "/up.jpg"); l.act("b", "w eingang/a/up.jpg changed")
        before = l.snapshot(); extra = ["--on-conflict", take] if take else []; l.apply(*extra)
        if take is None: l.check("nothing touched", l.snapshot() == before)
        else: l.check("upload %s" % ("kept" if take == "keep" else "and changed version in trash"), l.has("eingang/a/up.jpg") == (take == "keep") and len(l.trash()) == (0 if take == "keep" else 2), l.trash())
        l.standard("settled" if take else "open"); l.nothing_more(*extra); l.done()


@case
def one_app_only():
    l = Lab("cycle-of-one-app"); l.act("a", "rm p/one.jpg p/two.jpg"); l.act("b", "w p/one.jpg changed"); l.decide("p/one.jpg", "delete")
    b = tree(l.upper("b")); r = l.apply("--watch", "b=" + l.upper("b"), apps=["a"])
    l.check("conflict with the running app stays open", l.has("p/one.jpg") and r["plan"]["conflicts"][0]["waits"])
    l.check("other delete carried out", not l.has("p/two.jpg")); l.check("running app's write layer untouched", tree(l.upper("b")) == b)
    l.standard("open"); l.apply(); l.check("carried out once both take part", "p/one.changed-by-b.jpg" in l.trash()); l.standard("settled"); l.done()


@case
def same_path_trashed_twice():
    l = Lab("same-path-trashed-twice", apps=("a", "b", "c")); l.act("a", "rm d/1.jpg"); l.act("b", "rm -r d; mkdir d; w d/1.jpg new-one"); l.act("c", "rm d/1.jpg")
    l.apply(); l.check("the deleted one in the trash, the new one in the master", "d/1.jpg" in l.trash() and tree(l.repo + "/originals").get("d/1.jpg") == sha(b"new-one"), l.trash()); l.standard("settled")
    sys.path.insert(0, os.path.dirname(os.path.abspath(TOOL))); import reconcile
    r = reconcile.Repo(l.repo)
    for text in ("first", "second"):
        l.master("p/same.jpg", text); r.trash("x", "p/same.jpg")
        l.must_survive["same " + text] = sha(text.encode())
    del l.must_survive["p/same.jpg"]; l.check("the trash never overwrites", len([t for t in l.trash() if t.startswith("p/same.jpg")]) == 2, l.trash()); l.standard("settled"); l.done()


# ---- directory renames by copy and delete (an app or tool that answers EXDEV itself)
CPMV = "cp -a d d-new; rm -r d; "


def rename_dir_case(name, script, want, trash=(), other=None, extra=(), decide=None, check=None):
    """want: files of d/ and d-new/ in the master afterwards, trash: what may be there."""
    l = Lab("rename-dir/" + name); l.act("a", CPMV + script)
    if other: l.act("b", other)
    if decide: l.decide(*decide)
    seen = l.seen("a"); r = l.apply(*extra)
    got = sorted(f for f in tree(l.repo + "/originals") if f.startswith("d") and "." in f)
    l.check("master in one cycle: " + " ".join(want), got == sorted(want), got)
    l.check("trash: " + (" ".join(trash) or "empty"), l.trash() == sorted(trash), l.trash())
    if not other: l.check("app sees what it saw before", l.seen("a") == seen, l.seen("a"))
    if check: check(l, r)
    l.standard("settled"); l.nothing_more(*extra); l.done()


@case
def rename_dir():
    n = ["d-new/1.jpg", "d-new/2.jpg", "d-new/sub/3.jpg"]
    rename_dir_case("plain", "", n, check=lambda l, r: l.check("no delete request counted", r["plan"]["deletes"] == 0, r["plan"]["deletes"]))
    rename_dir_case("add-inside", "w d-new/n.jpg N", n + ["d-new/n.jpg"])
    rename_dir_case("delete-inside", "rm d-new/1.jpg", n[1:], ["d/1.jpg"])
    rename_dir_case("change-inside", "w d-new/2.jpg changed", n, ["d/2.jpg"])
    rename_dir_case("then-new-directory-at-old-name", "mkdir d; w d/1.jpg other; w d/n.jpg N", n + ["d/1.jpg", "d/n.jpg"])
    rename_dir_case("other-app-same-rename", "", n, other=CPMV)
    rename_dir_case("other-app-other-name", "", n + [x.replace("d-new", "d-b") for x in n], other="cp -a d d-b; rm -r d")


@case
def rename_dir_other_app_changed():
    def followed(l, r):
        l.check("other app sees its version and sidecar at the new place", {"d-new/1.jpg", "d-new/2.jpg.xmp"} <= set(l.seen("b")) and not any(f.startswith("d/") for f in l.seen("b")), l.seen("b"))
        l.check("changed version in its write layer and in derived/", tree(l.upper("b")).get("d-new/1.jpg") == sha(b"changed") == next(h for f, h in tree(l.repo + "/derived").items() if f.endswith("1.jpg")))
    rename_dir_case("other-app-changed-inside", "", ["d-new/1.jpg", "d-new/2.jpg", "d-new/sub/3.jpg"], other="w d/1.jpg changed; w d/2.jpg.xmp sidecar", check=followed)


@case
def rename_dir_other_app_deleted():
    rest = ["d-new/2.jpg", "d-new/sub/3.jpg"]
    for how in ("policy", "decided"):
        kw = lambda take: {"extra": ("--on-conflict", take)} if how == "policy" else {"decide": ("d/1.jpg", take)}
        rename_dir_case("other-app-deleted-inside/%s-keep" % how, "", rest + ["d-new/1.jpg"], other="rm d/1.jpg", check=lambda l, r: l.check("other app sees it again", "d-new/1.jpg" in l.seen("b")), **kw("keep"))
        rename_dir_case("other-app-deleted-inside/%s-delete" % how, "", rest, ["d/1.jpg"], other="rm d/1.jpg", check=lambda l, r: l.check("gone from both views", "d-new/1.jpg" not in l.seen("a") + l.seen("b")), **kw("delete"))
    rename_dir_case("other-app-deleted-inside/manual", "", rest + ["d/1.jpg"], other="rm d/1.jpg",
                    check=lambda l, r: (l.check("open conflict", r["plan"]["conflicts"][0]["waits"]), l.check("renaming app still sees it at the new place only", "d-new/1.jpg" in l.seen("a") and "d/1.jpg" not in l.seen("a"))))
    rename_dir_case("other-app-deleted-directory/delete", "", [], ["d/1.jpg", "d/2.jpg", "d/sub/3.jpg"], other="rm -r d", extra=("--on-conflict", "delete"))


@case
def moved_out_and_new_file_at_old_name():
    l = Lab("moved-out-new-file-at-old-name"); l.act("a", "mv d/1.jpg p/moved.jpg; rm -r d; mkdir d; w d/1.jpg brand-new"); l.apply()
    l.check("new file is in the master", tree(l.repo + "/originals").get("d/1.jpg") == sha(b"brand-new") and l.has("p/moved.jpg")); l.standard("settled"); l.nothing_more(); l.done()


@case
def rename_target_taken():
    l = Lab("rename-target-taken/by-a-rename"); l.act("a", "mv p/one.jpg p/new.jpg"); l.act("b", "mv p/two.jpg p/new.jpg")
    r = l.apply(); l.check("second original stays where it was", l.has("p/two.jpg") and not l.trash() and any("original stays at p/two.jpg" in s[3] for s in r["result"]["skipped"]), r["result"])
    l.check("second app keeps its version", l.seen("b").count("p/new.jpg") == 1 and tree(l.upper("b")).get("p/new.jpg") == sha(b"original p/two.jpg")); l.standard("open"); l.apply(); l.standard("settled"); l.nothing_more(); l.done()
    l = Lab("rename-target-taken/by-a-new-file"); l.act("a", CPMV); l.act("b", "mkdir d-new; w d-new/1.jpg theirs")
    l.apply(); l.check("rename carried out, the other file stays in the write layer", l.has("d-new/1.jpg") and tree(l.upper("b")).get("d-new/1.jpg") == sha(b"theirs")); l.standard("open")
    l.apply(); l.standard("settled"); l.nothing_more(); l.done()


@case
def file_replaced_by_directory():
    l = Lab("file-replaced-by-directory"); l.act("a", "rm p/one.jpg; mkdir p/one.jpg; w p/one.jpg/x.jpg x; w p/other.jpg y")
    r = l.apply(); l.check("reported, the rest is carried out", l.has("p/other.jpg") and any("in the way" in s[3] for s in r["result"]["skipped"]), r["result"]); l.standard("open"); l.done()


@case
def redirect_refused():
    for opts, ns in ((SAFE.replace("nofollow", "on"), "trusted"),):
        l = Lab("redirect-refused", opts=opts); l.act("a", "mv d d-new"); l.act("b", "rm p/one.jpg; w p/new.jpg n"); before = l.snapshot()
        for extra in ((), ("--on-conflict", "delete"), ("--confirm-deletes",)):
            r = l.apply(*extra, rc=1); l.check("refused %s" % " ".join(extra), "redirect_dir=on" in r["result"]["blocked"] and "d-new" in r["result"]["blocked"])
        l.check("nothing changed for any app", l.snapshot() == before); l.check("journal says so", l.journal()[-1]["action"] == "refused")
        for cmd in ("plan", "conflicts"): l.check(cmd + " refuses too", "REFUSED" in l.run(cmd, rc=1))
        l.apply("--watch", "a=" + l.upper("a"), apps=["b"], rc=1); l.check("also if the app with the redirect is only watched", l.snapshot() == before); l.done()


@case
def one_app_only_rename():
    l = Lab("rename-while-other-app-runs"); l.act("a", CPMV); l.act("b", "w d/1.jpg changed; w d/2.jpg.xmp side"); b = tree(l.upper("b"))
    l.apply("--watch", "b=" + l.upper("b"), apps=["a"])
    l.check("files the running app has changes for wait", l.has("d/1.jpg") and l.has("d/2.jpg") and l.has("d-new/sub/3.jpg") and tree(l.upper("b")) == b); l.standard("open")
    l.apply(); l.check("carried out once both take part", l.has("d-new/1.jpg") and l.has("d-new/2.jpg") and not l.has("d/1.jpg")); l.standard("settled"); l.done()


@case
def conflict_survives_a_copy():
    for deleted, name in (("rm p/one.jpg", "file"), ("rm -r p", "directory")):
        l = Lab("conflict-and-copy-" + name); l.master("keep/twin.jpg", "original p/one.jpg")
        l.act("b", deleted); l.act("a", "w p/one.jpg changed"); l.apply(); st = l.state_of("p/one.jpg")
        l.act("b", "cp keep/twin.jpg keep/copy.jpg"); r = l.apply()
        l.check("still open after the app copied a file with the same content", [c["path"] for c in r["plan"]["conflicts"] if c["waits"]] == ["p/one.jpg"], r["plan"]["conflicts"])
        l.check("original stays, copy is taken in, same state id", l.has("p/one.jpg") and l.has("keep/copy.jpg") and l.state_of("p/one.jpg") == st); l.standard("open")
        l.act("b", "mv keep/copy.jpg keep/copy2.jpg"); l.apply(); l.check("a later rename of the copy is followed", l.has("keep/copy2.jpg") and not l.has("keep/copy.jpg") and l.has("p/one.jpg"))
        l.decide("p/one.jpg", "delete"); l.apply(); l.check("decision is carried out", not l.has("p/one.jpg") and l.has("keep/copy2.jpg") and any("changed-by-a" in t for t in l.trash())); l.standard("settled"); l.done()


@case
def sidecar_follows_master_rename():
    l = Lab("sidecar-master-rename"); o = l.repo + "/originals/"
    l.act("a", "w p/one.jpg.xmp stars5; w p/two.jpg.xmp stars2; w d/1.jpg.xmp dir; w p/three.jpg.xmp gone"); l.apply()
    os.rename(o + "p/one.jpg", o + "p/renamed.jpg"); os.makedirs(o + "new/sub"); os.rename(o + "p/two.jpg", o + "new/sub/two.jpg"); os.rename(o + "d", o + "d2")
    shutil.copy2(o + "p/three.jpg", l.dir + "/three.jpg"); os.unlink(o + "p/three.jpg"); l.apply(apps=["b"])      # a cycle without app a in between
    l.apply(); s = l.seen("a")
    l.check("sidecars moved along", all(x in s for x in ("p/renamed.jpg.xmp", "new/sub/two.jpg.xmp", "d2/1.jpg.xmp")) and "p/one.jpg.xmp" not in s and "d/1.jpg.xmp" not in s, s)
    l.check("sidecar of a deleted photo left the view, copy stays", "p/three.jpg.xmp" not in s and os.path.exists(l.repo + "/meta/a/p/three.jpg.xmp"))
    l.check("copy under the new name", open(l.repo + "/meta/a/p/renamed.jpg.xmp").read() == "stars5"); shutil.copy2(l.dir + "/three.jpg", o + "p/three.jpg"); l.standard("settled")
    n = len(l.journal()); l.apply(); l.check("second run moves nothing", not any(j["action"] == "follow-master-rename" for j in l.journal()[n:])); l.done()


@case
def sidecar_not_given_to_a_twin():
    l = Lab("sidecar-twin"); l.master("keep/twin.jpg", "original p/one.jpg"); l.act("a", "w p/one.jpg.xmp stars5"); l.apply()
    os.unlink(l.repo + "/originals/p/one.jpg"); l.apply(); s = l.seen("a")
    l.check("photo that was there before gets no foreign sidecar", "keep/twin.jpg.xmp" not in s and "p/one.jpg.xmp" not in s, s); l.done()


@case
def sidecar_versions_in_meta():
    l = Lab("sidecar-name-reused"); l.act("a", "w p/one.jpg.xmp first-photo"); l.apply()
    l.act("a", "echo second-edit > p/one.jpg.xmp"); l.apply(); l.check("an edit of the same photo replaces the copy", l.trash() == [])
    l.act("a", "w p/one.jpg.xmp first-photo"); l.apply(); l.act("a", "rm p/one.jpg p/one.jpg.xmp"); l.apply()
    l.act("a", "w p/one.jpg another-photo; w p/one.jpg.xmp second-photo"); l.apply()
    l.check("sidecar of the earlier photo is in the trash", "meta/a/p/one.jpg.xmp" in l.trash() and open(l.repo + "/meta/a/p/one.jpg.xmp").read() == "second-photo", l.trash()); l.standard("settled"); l.done()


if __name__ == "__main__":
    flt = sys.argv[1] if len(sys.argv) > 1 else ""
    for f in CASES:
        if flt in f.__name__:
            try: f()
            except Exception as e:                       # a crash is a failed case, the others still run
                results.append(False); print("FAIL  %-46s %s: %s" % (f.__name__, type(e).__name__, e))
    print("SUMMARY %d checks, %d failed" % (len(results), results.count(False)))
    sys.exit(1 if False in results else 0)
