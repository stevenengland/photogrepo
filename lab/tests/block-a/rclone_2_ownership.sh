#!/bin/bash
# rclone 2: who may write into the view when rclone shows every master file as root:root 0755/0644?
# App containers as uid 0 and uid 1000, then an unprivileged LXC container (Incus pgb-lxc).
#   sudo ./rclone_2_ownership.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"
O=own; D=$TREE/$O; rm -rf "$D" "$W"; mkdir -p "$D/dir/deep" "$D/dir2" "$W"; echo d > "$D/dir/deep/g"; for i in $(seq 9); do echo "orig $i" > "$D/dir/f$i"; echo "orig $i" > "$D/dir2/f$i"; done; chown -R $SMB_USER: "$D"
before=$(cd "$D" && find . -type f -exec sha256sum {} + | sort | sha256sum)
ACT='cd $V; id -u; ls -ln dir | grep f9 | cut -c1-34
t() { d=$1; shift; e=$("$@" 2>&1) && echo "$d: ok" || echo "$d: REFUSED ($(echo "$e" | sed "s/.*: //" | head -1))"; }
t delete rm -f dir/f$N; t create sh -c "echo x > dir/new$N"; t overwrite sh -c "echo x > dir/f$((N+1))"; t append sh -c "echo x >> dir/f$((N+2))"; t mkdir mkdir dir/sub$N; t "delete a directory" sh -c "ls dir/deep >/dev/null && rm -r dir/deep"'
vol() { rm -rf "$W/$2"; mkdir -p "$W/$2/u" "$W/$2/k"; [ -n "${3:-}" ] && chown "$3" "$W/$2/u"; docker volume rm pgr-own >/dev/null 2>&1; docker volume create -d local -o type=overlay -o device=overlay -o "o=lowerdir=$1,upperdir=$W/$2/u,workdir=$W/$2/k,$SAFE" pgr-own >/dev/null; }
app() { echo "\$ docker run -u $1 -v <view>:/v alpine:3 <delete, create, overwrite, append, mkdir, delete dir>"; docker run --rm -u "$1" -e V=/v -e N=1 -v pgr-own:/v alpine:3 sh -c "$ACT" 2>&1 | sed 's/^/  /'; }

h "A default mount (root:root 0755/0644), Docker"
kill -HUP $(pgrep -f "rclone mount pgnas:$TREE $MNT/rclone-ro "); sleep 1
vol $MNT/rclone-ro/$O a; app 0:0; vol $MNT/rclone-ro/$O a2 1000:1000; echo "write layer root owned by 1000:1000:"; app 1000:1000
h "B mount with --uid 1000 --gid 1000 --umask 022, Docker"
rcmount t-uid --read-only --allow-other --uid 1000 --gid 1000 --umask 022
vol $MNT/t-uid/$O b; app 0:0; vol $MNT/t-uid/$O b2 1000:1000; app 1000:1000
h "C mount with --umask 000 (0777/0666, still root:root), Docker"
rcmount t-um --read-only --allow-other --umask 000
vol $MNT/t-um/$O c 1000:1000; app 1000:1000
kill -HUP $(pgrep -f "rclone mount pgnas:$TREE $MNT/rclone-rw "); sleep 1
h "D does the raw rw mount protect files from other local users? (0644 root:root shown, no overlay)"
xs "ls -ln $MNT/rclone-rw/$O/dir2/ | sed -n 2p | cut -c1-40; grep ' $MNT/rclone-rw ' /proc/mounts | grep -o default_permissions || echo 'mount option default_permissions: absent'"
xs "setpriv --reuid 1000 --regid 1000 --clear-groups sh -c 'echo changed > $MNT/rclone-rw/$O/dir2/f9; rm $MNT/rclone-rw/$O/dir2/f8'"
xs "cat $D/dir2/f9; ls $D/dir2 | tr '\n' ' '"
echo "orig 9" > "$D/dir2/f9"; echo "orig 8" > "$D/dir2/f8"; chown $SMB_USER: "$D/dir2/"*
kill -HUP $(pgrep -f "rclone mount pgnas:$TREE $MNT/rclone-rw "); rcmount t-dp --allow-other --default-permissions
xs "setpriv --reuid 1000 --regid 1000 --clear-groups sh -c 'echo changed > $MNT/t-dp/$O/dir2/f9; rm -f $MNT/t-dp/$O/dir2/f8'"

h "E unprivileged LXC container (container root = host uid 1000000)"
C=pgb-lxc; I=incus
rcmount t-lxc --read-only --allow-other --uid 1001000 --gid 1001000 --umask 022
rcmount t-lxc0 --read-only --allow-other --uid 1000000 --gid 1000000 --umask 022
rcmount t-lxcna --read-only --uid 1000000 --gid 1000000
mkdir -p "$W/lxc"; chown 1000000:1000000 "$W/lxc"
$I config device add $C rcw disk source="$W/lxc" path=/rcw >/dev/null
for v in "rclone-ro:default mount, root:root on the host" "t-lxc0:--uid/--gid 1000000 (container root)" "t-lxc:--uid/--gid 1001000 (uid 1000 in the container)"; do
  m=${v%%:*}; echo; echo "--- ${v#*:}"
  $I config device add $C rcl disk source="$MNT/$m/$O" path=/rcl readonly=true 2>&1 | grep -iE 'error|fail' | cut -c1-200
  for u in 0 1000; do
    $I exec $C -- sh -c "rm -rf /rcw/$m-$u; mkdir -p /rcw/$m-$u/u /rcw/$m-$u/k /rcm; chown $u:$u /rcw/$m-$u/u; mount -t overlay overlay -o lowerdir=/rcl,upperdir=/rcw/$m-$u/u,workdir=/rcw/$m-$u/k,userxattr,$SAFE /rcm" 2>&1 | head -2 | sed 's/^/  /'
    echo "  app uid $u in the container:"; $I exec $C --user $u --env V=/rcm --env N=1 -- sh -c "$ACT" 2>&1 | sed 's/^/    /'
    $I exec $C -- umount /rcm 2>&1 | sed 's/^/  /'
  done
  $I config device remove $C rcl >/dev/null
done
echo; echo "--- the raw rw mount (default options, no overlay) passed into the container: is it write-protected there?"
$I config device add $C rcl disk source="$MNT/rclone-rw/$O" path=/rcl >/dev/null
for u in 0 1000; do echo "  uid $u in the container:"; $I exec $C --user $u --env V=/rcl --env N=$((u?4:1)) -- sh -c 'cd $V; ls -ln dir | grep f9 | cut -c1-34; echo x > dir/raw$N && echo "create: ok"; rm dir/raw$N && echo "delete: ok"' 2>&1 | sed 's/^/    /'; done
$I config device remove $C rcl >/dev/null; sleep 1

h "F the same with the lower mounted in the container's Docker as a volume (uid 1001000 mount)"
$I config device add $C rcl disk source="$MNT/t-lxc/$O" path=/rcl readonly=true 2>&1 | cut -c1-600
$I exec $C -- sh -c "mkdir -p /rcw/dk/u /rcw/dk/k; docker volume create -d local -o type=overlay -o device=overlay -o o=lowerdir=/rcl,upperdir=/rcw/dk/u,workdir=/rcw/dk/k,userxattr,$SAFE v-rcl >/dev/null"
$I exec $C --env ACT="$ACT" -- sh -c 'docker run --rm -u 1000:1000 -e V=/v -e N=1 -v v-rcl:/v alpine:3 sh -c "$ACT"; docker volume rm v-rcl >/dev/null' 2>&1 | sed 's/^/  /'
$I config device remove $C rcl >/dev/null; $I config device remove $C rcw >/dev/null

h "G mount with --uid/--gid 1000000 but without allow_other, passed into the container (last, because it cannot be removed the normal way)"
$I config device add $C rcl disk source="$MNT/t-lxcna/$O" path=/rcl readonly=true 2>&1 | cut -c1-300
xs "$I exec $C -- ls /rcl"
$I config device remove $C rcl 2>&1 | cut -c1-300; sleep 1
xs "$I exec $C -- grep -c ' /rcl ' /proc/mounts"
$I exec $C -- umount -l /rcl

h "nothing reached the NAS tree"
after=$(cd "$D" && find . -type f -exec sha256sum {} + | sort | sha256sum); [ "$before" = "$after" ] && echo "  digest of the NAS tree unchanged" || echo "  NAS TREE CHANGED"
docker volume rm pgr-own >/dev/null 2>&1; rcumount t-uid t-um t-dp t-lxc t-lxc0 t-lxcna; rm -rf "$D" "$W"
