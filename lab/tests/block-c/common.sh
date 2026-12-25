# Shared by the block C scripts.
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
UPPER=$LOCAL/ext4/views/immich/upper
MASTER_DISK=$NASDISK/ext4/master          # the master as the NAS sees it (ground truth)
SNAP=$PGLAB/scratch/immich-upper.snap; sudo mkdir -p "$PGLAB/scratch"; sudo chown "$(id -u)" "$PGLAB/scratch"
im() { python3 ./immich.py "$@"; }
upper() { echo "\$ upper_ls.py $UPPER   # changes since the previous step"; sudo python3 ../lib/upper_ls.py "$UPPER" --since "$SNAP" --save "$SNAP"; }
master_sum() { (cd "$MASTER_DISK" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum | sha256sum | cut -c1-16; sudo find . -printf '%p %m %u %s %T@\n' | sort | sha256sum | cut -c1-16) | tr '\n' ' '; }
master_check() { local now; now=$(master_sum); if [ "$now" = "$(cat "$PGLAB/scratch/master.sum")" ]; then echo "  MASTER UNCHANGED (content + metadata digest $now)"; else echo "  MASTER CHANGED: was $(cat "$PGLAB/scratch/master.sum") now $now"; fi; }
jqr() { python3 -c "import json,sys; d=json.load(sys.stdin); $1"; }
