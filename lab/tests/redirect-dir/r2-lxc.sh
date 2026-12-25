#!/bin/bash
# Part 1, continued: is redirect_dir=on possible in an unprivileged LXC container (Incus)?
# Uses its own device names (rd-*) and paths (/rd-*) only; the container may be in use by other tests.
#   ./r2-lxc.sh > ../../results/2026-12-23-redirect-dir/r2-lxc.log 2>&1
. "$(dirname "$0")/common.sh"
C=pgb-lxc; I="sudo incus"; L=$LOW/_rd_lxc; W=$UPR/_rd_lxc; HV=$W/hostview
cleanup() { for d in rd-lower rd-write rd-view; do $I config device remove $C $d >/dev/null 2>&1; done; mountpoint -q "$HV" && sudo umount "$HV"; sudo rm -rf "$L" "$W"; }
cleanup; trap cleanup EXIT
sudo mkdir -p "$L/2023/05/sub" "$W"/{u1,k1,u2,k2,u3,k3,hu,hk} "$HV"
for f in a b c sub/e; do echo $f | sudo tee "$L/2023/05/$f.jpg" >/dev/null; done
sudo chown -R 1001000:1001000 "$L"; sudo chown 1000000:1000000 "$W"/{u1,k1,u2,k2,u3,k3}   # uid 1000 and uid 0 of the container
$I config device add $C rd-lower disk source="$L" path=/rd-lower readonly=true >/dev/null
$I config device add $C rd-write disk source="$W" path=/rd-write >/dev/null
$I exec $C -- mkdir -p /rd-merged
MV='python3 -c "import os; os.rename(\"/rd-merged/2023/05\",\"/rd-merged/2023/05-new\")" 2>&1 | tail -1; ls /rd-merged/2023 | tr "\n" " "; echo; umount /rd-merged'
try() { echo "\$ (in the container) mount -t overlay -o ...,$2"; $I exec $C -- sh -c "mount -t overlay overlay -o lowerdir=/rd-lower,upperdir=/rd-write/u$1,workdir=/rd-write/k$1,xino=off,index=off,metacopy=off,$2 /rd-merged; rc=\$?; echo mount rc=\$rc; [ \$rc = 0 ] || exit 0; grep ' /rd-merged ' /proc/mounts | sed 's/.*workdir=[^,]*,//'; $MV" 2>&1 | sed 's/^/  /'; }
h "container is unprivileged"
xs "$I exec $C -- cat /proc/self/uid_map"
h "1 userxattr,redirect_dir=on"; try 1 userxattr,redirect_dir=on
h "2 redirect_dir=on without userxattr"; try 2 redirect_dir=on
h "3 userxattr,redirect_dir=nofollow (the recommended options)"; try 3 userxattr,redirect_dir=nofollow
xs "sudo dmesg --since '1 min ago' | grep -i overlayfs | grep -vi 'null uuid' | sed -E 's/^\[[^]]*\] //' | sort | uniq -c"
h "4 the HOST mounts the view with redirect_dir=on and passes it in"
x sudo mount -t overlay overlay -o "lowerdir=$L,upperdir=$W/hu,workdir=$W/hk,xino=off,index=off,metacopy=off,redirect_dir=on" "$HV"
$I config device add $C rd-view disk source="$HV" path=/rd-view >/dev/null
xs "$I exec $C -- setpriv --reuid 1000 --regid 1000 --clear-groups python3 -c 'import os; os.rename(\"/rd-view/2023/05\",\"/rd-view/2023/05-new\"); print(sorted(os.listdir(\"/rd-view/2023/05-new\")))'"
xs "sudo getfattr -h -d -m trusted.overlay.redirect $W/hu/2023/05-new 2>/dev/null | grep redirect; sudo ls -l $W/hu/2023 | grep -v ^total | awk '{print \$1, \$5, \$6, \$NF}'"
