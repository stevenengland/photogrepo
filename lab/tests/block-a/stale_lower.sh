#!/bin/bash
# Note: "remount-nas" remounts only this test's mount point; the lab's permanent mounts of the same
# export stay mounted, and the kernel shares one superblock (and its cache) per export.
# Block A follow-up: the master is changed on the NAS side while the app host keeps its
# NFS/SMB mount. How long does a freshly mounted overlay show the OLD state, and what clears it?
#   ./stale_lower.sh            runs every variant; needs root (sudo)
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env
D=$NASDISK/ext4/_stale                     # server side ("on the NAS")
U=$LOCAL/ext4/_stale; M=$PGLAB/scratch/_stale_merged; X=$PGLAB/scratch/_stale_mnt
CRED=$SMB_CRED
mnt() { # variant -> mounts the export at $X
  case $1 in
    nfs4-default)        mount -t nfs4 -o ro,vers=4.2 127.0.0.1:$NASDISK_RO/ext4 $X ;;
    nfs4-actimeo0)       mount -t nfs4 -o ro,vers=4.2,actimeo=0 127.0.0.1:$NASDISK_RO/ext4 $X ;;
    nfs4-lookupcache-none) mount -t nfs4 -o ro,vers=4.2,lookupcache=none 127.0.0.1:$NASDISK_RO/ext4 $X ;;
    nfs4-noac)           mount -t nfs4 -o ro,vers=4.2,noac,lookupcache=none 127.0.0.1:$NASDISK_RO/ext4 $X ;;
    nfs3-default)        mount -t nfs -o ro,vers=3,nolock 127.0.0.1:$NASDISK_RO/ext4 $X ;;
    smb-default)         mount -t cifs -o ro,vers=3.1.1,credentials=$CRED //127.0.0.1/pg-ext4-ro $X ;;
    smb-actimeo0)        mount -t cifs -o ro,vers=3.1.1,credentials=$CRED,actimeo=0 //127.0.0.1/pg-ext4-ro $X ;;
    smb-cache-none)      mount -t cifs -o ro,vers=3.1.1,credentials=$CRED,cache=none,actimeo=0 //127.0.0.1/pg-ext4-ro $X ;;
    smb-nohandlecache)   mount -t cifs -o ro,vers=3.1.1,credentials=$CRED,nohandlecache //127.0.0.1/pg-ext4-ro $X ;;
    smb-nohandlecache-actimeo0) mount -t cifs -o ro,vers=3.1.1,credentials=$CRED,nohandlecache,actimeo=0 //127.0.0.1/pg-ext4-ro $X ;;
    nfs4-same-export-ro) mount -t nfs4 -o ro,vers=4.2 127.0.0.1:$NASDISK/ext4 $X ;;   # second mount of the export the service writes through
  esac
}
ovm() { mount -t overlay overlay -o lowerdir=$X/_stale,upperdir=$U/upper,workdir=$U/work,xino=off,index=off,metacopy=off,redirect_dir=off $M; }
state() { # prints what the merged view shows for the three changes
  local del repl add
  [ -e $M/2024/DELETED.jpg ] && del=STILL-LISTED || del=gone
  repl=$(cat $M/2024/REPLACED.jpg 2>&1 | tr -d '\n'); case "$repl" in NEW*) repl=new;; OLD*) repl=OLD-CONTENT;; *) repl="ERROR(${repl##*: })";; esac
  [ -e $M/2024/ADDED.jpg ] && add=visible || add=MISSING
  ls $M/2024 2>/dev/null | grep -q DELETED && del="$del+in-listing"
  echo "deleted=$del replaced=$repl added=$add"
}
prep() { rm -rf $D $U; mkdir -p $D/2024 $U/upper $U/work $M $X; echo OLD-1 > $D/2024/DELETED.jpg; echo OLD-2 > $D/2024/REPLACED.jpg; echo keep > $D/2024/KEEP.jpg; }
CH=$D   # where the change is made: on the NAS disk, or through the service's rw mount
change() { local D=$CH; rm $D/2024/DELETED.jpg; echo NEW-2 > $D/2024/REPLACED.tmp; mv $D/2024/REPLACED.tmp $D/2024/REPLACED.jpg; echo NEW-3 > $D/2024/ADDED.jpg; }

echo "variant | action between NAS-side change and overlay mount | merged view right after mount | after 5 s | after 35 s | after 65 s"
for v in ${VARIANTS:-nfs4-default nfs4-actimeo0 nfs4-lookupcache-none nfs4-noac nfs3-default smb-default smb-actimeo0 smb-cache-none smb-nohandlecache smb-nohandlecache-actimeo0 nfs4-same-export-ro}; do
  for act in none drop-caches remount-nas; do
    CH=$D; [ $v = nfs4-same-export-ro ] && CH=$NAS/nfs4-ext4/_stale
    case "$v/$act" in nfs4-actimeo0/drop-caches|nfs4-actimeo0/remount-nas|nfs4-lookupcache-none/*|nfs4-noac/drop-caches|nfs4-noac/remount-nas|smb-nohandlecache*/drop-caches|smb-nohandlecache*/remount-nas|nfs4-same-export-ro/drop-caches|nfs4-same-export-ro/remount-nas|smb-actimeo0/drop-caches|smb-actimeo0/remount-nas|smb-cache-none/drop-caches|smb-cache-none/remount-nas) [ "$act" != none ] && continue;; esac
    prep; mnt $v || { echo "$v | mount failed"; continue; }
    ovm; cat $M/2024/*.jpg >/dev/null; ls -la $M/2024 >/dev/null; umount $M      # the app used the view: caches are warm
    change                                                                          # the refresh: NAS-side change while the view is unmounted
    case $act in
      drop-caches) sync; echo 3 > /proc/sys/vm/drop_caches ;;
      remount-nas) umount $X; mnt $v ;;
    esac
    ovm; s0=$(state); sleep 5; s5=$(state); sleep 30; s35=$(state); sleep 30; s65=$(state)
    echo "$v | $act | $s0 | $s5 | $s35 | $s65"
    umount $M; umount $X
  done
done
rm -rf $D $U; rmdir $M $X 2>/dev/null
