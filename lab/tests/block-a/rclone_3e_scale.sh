#!/bin/bash
# rclone 3e: rough cost with a larger library: 20000 small files in 400 directories.
#   sudo ./rclone_3e_scale.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"; D=$TREE/scale; rm -rf "$D" "$W"
python3 -c "
import os
for d in range(400):
    p='$D/y%02d/d%03d' % (d//20, d); os.makedirs(p)
    for f in range(50): open(p+'/IMG_%05d.jpg' % f,'w').write('x'*200)"
chown -R $SMB_USER: "$D"
el() { local s=$(date +%s%N); "$@" >/dev/null; echo "$(( ($(date +%s%N)-s)/1000000 )) ms"; }
for a in 1s 0s; do S=$PGLAB/scratch/rclone-scale.sock; rm -f "$S"
  rcmount t-sc --allow-other --read-only --dir-cache-time 87600h --attr-timeout $a --rc --rc-no-auth --rc-addr "unix://$S" >/dev/null; P=$(pgrep -f "rclone mount pgnas:$TREE $MNT/t-sc ")
  echo; echo "--- --attr-timeout $a"
  echo "  rc vfs/refresh recursive, first time (everything listed on the NAS): $(el rclone rc --unix-socket "$S" vfs/refresh dir=scale recursive=true)"
  echo "  the same again (what a periodic check for foreign changes costs):    $(el rclone rc --unix-socket "$S" vfs/refresh dir=scale recursive=true)"
  echo "  rc vfs/refresh of one directory:                                    $(el rclone rc --unix-socket "$S" vfs/refresh dir=scale/y00/d000)"
  ovl "$MNT/t-sc/scale" "$W" "$W/m"
  echo "  view: find with size of all files, first / second time:             $(el find "$W/m" -type f -size +0 -printf '%s\n') / $(el find "$W/m" -type f -size +0 -printf '%s\n')"
  echo "  view: read 2000 files:                                              $(el sh -c "cat $W/m/y00/*/* $W/m/y01/*/*")"
  echo "  rclone memory: $(($(awk '/VmRSS/{print $2}' /proc/$P/status)/1024)) MB"
  umount "$W/m"; rcumount t-sc
done; rm -rf "$D" "$W" "$PGLAB/scratch/rclone-scale.sock"
