#!/bin/bash
# rclone 1: does overlayfs work with an rclone (SFTP) mount as lower? Script T1-T12 plus Docker volumes.
#   sudo ./rclone_1_lower.sh <result-dir>
OUT=$(cd "${1:?result dir}" && pwd); set -u; . "$(dirname "$0")/rclone_lib.sh"
SCRIPT=$(cd ../../cloud-lab-2026-12-23/overlay && pwd)/run_tests.sh
rcmount t-cached --allow-other --vfs-cache-mode writes >/dev/null; rcmount t-fresh --allow-other --read-only --dir-cache-time 0s --attr-timeout 0s >/dev/null
mkdir -p "$TREE/ovltest"; chown $SMB_USER: "$TREE/ovltest"
kill -HUP $(pgrep -f "rclone mount pgnas:$TREE $MNT/rclone-ro "); sleep 1; ls $MNT/rclone-ro/ovltest $MNT/t-fresh/ovltest
run() { local log=$OUT/1-$1.log
  env BASE="$PGLAB/scratch" LOWER_PARENT="$2" LOWER_VIEW_PARENT="$3" UPPER_PARENT="$LOCAL/ext4" OVL_OPTS="$SAFE" timeout 900 "$SCRIPT" > "$log" 2>&1
  echo "$1 | $(grep '^SUMMARY' "$log" | sed 's/(.*//') | failed: $(grep '^FAIL' "$log" | awk '{print $2}' | sort | uniq -c | tr -s ' \n' ' ')"; }
h "T1-T12, write layer on ext4, options $SAFE"
run same-mount-cache-off    $MNT/rclone-rw/ovltest $MNT/rclone-rw/ovltest &
run same-mount-cache-writes $MNT/t-cached/ovltest  $MNT/t-cached/ovltest &
run ro-mount-changed-via-rw $MNT/rclone-rw/ovltest $MNT/rclone-ro/ovltest &
run ro-mount-changed-on-nas $TREE/ovltest          $MNT/rclone-ro/ovltest &
run ro-nocache-changed-on-nas $TREE/ovltest        $MNT/t-fresh/ovltest & wait

rcumount t-cached t-fresh
rcmount t-noallow --read-only
h "Docker volume of type overlay; lower mount with and without allow_other"
for v in rclone-ro t-noallow; do
  rm -rf "$W"; mkdir -p "$W/u" "$W/k"; docker volume rm pgr-view >/dev/null 2>&1
  xs "docker volume create -d local -o type=overlay -o device=overlay -o o=lowerdir=$MNT/$v/master/originals,upperdir=$W/u,workdir=$W/k,$SAFE pgr-view"
  xs "docker run --rm -v pgr-view:/v alpine:3 sh -c 'find /v -type f | wc -l; find /v -type f -exec cat {} + | wc -c; rm /v/2023/02/IMG_0104.jpg && echo delete ok; echo x > /v/2023/02/NEW.jpg && echo create ok; echo x >> /v/2023/02/IMG_0102.jpg && echo change ok'"
  xs "docker run --rm -u 1000:1000 -v pgr-view:/v alpine:3 sh -c 'id -u; cat /v/2023/02/IMG_0103.jpg | wc -c'"
done
h "the same read by uid 1000 directly on the two mounts, no overlay"
for v in rclone-ro t-noallow; do xs "setpriv --reuid 1000 --regid 1000 --clear-groups ls $MNT/$v/master/originals"; done
h "nothing of this reached the NAS"
xs "ls $TREE/master/originals/2023/02 | grep -cE 'IMG_010[234].jpg'; ls $TREE/master/originals/2023/02 | grep -c NEW"
h "sequential read, 300 MB file (page cache dropped before each run)"
head -c 300M /dev/urandom > "$TREE/ovltest/big.bin"; kill -HUP $(pgrep -f "rclone mount pgnas:$TREE $MNT/rclone-ro "); sleep 1; mkdir -p "$W/tp"; ovl $MNT/rclone-ro/ovltest $W/tp $W/m
for p in "$TREE/ovltest/big.bin" "$MNT/rclone-ro/ovltest/big.bin" "$W/m/big.bin"; do sync; dropc 3; echo "${p#$PGLAB/}: $(dd if="$p" of=/dev/null bs=1M 2>&1 | tail -1)"; done
umount $W/m
docker volume rm pgr-view >/dev/null; rcumount t-noallow; rm -rf "$TREE/ovltest" "$W"
