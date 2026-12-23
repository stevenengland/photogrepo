#!/bin/bash
# Re-create all raw evidence logs in ../logs (verbose). Needs root; mfusepy for T16 FUSE rows, inotify_simple for T14.
D=$(cd "$(dirname "$0")" && pwd); L=$D/../logs; mkdir -p $L
for t in t1 t2 t3 t4 t5 t6 t7 t8 t9; do $D/evidence_a.sh $t > $L/$t.log 2>&1; done
for t in t10 t10c t11 t12 t13 t13b; do $D/evidence_b.sh $t > $L/$t.log 2>&1; done
for t in t14 t15; do $D/evidence_c.sh $t > $L/$t.log 2>&1; done
for t in t16 t17; do $D/evidence_d.sh $t > $L/$t.log 2>&1; done
$D/evidence_e.sh all > $L/classify.log 2>&1
echo "mounts left: $(grep -c photogrepo-lab /proc/mounts)  loops: $(losetup -a | wc -l)"
