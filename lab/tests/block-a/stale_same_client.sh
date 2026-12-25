#!/bin/bash
# Block A, follow-up to stale_lower.sh: the production topology. ONE client holds two mounts of the same
# NAS directory: a rw mount (the reconciler writes through it) and a ro mount (lower of the views).
# After a change through the rw mount, what does the ro mount show, and what clears it?
#   sudo ./stale_same_client.sh
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env
D=$NASDISK/ext4/_stale; X=$PGLAB/scratch/_stale_mnt; RW=$NAS/nfs4-ext4/_stale
deleg() { cat /proc/fs/nfsd/clients/*/states 2>/dev/null | grep -c 'type: deleg'; }
show() { echo "listing=[$(ls $X/_stale/2024 2>&1 | tr '\n' ' ' | sed 's/ $//')] replaced=$(cat $X/_stale/2024/REPLACED.jpg 2>&1 | sed 's/.*: //')"; }
run() { # name, export path, mount options, action
  rm -rf $D; mkdir -p $D/2024 $X; echo OLD-1 > $D/2024/DELETED.jpg; echo OLD-2 > $D/2024/REPLACED.jpg; echo keep > $D/2024/KEEP.jpg
  mount -t nfs -o "$3" "127.0.0.1:$2" $X || { echo "$1 | mount failed"; return; }
  cat $X/_stale/2024/*.jpg >/dev/null; ls -la $X/_stale/2024 >/dev/null        # the view was in use: caches warm
  local d0; d0=$(deleg)
  rm $RW/2024/DELETED.jpg; echo NEW-2 > $RW/2024/REPLACED.tmp; mv $RW/2024/REPLACED.tmp $RW/2024/REPLACED.jpg; echo NEW-3 > $RW/2024/ADDED.jpg
  case $4 in drop2) sync; echo 2 > /proc/sys/vm/drop_caches;; drop3) sync; echo 3 > /proc/sys/vm/drop_caches;; remount) umount $X; mount -t nfs -o "$3" "127.0.0.1:$2" $X;; esac
  local s0; s0=$(show); sleep 40
  echo "$1 | $4 | delegations held before change: $d0 | t=0: $s0 | t=40s: $(show)"
  umount $X
}
echo "st_dev of the rw mount, of a ro mount of the same export, of the ro export: $(stat -c %d $NAS/nfs4-ext4) $(mount -t nfs4 -o ro,vers=4.2 127.0.0.1:$NASDISK/ext4 $X && stat -c %d $X; umount $X) $(stat -c %d $NAS/nfs4ro-ext4)"
echo "expected fresh state: listing=[ADDED.jpg KEEP.jpg REPLACED.jpg] replaced=NEW-2"
for act in none drop2 drop3 remount; do run "same export, second mount ro" "$NASDISK/ext4" ro,vers=4.2 $act; done
for act in none drop2; do run "separate ro export of the same directory (lab topology)" "$NASDISK_RO/ext4" ro,vers=4.2 $act; done
run "same export, ro, actimeo=0" "$NASDISK/ext4" ro,vers=4.2,actimeo=0 none
run "same export, ro, lookupcache=none" "$NASDISK/ext4" ro,vers=4.2,lookupcache=none none
run "same export, ro, noac" "$NASDISK/ext4" ro,vers=4.2,noac none
run "same export, ro, NFSv3" "$NASDISK/ext4" ro,vers=3,nolock none 2>/dev/null
echo "--- the same with leases (and so NFSv4 delegations) disabled on the server: fs.leases-enable=0"
old=$(cat /proc/sys/fs/leases-enable); echo 0 > /proc/sys/fs/leases-enable
run "same export, second mount ro, server without delegations" "$NASDISK/ext4" ro,vers=4.2 none
echo "$old" > /proc/sys/fs/leases-enable
rm -rf $D; rmdir $X 2>/dev/null
