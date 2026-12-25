#!/bin/bash
# Reconciler: an open conflict (B deleted p, A changed p, undecided). Later B gets an unrelated file with the SAME content as
# the original of p, for example a copy that was in the library all along. What happens to the open conflict?
set -u; cd "$(dirname "$0")"; . ../../setup/lab.env
D=$PGLAB/scratch/live-cc; W=$LOCAL/ext4/live-cc; REC=../../reconciler/reconcile.py; rm -rf $D $W; mkdir -p $D/repo/originals/2023 $D/A $D/B $W/{A,B}/{u,w}; echo SAME > $D/repo/originals/2023/p.jpg; echo SAME > $D/repo/originals/2023/twin.jpg
m() { for a in A B; do mount -t overlay overlay -o lowerdir=$D/repo/originals,upperdir=$W/$a/u,workdir=$W/$a/w,xino=off,index=off,metacopy=off,redirect_dir=nofollow $D/$a; done; }
rec() { umount $D/A $D/B; python3 -B $REC apply --repo $D/repo --upper A=$W/A/u --upper B=$W/B/u --confirm-deletes | python3 -c "import json,sys; d=json.load(sys.stdin); print('   conflicts:', [c['path'] for c in d['plan']['conflicts']], '| skipped:', [s[:3] for s in d['result']['skipped']], '| applied:', d['result']['applied'])"; echo "   master: $(cd $D/repo/originals; find . -type f | sort | tr '\n' ' ')"; m; }
m; echo "cycle 1: B deletes p, A changes p"; rm $D/B/2023/p.jpg; echo CHANGED > $D/A/2023/p.jpg; rec
echo "cycle 2: nothing new"; rec
echo "cycle 3: B copies twin.jpg to copy.jpg (p is not touched by anybody)"; cp $D/B/2023/twin.jpg $D/B/2023/copy.jpg; rec
echo "   A sees: $(cd $D/A; find . -type f | sort | tr '\n' ' ')"; tail -n 4 $D/repo/state/journal.jsonl | cut -c60-230
umount $D/A $D/B; rm -rf $D $W
