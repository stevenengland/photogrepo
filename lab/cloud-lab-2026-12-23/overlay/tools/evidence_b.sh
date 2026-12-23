#!/bin/bash
# Evidence collection T10-T13
. /home/claude/photogrepo-lab/overlay/tools/lib.sh
r() { echo "\$ $*"; eval "$*" 2>&1; }
ino() { stat -c '%-28n st_dev=%D st_ino=%i' "$@"; }

t10() {
  echo "--- (A) lower+upper on the SAME filesystem (xino default: $(cat /sys/module/overlay/parameters/xino_auto))"
  new_case t10; ovm; cd $C
  r "ino lower/2024/IMG_1.jpg lower/2024"; r "ino merged/2024/IMG_1.jpg merged/2024   # before copy-up"
  r "chmod 600 merged/2024/IMG_1.jpg  # forces copy-up"; r "ino upper/2024/IMG_1.jpg"; r "ino merged/2024/IMG_1.jpg merged/2024   # after copy-up"
  cd /; ovu; ovm; cd $C; r "ino merged/2024/IMG_1.jpg merged/2024   # after umount+remount"
  r "ls -i merged/2024 | head -3   # d_ino from readdir"
  cd /; ovu
  for xo in "" "xino=on"; do
    echo "--- (B) lower on a DIFFERENT filesystem (loop ext4), upper on root fs, options: '${xo:-default}'"
    C=$LAB/lab/t10x; umount $C/merged 2>/dev/null; umount $C/lower 2>/dev/null; rm -rf $C; mkdir -p $C/{lower,upper,work,merged}
    truncate -s 300M $LAB/img/t10.img; mkfs.ext4 -q -F $LAB/img/t10.img; mount -o loop $LAB/img/t10.img $C/lower; mk_lower $C/lower
    ovm $xo; cd $C; grep " $C/merged " /proc/mounts | grep -o 'xino=[a-z]*' 
    r "ino lower/2024/IMG_1.jpg lower/2024"; r "ino merged/2024/IMG_1.jpg merged/2024 merged  # before copy-up"
    r "chmod 600 merged/2024/IMG_1.jpg"; r "ino upper/2024/IMG_1.jpg"; r "ino merged/2024/IMG_1.jpg merged/2024  # after copy-up"
    cd /; ovu; ovm $xo; cd $C; r "ino merged/2024/IMG_1.jpg merged/2024  # after umount+remount"
    cd /; ovu; ovm $xo; cd $C; r "ino merged/2023/old.jpg merged/2023 merged/2024/trip merged/2024 merged/2024/IMG_1.jpg # 2nd remount, different lookup order"
    cd /; ovu; umount $C/lower
  done
  dmesg | grep -i overlay | tail -5
}

t11() { new_case t11; dmesg -C; ovm; cd $C
  echo "--- phase 1: app activity through merged"
  r "rm merged/2024/IMG_1.jpg"; r "head -c 3000 /dev/urandom > merged/2024/NEW_1.jpg"; r "echo EDIT >> merged/2024/IMG_3.jpg"
  r "ino merged/2024/NEW_1.jpg   # inode of the new file while it lives in upper"
  r "python3 $T/dumpupper.py upper"
  cd /; r "umount $C/merged"; cd $C
  echo "--- phase 2: offline 'apply' by the service (overlay NOT mounted)"
  r "head -c 2000 /dev/urandom > lower/2024/ADDED_OFFLINE.jpg; mkdir lower/2026; echo y > lower/2026/x.jpg   # new files in lower"
  r "rm lower/2024/IMG_1.jpg && rm upper/2024/IMG_1.jpg       # apply delete: remove lower file + its whiteout"
  r "cp -p upper/2024/NEW_1.jpg lower/2024/NEW_1.jpg && rm upper/2024/NEW_1.jpg   # ingest new file into lower, drop from upper"
  r "sha256sum lower/2024/NEW_1.jpg lower/2024/ADDED_OFFLINE.jpg | cut -c1-16,65-"
  r "python3 $T/dumpupper.py upper"
  echo "--- phase 3: remount with the same upper/work"
  cd /; r "mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work $C/merged; echo mount rc=\$?"; cd $C
  r "ls -la merged merged/2024 merged/2026"
  r "sha256sum merged/2024/NEW_1.jpg merged/2024/ADDED_OFFLINE.jpg | cut -c1-16,65-"
  r "ino merged/2024/NEW_1.jpg   # inode after it was moved from upper into lower"
  r "tail -c 5 merged/2024/IMG_3.jpg   # pending modification still served from upper"
  r "test -e merged/2024/IMG_1.jpg; echo 'IMG_1 exists rc='\$?"
  r "echo more >> merged/2024/ADDED_OFFLINE.jpg && rm merged/2026/x.jpg && ls merged/2026 | wc -l   # view still writable"
  r "find merged -type f | sort | xargs cat > /dev/null; echo read-all rc=\$?"
  r "dmesg | grep -v 'EXT4-fs\\|loop'"
  cd /; ovu
  echo "--- variant: fully cleaned upper (rm -rf upper/* work/*) then remount"
  rm -rf $C/upper/* $C/work/*; ovm; r "ls $C/merged/2024; dmesg | grep -ci overlay"; ovu
}

t12() { dmesg -C
  echo "--- (a) lower file deleted offline while upper still holds a copy-up of it"
  new_case t12a; ovm; cd $C; r "echo EDIT >> merged/2024/IMG_1.jpg"; cd /; ovu; cd $C
  r "rm lower/2024/IMG_1.jpg"; cd /; ovm; cd $C
  r "ls -la merged/2024/IMG_1.jpg; tail -c 5 merged/2024/IMG_1.jpg"; r "python3 $T/dumpupper.py upper | grep IMG_1"
  cd /; ovu
  echo "--- (b) stale whiteout: name no longer in lower; then a NEW lower file re-uses the name"
  new_case t12b; ovm; cd $C; r "rm merged/2024/IMG_1.jpg"; cd /; ovu; cd $C
  r "rm lower/2024/IMG_1.jpg   # whiteout intentionally left in upper"; cd /; ovm; cd $C
  r "ls merged/2024"; r "ls -la upper/2024"; cd /; ovu; cd $C
  r "echo BRAND_NEW_PHOTO > lower/2024/IMG_1.jpg   # later a different photo gets this name in lower"; cd /; ovm; cd $C
  r "ls merged/2024; cat merged/2024/IMG_1.jpg"
  cd /; ovu
  echo "--- (c) lower file replaced offline (new inode, different content), upper holds nothing for it"
  new_case t12c; ovm; cd $C; r "sha256sum merged/2024/IMG_2.jpg | cut -c1-16"; r "touch merged/2024/OTHER.jpg  # upper/2024 exists, but nothing for IMG_2"; cd /; ovu; cd $C
  r "head -c 5000 /dev/urandom > lower/2024/IMG_2.tmp && mv lower/2024/IMG_2.tmp lower/2024/IMG_2.jpg; sha256sum lower/2024/IMG_2.jpg | cut -c1-16"
  cd /; ovm; cd $C; r "sha256sum merged/2024/IMG_2.jpg | cut -c1-16; stat -c %s merged/2024/IMG_2.jpg"
  cd /; ovu
  echo "--- (c2) lower file replaced offline while upper DOES hold a copy-up (metadata-only change) of the old version"
  new_case t12c2; ovm; cd $C; r "chmod 600 merged/2024/IMG_2.jpg"; cd /; ovu; cd $C
  r "echo NEW_MASTER_VERSION > lower/2024/IMG_2.jpg"; cd /; ovm; cd $C
  r "stat -c '%s bytes' merged/2024/IMG_2.jpg; cmp merged/2024/IMG_2.jpg upper/2024/IMG_2.jpg && echo 'merged serves the STALE upper copy; new lower version is hidden'"
  cd /; ovu
  echo "--- (d) opaque dir in upper (delete+recreate dir), then files added to that lower dir offline"
  new_case t12d; ovm; cd $C; r "rm -r merged/2024/trip && mkdir merged/2024/trip"; cd /; ovu; cd $C
  r "echo z > lower/2024/trip/c_added_offline.jpg"; cd /; ovm; cd $C
  r "ls -la merged/2024/trip"; r "python3 $T/dumpupper.py upper | grep trip"
  cd /; ovu
  echo "--- (e) lower directory removed offline while upper has whiteouts/copy-ups inside it"
  new_case t12e; ovm; cd $C; r "rm merged/2024/trip/a.jpg; echo E >> merged/2024/trip/b.jpg"; cd /; ovu; cd $C
  r "rm -r lower/2024/trip"; cd /; ovm; cd $C
  r "ls -la merged/2024/trip"
  cd /; ovu
  r "dmesg | grep -v 'EXT4-fs\\|loop'"
}

t13() { new_case t13; dmesg -C; ovm; cd $C
  r "ls merged/2024; cat merged/2024/IMG_2.jpg.xmp   # populate dcache/readdir cache"
  r "echo ONLINE > lower/2024/ONLINE_ADDED.jpg        # add directly to lower while mounted"
  r "echo sidecar-CHANGED-ONLINE > lower/2024/IMG_2.jpg.xmp   # modify in place"
  r "rm lower/2024/IMG_3.jpg                           # remove directly from lower"
  r "ls merged/2024"; r "cat merged/2024/ONLINE_ADDED.jpg"; r "cat merged/2024/IMG_2.jpg.xmp"; r "cat merged/2024/IMG_3.jpg | wc -c"
  r "echo ONLINE2 > lower/2023/ONLINE_ADDED2.jpg; ls merged/2023   # dir never listed before"
  r "echo 2 > /proc/sys/vm/drop_caches; ls merged/2024"
  r "touch merged/2024/x && ls merged/2024   # after a change through merged (dir cache invalidated)"
  r "dmesg | grep -v 'EXT4-fs\\|loop'"
  cd /; ovu
}
t13b() { new_case t13b; dmesg -C; ovm; cd $C
  echo "--- variant: cached dentries / merged directory / replace-by-rename in lower while mounted"
  r "touch merged/2024/y; ls merged/2024 | tr '\n' ' '   # 2024 is now a MERGED dir (exists in upper and lower)"
  r "cat merged/2024/IMG_2.jpg.xmp; cat merged/2023/old.jpg | wc -c   # dentries now cached"
  r "echo REPLACED-BY-RENAME > lower/2024/tmpx && mv lower/2024/tmpx lower/2024/IMG_2.jpg.xmp   # atomic replace (new inode) directly in lower"
  r "rm lower/2023/old.jpg; echo ONLINE > lower/2024/ONLINE_ADDED.jpg"
  r "cat merged/2024/IMG_2.jpg.xmp   # by path, right after the replace"
  r "cat merged/2023/old.jpg | wc -c   # file removed from lower, dentry was cached"
  r "ls merged/2024 | tr '\n' ' '; ls merged/2023 | tr '\n' ' '"
  r "stat -c '%n %s' merged/2024/ONLINE_ADDED.jpg"
  r "echo 2 > /proc/sys/vm/drop_caches; cat merged/2024/IMG_2.jpg.xmp; cat merged/2023/old.jpg | wc -c; ls merged/2024 | tr '\n' ' '"
  r "dmesg | grep -v 'EXT4-fs\\|loop\\|drop_caches'"
  cd /; ovu
}
t10c() {
  S='stat -c %n:st_dev=%D:st_ino=%i'
  echo "--- (C1) -o userxattr inside unshare -Urm (lower+upper on the same fs)"
  new_case t10u; export C
  unshare -Urm bash -c 'S="stat -c %n:st_dev=%D:st_ino=%i"; O="-o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work,userxattr"; cd $C; mount -t overlay overlay $O merged; echo "lower:          $($S lower/2024/IMG_1.jpg)"; echo "before copy-up: $($S merged/2024/IMG_1.jpg)"; chmod 600 merged/2024/IMG_1.jpg; echo "upper:          $($S upper/2024/IMG_1.jpg)"; echo "after copy-up:  $($S merged/2024/IMG_1.jpg)"; umount merged; mount -t overlay overlay $O merged; echo "after remount:  $($S merged/2024/IMG_1.jpg)"; umount merged' 2>&1
  python3 $T/dumpupper.py $C/upper | grep IMG_1
  echo "--- (C2) -o userxattr as real root (initial user namespace)"
  new_case t10v; ovm userxattr; cd $C
  echo "lower:          $($S lower/2024/IMG_1.jpg)"; echo "before copy-up: $($S merged/2024/IMG_1.jpg)"; chmod 600 merged/2024/IMG_1.jpg; echo "upper:          $($S upper/2024/IMG_1.jpg)"; echo "after copy-up:  $($S merged/2024/IMG_1.jpg)"
  cd /; ovu; ovm userxattr; cd $C; echo "after remount:  $($S merged/2024/IMG_1.jpg)"; cd /; ovu
  python3 $T/dumpupper.py $C/upper | grep IMG_1
}
"$@"
