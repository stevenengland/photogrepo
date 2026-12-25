#!/bin/bash
# Block D, step 3 (and the joint part of block C): one refresh cycle for BOTH apps with the
# reconciler prototype, including a cross-app conflict, a no-op copy-up and the mass-delete guard.
. "$(dirname "$0")/common.sh"
R=../../reconciler; IM="python3 ../block-c/immich.py"; IUP=$LOCAL/ext4/views/immich/upper
IW="IMG_0020.jpg IMG_0030.jpg IMG_0050.jpg IMG_0101.jpg IMG_0110.jpg IMG_0130.jpg IMG_0140.jpg IMG_0225.jpg PORTRAIT_01_1.jpg"
PW_="IMG_0010.jpg IMG_0020.jpg IMG_0101.jpg IMG_0130.jpg IMG_0131.jpg IMG_0140.jpg PORTRAIT_01_1.jpg"
sums() { (cd "$MASTER_DISK/originals" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum | sed 's#  \./#  #' | sort -k2); }

h "0 extra actions for this cycle"
echo "  a tool rewrites a file inside PhotoPrism's view (exiftool, as digiKam or Lightroom would), and Immich deletes the same photo: a conflict"
xs "docker exec pg_photoprism exiftool -q -overwrite_original -Rating=5 /photoprism/originals/2023/07/IMG_0140.jpg; echo exiftool rc=\$?"
A=$(python3 -c "import sys; sys.path.insert(0,'../block-c'); import immich; print([a for a in immich.find('IMG_0140.jpg')][0]['id'])")
xs "$IM call DELETE /assets '{\"ids\":[\"$A\"],\"force\":true}' | head -1"
echo "  a no-op touch inside PhotoPrism's view (utimes only)"
xs "docker exec pg_photoprism touch -d 2020-01-01 /photoprism/originals/2023/08/IMG_0150.jpg"
sleep 3
h "1 state of both apps before the cycle"
(cd ../block-c && python3 state.py $IW) > "$PGLAB/scratch/im.before"; pp state $PW_ > "$PGLAB/scratch/pp.before"
sed 's/^/  immich: /' "$PGLAB/scratch/im.before" | cut -c1-230; sed 's/^/  photoprism: /' "$PGLAB/scratch/pp.before" | cut -c1-230
sums > "$PGLAB/scratch/orig.before"
h "2 both write layers before the cycle"
xs "sudo python3 $R/reconcile.py plan --repo $NAS/nfs4-ext4/master --upper immich=$IUP --upper photoprism=$UPPER --landing immich=$PGLAB/apps/immich/library/upload | cut -c1-170"

h "3 cycle with a low mass-delete threshold (5): the reconciler must refuse and change nothing"
MAX_DELETES=5 RESCAN=0 $R/cycle.sh immich photoprism 2>&1 | cut -c1-260 | sed 's/^/  /'
sums > "$PGLAB/scratch/orig.blocked"; xs "cmp $PGLAB/scratch/orig.before $PGLAB/scratch/orig.blocked && echo 'master originals identical after the refused cycle'"

h "4 cycle with the deletes confirmed"
CONFIRM_DELETES=1 MAX_DELETES=5 $R/cycle.sh immich photoprism 2>&1 | cut -c1-330 | sed 's/^/  /'

h "5 master after the cycle (NAS disk): differences in originals/, and the journal of this cycle"
sums > "$PGLAB/scratch/orig.after"
xs "diff $PGLAB/scratch/orig.before $PGLAB/scratch/orig.after | grep '^[<>]' | sed -E 's/^([<>]) [0-9a-f]{56}/\1 ../' | sort -k3 | awk '{print \$1, \$3}' | paste -sd' ' | fold -w 230"
xs "sudo tail -n 60 $MASTER_DISK/state/journal.jsonl | python3 -c \"
import json,sys,collections
rs=[json.loads(l) for l in sys.stdin]; cyc=rs[-1]['cycle']; rs=[r for r in rs if r['cycle']==cyc]
c=collections.Counter((r['app'],r['action']) for r in rs)
for k,v in sorted(c.items()): print(' ', k[0], k[1], v)
for r in rs:
    if r['action'] in ('conflict','derived','rename','drop-noop-copy','drop-opaque-marker','skip'): print('  detail:', json.dumps({k:(v[:12] if k.endswith('sha256') or k=='derived_from' else v) for k,v in r.items() if k not in ('ts','cycle')}))
\""
h "6 both write layers after the cycle"
echo "  immich:"; sudo python3 ../lib/upper_ls.py "$IUP"
echo "  photoprism:"; sudo python3 ../lib/upper_ls.py "$UPPER"

h "7 state of both apps after the cycle and rescan (< before, > after)"
(cd ../block-c && python3 state.py $IW) > "$PGLAB/scratch/im.after"; pp state $PW_ > "$PGLAB/scratch/pp.after"
xs "diff $PGLAB/scratch/im.before $PGLAB/scratch/im.after | cut -c1-260"
xs "diff $PGLAB/scratch/pp.before $PGLAB/scratch/pp.after | cut -c1-260"
