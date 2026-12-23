#!/usr/bin/env python3
"""The cases in which reconcile.py before the conflict toggle (commit b546818) misbehaved. Run it with
RECONCILE=<reconcile.py of that commit, classify_upper.py beside it>; FAIL lines are the bugs."""
import sys; sys.argv=["x"]
from test_conflicts import *
def go(name, deletes, a, b, apps=("a","b"), acts=None, **kw):
    l=Lab(""+name, apps=apps)
    for app,s in (acts or (("a",a),("b",b))): l.act(app,s)
    l.apply("--max-deletes",str(deletes), **kw); l.standard("open"); return l
go("undecided conflict in re-created dir",50,"rm -r d; mkdir d; w d/fresh.jpg fresh","w d/1.jpg changed").done()
go("same, new photo with sidecar",50,"rm -r d; mkdir d; w d/9.jpg.xmp side","w d/1.jpg changed").done()
go("threshold blocks, re-created dir",1,"rm -r d; mkdir d; w d/fresh.jpg fresh","true",rc=1).done()
l=go("same path trashed twice",50,"","",apps=("a","b","c"),acts=(("a","rm d/1.jpg"),("b","rm -r d; mkdir d; w d/1.jpg new-one"),("c","rm d/1.jpg"))); print("  trash:",l.trash()); l.done()
l=Lab("file moved out, new file at its old name"); l.act("a","mv d/1.jpg p/moved.jpg; rm -r d; mkdir d; w d/1.jpg brand-new"); l.apply(); l.standard("open"); l.done()
l=Lab("directory moved by copy and delete, one file added"); l.act("a","cp -a d d-new; rm -r d; w d-new/n.jpg n"); l.apply(); l.check("photos stay in the master", l.has("d-new/1.jpg") or l.has("d/1.jpg")); l.done()
l=Lab("cycle of one app"); l.act("a","rm p/one.jpg"); l.act("b","w p/one.jpg changed"); l.apply(apps=["a"]); l.check("conflict respected", l.has("p/one.jpg")); l.done()
