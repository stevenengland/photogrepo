#!/bin/bash
# rclone 2b: --default-permissions (the kernel enforces the modes rclone shows). Does it close the raw rw
# mount for the unprivileged container, and does it disturb an overlay with --uid/--gid?
#   sudo ./rclone_2b_default_permissions.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"; O=dperm; D=$TREE/$O; C=pgb-lxc; I=incus
seed() { rm -rf "$D"; mkdir -p "$D/dir/deep"; for i in $(seq 9); do echo "orig $i" > "$D/dir/f$i"; done; echo d > "$D/dir/deep/g"; chown -R $SMB_USER: "$D"; }
seed; rm -rf "$W"; mkdir -p "$W"
RAW='t() { d=$1; shift; e=$("$@" 2>&1) && echo "$d: ok" || echo "$d: REFUSED ($(echo "$e" | sed "s/.*: //" | head -1))"; }; cd $V; t read cat dir/f1; t create sh -c "echo x > dir/new$N"; t overwrite sh -c "echo x > dir/f$((N+1))"; t delete rm -f dir/f$((N+2)); t mkdir mkdir dir/sub$N; t "delete a directory" sh -c "ls dir/deep >/dev/null && rm -r dir/deep"; t chmod chmod 777 dir'
nas() { echo "  NAS tree: $(cd "$D" && [ "$(cat dir/f[1-9] 2>/dev/null | md5sum)" = "$(for i in $(seq 9); do echo "orig $i"; done | md5sum)" ] && [ "$(ls dir | wc -l)" = 10 ] && echo unchanged || echo CHANGED)"; }
h "A the raw rw mount passed into the unprivileged container"
for o in "" "--default-permissions" "--default-permissions --umask 077" "--default-permissions --uid 1000000 --gid 1000000"; do
  seed; rcmount t-dp --allow-other $o >/dev/null; echo; echo "--- rw mount: --allow-other $o"
  $I config device add $C rcl disk source="$MNT/t-dp/$O" path=/rcl >/dev/null
  for u in 0 1000; do echo "  uid $u in the container: $($I exec $C --user $u --env V=/rcl --env N=$((u?5:1)) -- sh -c "$RAW" 2>&1 | tr '\n' ';')"; done
  $I config device remove $C rcl >/dev/null; echo "  uid 1000 on the host:    $(setpriv --reuid 1000 --regid 1000 --clear-groups env V=$MNT/t-dp/$O N=5 sh -c "$RAW" 2>&1 | tr '\n' ';')"; nas; rcumount t-dp; sleep .5
done
h "B overlay on a read-only mount with --default-permissions"
seed; $I config device add $C rcw disk source="$W" path=/rcw >/dev/null; chown 1000000:1000000 "$W"
for v in "1000 docker:--uid 1000 --gid 1000 --umask 022" "1000 docker:" "0 docker:" "1000 lxc:--uid 1001000 --gid 1001000 --umask 022" "0 lxc:--uid 1001000 --gid 1001000 --umask 022"; do
  u=${v%% *}; w=${v#* }; w=${w%%:*}; o=${v#*:}; rcmount t-dp --read-only --allow-other --default-permissions $o >/dev/null; rm -rf "$W/v"; mkdir -p "$W/v/u" "$W/v/k"
  echo; echo "--- $w, app uid $u; ro mount: --default-permissions ${o:-(root:root)}"
  if [ $w = docker ]; then chown $u:$u "$W/v/u"; docker volume rm pgr-dp >/dev/null 2>&1; docker volume create -d local -o type=overlay -o device=overlay -o "o=lowerdir=$MNT/t-dp/$O,upperdir=$W/v/u,workdir=$W/v/k,$SAFE" pgr-dp >/dev/null
    echo "  $(docker run --rm -u $u:$u -e V=/v -e N=1 -v pgr-dp:/v alpine:3 sh -c "$RAW" 2>&1 | tr '\n' ';')"; docker volume rm pgr-dp >/dev/null
  else chown -R 1000000:1000000 "$W/v"; chown $((1000000+u)) "$W/v/u"; $I config device add $C rcl disk source="$MNT/t-dp/$O" path=/rcl readonly=true >/dev/null
    $I exec $C -- sh -c "mkdir -p /rcm; mount -t overlay overlay -o lowerdir=/rcl,upperdir=/rcw/v/u,workdir=/rcw/v/k,userxattr,$SAFE /rcm"; echo "  $($I exec $C --user $u --env V=/rcm --env N=1 -- sh -c "$RAW" 2>&1 | tr '\n' ';')"
    $I exec $C -- umount /rcm; $I config device remove $C rcl >/dev/null; fi
  nas; rcumount t-dp; sleep .5
done
$I config device remove $C rcw >/dev/null; rm -rf "$D" "$W"
