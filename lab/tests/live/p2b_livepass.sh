#!/bin/bash
# Part 2b: live pass (live.py) on two mounted views, NFS v4.2 lower. Views are never unmounted and the write
# layers never modified by the pass (checked by digest). sudo flock .../caches.lock ./p2b_livepass.sh
set -u; cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
RW=$NAS/nfs4-ext4/live-p2b; RO=$NAS/nfs4ro-ext4/live-p2b; W=$LOCAL/ext4/live-p2b; V=$PGLAB/scratch/live-views
clean() { umount -l $V/A $V/B 2>/dev/null; rm -rf $RW $W $V; }
clean; O=$RW/originals; mkdir -p $O/2023/d $V/A $V/B; for a in A B; do mkdir -p $W/$a/upper $W/$a/work; done
for i in $(seq 9); do echo m$i > $O/2023/m$i.jpg; done; for i in 1 2 3; do echo d$i > $O/2023/d/d$i.jpg; done
for a in A B; do ./swapview.py $V/$a $RO/originals $W/$a/upper $W/$a/work >/dev/null; done
dig() { (cd $W && find . -path '*/work' -prune -o -printf '%P %y %s %T@ %C@\n' | sort | sha256sum | cut -c1-12); }
pass() { local d; d=$(dig); python3 - <<PY
import sys,time; sys.dont_write_bytecode=True; sys.path.insert(0,'.'); import live
l=live.Live('$RW',{'A':'$W/A/upper','B':'$W/B/upper'}); 
if not l.st['base']['A']: l.set_base('A'); l.set_base('B')
t=time.time(); r=l.run(); print('  pass: %.0f ms; ' % ((time.time()-t)*1000) + (', '.join('%s %s' % (k,[x[-1] if len(x)==2 else x for x in v]) for k,v in r.items() if v) or 'nothing to do'))
PY
  [ "$d" = "$(dig)" ] && echo "  write layers untouched by the pass (digest $d)" || echo "  WRITE LAYERS CHANGED BY THE PASS"; }
m() { echo "  master: $(cd $O && find . -type f | sed 's#^\./##' | sort | tr '\n' ' ')"; }
see() { echo "  $1 sees $2: $(cat $V/$1/$2 2>&1 | sed 's/.*: //')"; }
h "0 first pass, nothing done by the apps"; pass; cat $V/B/2023/*.jpg $V/B/2023/d/* >/dev/null
h "1 app A: upload, delete, rename, change, sidecar, delete a directory"
echo upA > $V/A/2023/upA.jpg; rm $V/A/2023/m1.jpg; mv $V/A/2023/m2.jpg $V/A/2023/m2-renamed.jpg; echo changed > $V/A/2023/m3.jpg; echo '<x/>' > $V/A/2023/m4.jpg.xmp; rm -r $V/A/2023/d
pass; m; echo "  trash: $(cd $RW/trash && find . -type f | tr '\n' ' ')"
h "2 the same pass again (idempotent?)"; pass
h "3 what B's view shows without any refresh (B had read all files before)"; for f in 2023/upA.jpg 2023/m1.jpg 2023/m2.jpg 2023/m2-renamed.jpg 2023/d/d1.jpg; do see B $f; done
h "4 B's view after a generation swap (new master mount, mounted beneath)"
mkdir -p $PGLAB/scratch/live-gen; mount -t nfs -o ro,vers=4.2,nosharecache 127.0.0.1:$NASDISK_RO/ext4 $PGLAB/scratch/live-gen
./swapview.py $V/B $PGLAB/scratch/live-gen/live-p2b/originals $W/B/upper $W/B/work >/dev/null; for f in 2023/upA.jpg 2023/m1.jpg 2023/m2.jpg 2023/m2-renamed.jpg 2023/d/d1.jpg; do see B $f; done
h "5 a NEW master file under a name A had deleted: naive reading would delete it again"
echo brandnew > $O/2023/m1.jpg; pass; m; see A 2023/m1.jpg; echo "  what the stateless classifier + reconcile.py plan would do with it:"
python3 -B ../../reconciler/classify_upper.py --lower $O --upper $W/A/upper | python3 -c "import json,sys; [print('   ', c['type'], c['path']) for c in json.load(sys.stdin)['changes']]"
h "6 the user deletes A's upload upA.jpg in B (B saw it after the swap)"
python3 -c "
import sys; sys.dont_write_bytecode=True; sys.path.insert(0,'.'); import live; l=live.Live('$RW',{'A':'$W/A/upper','B':'$W/B/upper'}); l.set_base('B')"
rm $V/B/2023/upA.jpg; pass; m; see A 2023/upA.jpg; echo "  stateless classifier on A's write layer now says: $(python3 -B ../../reconciler/classify_upper.py --lower $O --upper $W/A/upper | python3 -c "import json,sys; print([c['type']+' '+c['path'] for c in json.load(sys.stdin)['changes'] if 'upA' in c['path']])")  (new_file = the deleted photo would come back)"
h "7 upload in progress"
python3 -c 'import time,sys; f=open(sys.argv[1],"wb"); f.write(b"half"); f.flush(); time.sleep(2); f.write(b"-rest"); f.close()' $V/A/2023/slow.jpg & sleep .5; pass; wait; pass; echo "  master has: $(cat $O/2023/slow.jpg)"
h "8 a program that closes the file between two chunks (open for append twice)"
echo part1 > $V/A/2023/chunk.jpg; pass; echo part2 >> $V/A/2023/chunk.jpg; pass; echo "  originals: $(cat $O/2023/chunk.jpg | tr '\n' ' ')  derived: $(cat $RW/derived/*/chunk.jpg 2>/dev/null | tr '\n' ' ')"
h "9 cut: A gets a clean write layer without stopping it; what is left in it"
python3 -c "
import sys; sys.dont_write_bytecode=True; sys.path.insert(0,'.'); import live; l=live.Live('$RW',{'A':'$W/A/upper','B':'$W/B/upper'}); l.run(); l.cut('A','$W/A/upper2')"
mkdir -p $W/A/work2; mount -t nfs -o ro,vers=4.2,nosharecache 127.0.0.1:$NASDISK_RO/ext4 $PGLAB/scratch/live-gen; ./swapview.py $V/A $PGLAB/scratch/live-gen/live-p2b/originals $W/A/upper2 $W/A/work2 >/dev/null
echo "  old layer: $(cd $W/A/upper; find . \( -type f -o -type c \) | wc -l) entries, new layer: $(cd $W/A/upper2; find . \( -type f -o -type c \) | tr '\n' ' ')"; for f in 2023/m1.jpg 2023/upA.jpg 2023/m3.jpg; do see A $f; done
clean; while umount -l $PGLAB/scratch/live-gen 2>/dev/null; do :; done; rmdir $PGLAB/scratch/live-gen
