#!/bin/bash
# Block A: run the overlay script on every lower x upper combination of the lab.
#   ./run_matrix.sh <result-dir>
# One raw log per combination, plus matrix.tsv (lower, upper, opts, pass, fail, info, rc).
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env
OUT=${1:?result dir}; mkdir -p "$OUT/logs"; OUT=$(cd "$OUT" && pwd)
SCRIPT=$(cd ../../cloud-lab-2026-12-23/overlay && pwd)/run_tests.sh
SCRATCH=$PGLAB/scratch; sudo mkdir -p "$SCRATCH"
SAFE=xino=off,index=off,metacopy=off,redirect_dir=off
: > "$OUT/matrix.tsv"

run() { # name lower upper opts [lower_view]
  local name=$1 lower=$2 upper=$3 opts=$4 view=${5:-}
  local log=$OUT/logs/$name.log
  sudo env BASE="$SCRATCH" LOWER_PARENT="$lower" UPPER_PARENT="$upper" OVL_OPTS="$opts" \
       ${view:+LOWER_VIEW_PARENT="$view"} timeout 1200 "$SCRIPT" > "$log" 2>&1
  local rc=$?
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$name" "${view:-$lower}" "$upper" "${opts:-<default>}" \
    "$(grep -c '^PASS' "$log")" "$(grep -c '^FAIL' "$log")" "$(grep -c '^INFO' "$log")" "$rc" | tee -a "$OUT/matrix.tsv"
}

# 1. main matrix: 12 lowers x 3 uppers, distro default options and the explicit safe set
for u in $FSTYPES; do
  for l in nasdisk/ext4 nasdisk/xfs nasdisk/btrfs \
           nas/nfs4-ext4 nas/nfs4-xfs nas/nfs4-btrfs nas/nfs3-ext4 nas/nfs3-xfs nas/nfs3-btrfs \
           nas/smb-ext4 nas/smb-xfs nas/smb-btrfs; do
    n=$(echo "$l" | sed 's#.*/##; s#^\(ext4\|xfs\|btrfs\)$#local-\1#')
    run "lower-$n.upper-$u.default" "$PGLAB/$l" "$LOCAL/$u" ""
    run "lower-$n.upper-$u.safe"    "$PGLAB/$l" "$LOCAL/$u" "$SAFE"
  done
done

# 2. lower mounted read-only: written through the rw mount (or the disk), mounted through
#    the ro + root_squash NFS export / the read-only SMB share
for fs in $FSTYPES; do
  run "lower-nfs4ro-$fs.via-nfs4rw.upper-ext4.safe" "$NAS/nfs4-$fs" "$LOCAL/ext4" "$SAFE" "$NAS/nfs4ro-$fs"
  run "lower-nfs4ro-$fs.via-disk.upper-ext4.safe"   "$NASDISK/$fs"  "$LOCAL/ext4" "$SAFE" "$NAS/nfs4ro-$fs"
  run "lower-smbro-$fs.via-smbrw.upper-ext4.safe"   "$NAS/smb-$fs"  "$LOCAL/ext4" "$SAFE" "$NAS/smbro-$fs"
  run "lower-smbro-$fs.via-disk.upper-ext4.safe"    "$NASDISK/$fs"  "$LOCAL/ext4" "$SAFE" "$NAS/smbro-$fs"
done

# 3. upper where the rules forbid it: expected to be refused at mount time
sudo mkdir -p "$SCRATCH/tmpfs"; mountpoint -q "$SCRATCH/tmpfs" || sudo mount -t tmpfs -o size=1g tmpfs "$SCRATCH/tmpfs"
for u in nas/nfs4-ext4 nas/nfs3-ext4 nas/smb-ext4; do
  run "lower-local-ext4.upper-$(basename $u).safe" "$NASDISK/ext4" "$PGLAB/$u" "$SAFE"
done
run "lower-nfs4-ext4.upper-tmpfs.safe" "$NAS/nfs4-ext4" "$SCRATCH/tmpfs" "$SAFE"
sudo umount "$SCRATCH/tmpfs"
echo "done: $(wc -l < "$OUT/matrix.tsv") runs, $(awk -F'\t' '$6>0' "$OUT/matrix.tsv" | wc -l) with FAIL"
