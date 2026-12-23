#!/bin/bash
# Criterion 6 probe: files ADDED to the master while a view is mounted and in use. The kernel
# documentation calls changes to a mounted overlay's lower "undefined". What happens here?
#   sudo ./live_add.sh
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env
D=$NASDISK/ext4/_live; RW=$NAS/nfs4-ext4/_live; RO=$NAS/nfs4ro-ext4/_live; U=$LOCAL/ext4/_live; M=$PGLAB/scratch/_live_merged
see() { local r=""; for f in pure/NEW.jpg merged/NEW.jpg newdir/NEW.jpg; do [ "$(cat $M/$f 2>/dev/null)" = new ] && r="$r yes" || r="$r NO"; done
        echo "$r | listing of pure/: [$(ls $M/pure | tr '\n' ' ' | sed 's/ $//')] | of merged/: [$(ls $M/merged | tr '\n' ' ' | sed 's/ $//')]"; }
run() { # label, mount options of the ro NFS mount ("" = the lab's permanent ro mount), action
  local lower=$RO X=$PGLAB/scratch/_live_mnt
  rm -rf $D $U; mkdir -p $D/pure $D/merged $U/upper $U/work $M $X; echo a > $D/pure/A.jpg; echo b > $D/merged/B.jpg
  if [ -n "$2" ]; then mount -t nfs -o "$2" 127.0.0.1:$NASDISK_RO/ext4 $X; lower=$X/_live; fi
  mount -t overlay overlay -o lowerdir=$lower,upperdir=$U/upper,workdir=$U/work,xino=off,index=off,metacopy=off,redirect_dir=nofollow $M
  echo x > $M/merged/APP.jpg                                  # the app wrote here: merged/ now exists in both layers
  ls -la $M $M/pure $M/merged >/dev/null; cat $M/*/*.jpg >/dev/null    # the app is using the view
  echo new > $RW/pure/NEW.jpg; echo new > $RW/merged/NEW.jpg; mkdir $RW/newdir; echo new > $RW/newdir/NEW.jpg   # ingest while mounted
  [ "$3" = drop2 ] && { sync; echo 2 > /proc/sys/vm/drop_caches; }
  local s0; s0=$(see); sleep 45
  echo "$1 | $3 | at once:$s0"
  echo "$1 | $3 | after 45 s:$(see)"
  umount $M; [ -n "$2" ] && umount $X
}
echo "columns: new file visible in (lower-only dir, dir that also exists in the write layer, new dir)"
run "NFS v4.2 default" "" none
run "NFS v4.2 default" "" drop2
run "NFS v4.2 lookupcache=none" ro,vers=4.2,lookupcache=none none
run "NFS v3 default" ro,vers=3,nolock none
dmesg --since "7 min ago" | grep -i overlayfs | sed -E 's/^\[[^]]*\] /kernel log: /' | sort | uniq -c
rm -rf $D $U; rmdir $M $PGLAB/scratch/_live_mnt 2>/dev/null
