#!/bin/bash
# Evidence collection T14, T15
. /home/claude/photogrepo-lab/overlay/tools/lib.sh
r() { echo "\$ $*"; eval "$*" 2>&1; }
t14() { new_case t14; ovm; cd $C
  touch merged/2024/.seed   # make sure upper/2024 exists so it can be watched
  r "python3 $T/inotify_probe.py $C"
  cd /; ovu
}
ACTIONS='cd $C; rm merged/2024/IMG_1.jpg; echo rc_delete=$?; rm -r merged/2024/trip; mkdir merged/2024/trip; echo rc_recreate_dir=$?; echo EDIT >> merged/2024/IMG_2.jpg; echo rc_append=$?; python3 -c "import os; os.rename(\"merged/2024/IMG_3.jpg\",\"merged/2024/IMG_3_ren.jpg\")"; echo rc_rename=$?; echo n > merged/2024/NEW.jpg; echo rc_new=$?;echo "merged/2024: $(ls merged/2024 | tr "\n" " ")  merged/2024/trip: $(ls merged/2024/trip | tr "\n" " ")"'
t15() { dmesg -C
  echo "ACTIONS run inside each namespace = $ACTIONS"
  echo "=== (A) root -> unshare -Urm (new user+mount namespace, uid 0 mapped to 0), WITHOUT userxattr"
  new_case t15a; export C T
  r "unshare -Urm bash -c 'cat /proc/self/uid_map; mount -t overlay overlay -o lowerdir=\$C/lower,upperdir=\$C/upper,workdir=\$C/work \$C/merged; echo mount_rc=\$?; grep \" \$C/merged \" /proc/mounts | grep -o \"uuid=[a-z]*\"; $ACTIONS'"
  echo "--- upper as seen from the host afterwards:"; du_upper; lower_check
  r "dmesg | grep -i overlay"; dmesg -C
  echo "=== (B) root -> unshare -Urm, WITH -o userxattr"
  new_case t15b; export C T
  r "unshare -Urm bash -c 'mount -t overlay overlay -o lowerdir=\$C/lower,upperdir=\$C/upper,workdir=\$C/work,userxattr \$C/merged; echo mount_rc=\$?; grep \" \$C/merged \" /proc/mounts | grep -o userxattr; $ACTIONS'"
  echo "--- upper as seen from the host afterwards:"; du_upper; lower_check
  r "dmesg | grep -i overlay"; dmesg -C
  echo "=== (C) genuinely unprivileged user (nobody, uid 65534) -> unshare -Urm, WITH -o userxattr"
  new_case t15c; chown -R nobody:nogroup $C; export C T
  r "setpriv --reuid=65534 --regid=65534 --clear-groups unshare -Urm bash -c 'id -u; cat /proc/self/uid_map; mount -t overlay overlay -o lowerdir=\$C/lower,upperdir=\$C/upper,workdir=\$C/work,userxattr \$C/merged; echo mount_rc=\$?; $ACTIONS'"
  echo "--- upper as seen from the host afterwards:"; du_upper
  r "dmesg | grep -i overlay"; dmesg -C
  echo "=== (D) same unprivileged user WITHOUT a user namespace (plain mount)"
  r "setpriv --reuid=65534 --regid=65534 --clear-groups mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work,userxattr $C/merged; echo mount_rc=\$?"
  echo "=== (E) root WITHOUT CAP_SYS_ADMIN (stand-in for Docker's default capability set), no userns"
  new_case t15e
  r "capsh --drop=cap_sys_admin -- -c 'mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work $C/merged; echo mount_rc=\$?'"
  r "capsh --drop=cap_sys_admin -- -c 'unshare -Urm bash -c \"mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work,userxattr $C/merged; echo mount_in_userns_rc=\\\$?; ls $C/merged\"'"
  echo "=== (F) upperdir located on another overlayfs (= container rootfs on overlay2 without a volume)"
  new_case t15f; ovm; mkdir -p $C/merged/inner/{l,u,w,m}; echo f > $C/merged/inner/l/f
  r "mount -t overlay overlay -o lowerdir=$C/merged/inner/l,upperdir=$C/merged/inner/u,workdir=$C/merged/inner/w $C/merged/inner/m; echo mount_rc=\$?"
  r "dmesg | grep -i overlay"; dmesg -C
  umount $C/merged/inner/m 2>/dev/null
  mkdir -p $C/outer/{u,w,m}
  r "mount -t overlay overlay -o lowerdir=$C/merged/2024,upperdir=$C/outer/u,workdir=$C/outer/w $C/outer/m; echo 'overlay-as-LOWER mount_rc='\$?; ls $C/outer/m | head -3"
  umount $C/outer/m 2>/dev/null; ovu
  echo "=== (G) can the kernel READ the alternative xattr-whiteout format (regular 0-byte file + overlay.whiteout xattr in a dir marked overlay.opaque=x) in a lower layer?"
  new_case t15g; mkdir -p $C/mid/2024; : > $C/mid/2024/IMG_1.jpg
  python3 -c "import os; os.setxattr('$C/mid/2024','trusted.overlay.opaque',b'x'); os.setxattr('$C/mid/2024/IMG_1.jpg','trusted.overlay.whiteout',b'')"
  r "python3 $T/dumpupper.py $C/mid"
  r "mount -t overlay overlay -o lowerdir=$C/mid:$C/lower,upperdir=$C/upper,workdir=$C/work $C/merged; echo mount_rc=\$?; ls $C/merged/2024"
  umount $C/merged
  r "dmesg | grep -i overlay"
}
"$@"
