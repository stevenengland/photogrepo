#!/bin/bash
# T16 filesystem matrix + T17 read performance
. /home/claude/photogrepo-lab/overlay/tools/lib.sh
r() { echo "\$ $*"; eval "$*" 2>&1; }
X=$LAB/lab/t16
cleanup16() {
  for m in $X/merged $X/low_fuse $X/up_fuse $X/low_robind $X/low_ext4 $X/low_ext4ro $X/low_tmpfs $X/up_ext4 $X/up_tmpfs; do
    mountpoint -q $m && { umount $m 2>/dev/null || fusermount3 -u $m 2>/dev/null; }; done
  pkill -f "passfs.py $X" 2>/dev/null; sleep 0.3
}
smoke() { # $1 lower-name $2 lowerdir $3 upper-name $4 upper-base  [extra opts]
  local ln=$1 L=$2 un=$3 UB=$4 opt=$5 res="" k
  rm -rf $UB/u $UB/w 2>/dev/null; mkdir -p $UB/u $UB/w 2>/dev/null
  dmesg -C; manifest $L > $X/low.before 2>/dev/null
  if ! mount -t overlay overlay -o lowerdir=$L,upperdir=$UB/u,workdir=$UB/w${opt:+,$opt} $X/merged 2>$X/err; then
    printf "%-22s %-12s MOUNT FAILED: %s | dmesg: %s\n" "lower=$ln" "upper=$un" "$(tr '\n' ' ' < $X/err | cut -c1-70)" "$(dmesg | grep -i overlay | sed 's/^\[[^]]*\] //' | tr '\n' ';')"; return; fi
  rm $X/merged/2024/IMG_1.jpg 2>>$X/err && [ ! -e $X/merged/2024/IMG_1.jpg ] && [ -c $UB/u/2024/IMG_1.jpg ] && res+="delete=ok(chr0:0) " || res+="delete=FAIL "
  echo NEW > $X/merged/2024/IMG_2.jpg 2>>$X/err && [ "$(cat $UB/u/2024/IMG_2.jpg 2>/dev/null)" = NEW ] && res+="overwrite=ok " || res+="overwrite=FAIL "
  echo n > $X/merged/2024/NEWFILE.jpg 2>>$X/err && [ -f $UB/u/2024/NEWFILE.jpg ] && res+="new=ok " || res+="new=FAIL "
  python3 -c "import os; os.rename('$X/merged/2024/IMG_3.jpg','$X/merged/2023/IMG_3.jpg')" 2>>$X/err && [ -c $UB/u/2024/IMG_3.jpg ] && [ -f $UB/u/2023/IMG_3.jpg ] && res+="rename=ok " || res+="rename=FAIL "
  rm -r $X/merged/2024/trip 2>>$X/err && mkdir $X/merged/2024/trip 2>>$X/err && [ -z "$(ls $X/merged/2024/trip)" ] && res+="rmdir+mkdir=ok " || res+="rmdir+mkdir=FAIL "
  k=$(python3 -c "import os; x=os.listxattr('$UB/u/2023/IMG_3.jpg'); print(','.join('%s[%d]'%(n,len(os.getxattr('$UB/u/2023/IMG_3.jpg',n))) for n in x) or 'none')" 2>&1)
  umount $X/merged
  manifest $L > $X/low.after 2>/dev/null; cmp -s $X/low.before $X/low.after && res+="lower=unchanged" || res+="lower=CHANGED"
  printf "%-22s %-12s %s | xattr on copied-up file: %s | dmesg: %s\n" "lower=$ln" "upper=$un" "$res" "$k" "$(dmesg | grep -i overlay | sed 's/^\[[^]]*\] //' | tr '\n' ';')"
}
t16() { cleanup16; rm -rf $X; mkdir -p $X/{merged,low_ext4,low_ext4ro,low_tmpfs,low_robind,low_fuse,low_plain,up_ext4,up_tmpfs,up_fuse,up_fuse_src,up_rootfs}
  echo "mkfs tools present: $(ls /usr/sbin/mkfs.* | xargs -n1 basename | tr '\n' ' ')"
  echo "kernel filesystems: $(grep -E 'xfs|btrfs|ext4|nfs|cifs|fuse$|tmpfs' /proc/filesystems | tr -s '\t\n' ' ')"
  for n in low_ext4 low_ext4ro up_ext4; do truncate -s 300M $LAB/img/$n.img; mkfs.ext4 -q -F $LAB/img/$n.img; done
  mount -o loop $LAB/img/low_ext4.img $X/low_ext4; mkdir $X/low_ext4/d; mk_lower $X/low_ext4/d
  mount -o loop $LAB/img/low_ext4ro.img $X/low_ext4ro; mkdir $X/low_ext4ro/d; mk_lower $X/low_ext4ro/d; umount $X/low_ext4ro; mount -o loop,ro $LAB/img/low_ext4ro.img $X/low_ext4ro
  mount -t tmpfs -o size=64m tmpfs $X/low_tmpfs; mkdir $X/low_tmpfs/d; mk_lower $X/low_tmpfs/d
  mkdir $X/low_plain/d; mk_lower $X/low_plain/d
  mount --bind $X/low_plain $X/low_robind; mount -o remount,ro,bind $X/low_robind
  (setsid python3 $T/passfs.py $X/low_plain $X/low_fuse ro > $LAB/logs/t16_fuse_lower.out 2>&1 &)
  mount -o loop $LAB/img/up_ext4.img $X/up_ext4
  mount -t tmpfs -o size=64m tmpfs $X/up_tmpfs
  (setsid python3 $T/passfs.py $X/up_fuse_src $X/up_fuse > $LAB/logs/t16_fuse_upper.out 2>&1 &)
  sleep 1.5
  echo "--- backends:"; grep " $X/" /proc/mounts | awk '{print $2, $3, $4}' | sed "s#$X/##" | cut -c1-110
  r "touch $X/low_ext4ro/d/x; touch $X/low_robind/d/x; touch $X/low_fuse/d/x"
  echo "--- matrix (smoke: mount, delete lower file, overwrite lower file, new file, rename lower file, rm -r + mkdir dir):"
  for up in "ext4-loop $X/up_ext4" "tmpfs $X/up_tmpfs" "rootfs-ext4 $X/up_rootfs"; do set -- $up
    smoke ext4-loop-rw $X/low_ext4/d $1 $2
    smoke ext4-loop-ro-mount $X/low_ext4ro/d $1 $2
    smoke ro-bind-mount $X/low_robind/d $1 $2
    smoke tmpfs $X/low_tmpfs/d $1 $2
    smoke FUSE-ro-passthrough $X/low_fuse/d $1 $2
  done
  smoke ext4-loop-rw $X/low_ext4/d FUSE $X/up_fuse
  echo "--- FUSE lower + userxattr inside unshare -Urm (container-like):"
  rm -rf $X/up_ext4/u $X/up_ext4/w; mkdir -p $X/up_ext4/u $X/up_ext4/w; export X
  r "unshare -Urm bash -c 'mount -t overlay overlay -o lowerdir=\$X/low_fuse/d,upperdir=\$X/up_ext4/u,workdir=\$X/up_ext4/w,userxattr \$X/merged; echo mount_rc=\$?; rm \$X/merged/2024/IMG_1.jpg; echo EDIT >> \$X/merged/2024/IMG_2.jpg; ls \$X/merged/2024 | tr \"\\n\" \" \"'"
  r "python3 $T/dumpupper.py $X/up_ext4/u"
  echo "--- FUSE lower: st_ino before/after copy-up/after remount (root, default options, upper=ext4-loop)"
  rm -rf $X/up_ext4/u $X/up_ext4/w; mkdir -p $X/up_ext4/u $X/up_ext4/w
  O="-o lowerdir=$X/low_fuse/d,upperdir=$X/up_ext4/u,workdir=$X/up_ext4/w"; S="stat -c %n:st_dev=%D:st_ino=%i"
  mount -t overlay overlay $O $X/merged; echo "lower(fuse): $($S $X/low_fuse/d/2024/IMG_1.jpg | sed "s#$X/##")"; echo "before copy-up: $($S $X/merged/2024/IMG_1.jpg | sed "s#$X/##")"
  chmod 600 $X/merged/2024/IMG_1.jpg; echo "after copy-up:  $($S $X/merged/2024/IMG_1.jpg | sed "s#$X/##")"; umount $X/merged
  mount -t overlay overlay $O $X/merged; echo "after remount:  $($S $X/merged/2024/IMG_1.jpg | sed "s#$X/##")"; umount $X/merged
  python3 $T/dumpupper.py $X/up_ext4/u | grep IMG_1
  cleanup16
  echo "--- cleanup check:"; grep -c " $X/" /proc/mounts; losetup -a | grep -c photogrepo
}
t17() { new_case t17; head -c 52428800 /dev/urandom > $C/lower/big.bin; sync; ovm; cd $C
  rd() { python3 -c "
import time,sys
t=time.perf_counter(); n=0
with open(sys.argv[1],'rb',buffering=0) as f:
    while True:
        b=f.read(1<<20)
        if not b: break
        n+=len(b)
dt=time.perf_counter()-t; print('%-18s %s  %d bytes in %.4f s = %.0f MB/s' % (sys.argv[1], sys.argv[2], n, dt, n/1048576/dt))" $1 "$2"; }
  for i in 1 2 3; do
    sync; echo 3 > /proc/sys/vm/drop_caches; rd lower/big.bin  "cold(run $i)"
    sync; echo 3 > /proc/sys/vm/drop_caches; rd merged/big.bin "cold(run $i)"
  done
  rd lower/big.bin "warm"; rd merged/big.bin "warm"; rd lower/big.bin "warm"; rd merged/big.bin "warm"
  echo "--- copy-up cost of the 50 MB file (cold cache): chmod through merged"
  sync; echo 3 > /proc/sys/vm/drop_caches; r "time chmod 600 merged/big.bin"; r "sync; echo 3 > /proc/sys/vm/drop_caches; time cp lower/big.bin $C/plain_copy.bin   # reference: plain cp of the same file"
  sync; echo 3 > /proc/sys/vm/drop_caches; rd merged/big.bin "cold, after copy-up (served from upper)"
  cd /; ovu; rm -f $C/plain_copy.bin
}
"$@"
