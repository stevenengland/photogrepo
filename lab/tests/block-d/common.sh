# Shared by the block D scripts.
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
UPPER=$LOCAL/ext4/views/photoprism/upper
MASTER_DISK=$NASDISK/ext4/master
STORAGE=$PGLAB/apps/photoprism/storage
SNAP=$PGLAB/scratch/photoprism-upper.snap
pp() { python3 ./pp.py "$@"; }
upper() { echo "\$ upper_ls.py $UPPER   # changes since the previous step"; sudo python3 ../lib/upper_ls.py "$UPPER" --since "$SNAP" --save "$SNAP"; }
orig_sum() { (cd "$MASTER_DISK/originals" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum | sha256sum | cut -c1-16; sudo find . -printf '%p %m %u %s %T@\n' | sort | sha256sum | cut -c1-16) | tr '\n' ' '; }
orig_check() { local now; now=$(orig_sum); if [ "$now" = "$(cat "$PGLAB/scratch/originals.sum")" ]; then echo "  MASTER originals UNCHANGED (digest $now)"; else echo "  MASTER originals CHANGED: was $(cat "$PGLAB/scratch/originals.sum") now $now"; fi; }
