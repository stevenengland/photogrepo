#!/bin/bash
# Part 2: the reconciler prototype on write layers with redirects, and a reference handling.
#   ./r3-reconciler.sh [dir with classify_upper.py and reconcile.py] > ../../results/2026-12-23-redirect-dir/r3-reconciler.log 2>&1
. "$(dirname "$0")/common.sh"; R=${1:-$(cd ../../reconciler && pwd)}
h "code under test"; (cd "$R" && sha256sum classify_upper.py reconcile.py | sed 's/^/  /')
h "1 three cycles of the prototype on every write layer"
sudo python3 rd.py recon "$LOW" "$UPR" "$R" | sed -E 's#[0-9]{8}T[0-9]{6}Z/#<cycle>/#g'
h "2 reference handling (rules in RESULTS.md): renames kept private to the app, or applied to the master"
sudo python3 rd.py ref "$LOW" "$UPR"
h "3 what an applied directory rename does to the write layer of the other app"
sudo python3 rd.py other "$LOW" "$UPR"
