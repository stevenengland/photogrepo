#!/bin/bash
# Block B, part 4: unprivileged LXC container (Incus, default profile + security.nesting)
# mounts the overlay itself, natively and through a nested Docker daemon.
# Needs: sudo incus admin init --minimal; network access from the container for apt.
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ./lib.sh
C=pgb-lxc
LOWER=$NAS/nfs4ro-ext4/master
W=$LOCAL/ext4/blockb/lxc
I="sudo incus"
$I info $C >/dev/null 2>&1 || $I launch -q images:debian/13 $C -c security.nesting=true
$I config device remove $C lower >/dev/null 2>&1; $I config device remove $C w >/dev/null 2>&1
sudo rm -rf "$W"; sudo mkdir -p "$W"

h "container: unprivileged, user namespace mapping, security profile"
xs "$I config show $C | grep -E 'security\.|image.description'"
xs "$I exec $C -- sh -c 'cat /proc/self/uid_map; cat /proc/self/attr/current; grep -E \"Seccomp|CapEff\" /proc/self/status'"

h "1 pass the NFS lower into the container: with idmapped mount (shift=true) and without"
x $I config device add $C lower disk source="$LOWER" path=/lower readonly=true shift=true
x $I config device remove $C lower
x $I config device add $C lower disk source="$LOWER" path=/lower readonly=true
xs "$I exec $C -- sh -c 'ls -ln /lower | head -3; head -c 4 /lower/2022/01/IMG_0001.jpg | od -An -c'"

h "2 pass a local ext4 directory for the write layer (owned by the container's root uid on the host)"
xs "sudo chown 1000000:1000000 $W; $I config device add $C w disk source=$W path=/w"
xs "$I exec $C -- sh -c 'stat -c \"%u:%g %a\" /w; mkdir -p /w/u1 /w/k1 /w/u2 /w/k2 /merged && echo dirs ok'"

# a second copy of a small part of the library whose owner maps into the container
# (host uid 1001000 = uid 1000 inside the container)
sudo rm -rf "$NASDISK/ext4/master-lxc"; sudo mkdir -p "$NASDISK/ext4/master-lxc"
sudo cp -a "$NASDISK/ext4/master/2022" "$NASDISK/ext4/master-lxc/"; sudo chown -R 1001000:1001000 "$NASDISK/ext4/master-lxc"
$I config device remove $C lowermapped >/dev/null 2>&1
$I config device add $C lowermapped disk source="$NAS/nfs4ro-ext4/master-lxc" path=/lower-mapped readonly=true >/dev/null
$I exec $C -- sh -c 'mkdir -p /w/u1 /w/k1 /w/u2 /w/k2 /w/u2b /w/k2b /w/u2c /w/k2c /w/u2d /w/k2d /merged'
ACT='rm /merged/2022/01/IMG_0001.jpg && echo file-delete ok; rm -r /merged/2022/02; echo "rm -r dir rc=$?"; rm -r /merged/2022/03 && mkdir /merged/2022/03 && echo recreate-dir ok; echo up > /merged/2022/01/UPLOAD.jpg && echo new-file ok; chmod 600 /merged/2022/01/IMG_0002.jpg && echo chmod ok; umount /merged'
SAFE_U=userxattr,xino=off,index=off,metacopy=off,redirect_dir=nofollow

h "3 kernel default options (trusted.* xattrs), lower owned by a uid that is NOT mapped into the container"
xs "$I exec $C -- sh -c 'ls -lnd /lower/2022/01 | cut -c1-40; mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/u1,workdir=/w/k1 /merged && echo mounted; grep \" /merged \" /proc/mounts | cut -c1-120; $ACT' 2>&1 | grep -v IMG_00[01][0-9]"

h "4a userxattr together with redirect_dir=off (the 'safe' option set of privileged mounts)"
xs "$I exec $C -- sh -c 'mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/u2,workdir=/w/k2,userxattr,xino=off,index=off,metacopy=off,redirect_dir=off /merged; echo mount rc=\$?'"
xs "sudo dmesg | grep -i 'overlayfs: conflicting' | tail -1 | sed -E 's/^\[[^]]*\] //'"

h "4b userxattr + redirect_dir=nofollow, lower owned by an unmapped uid"
xs "$I exec $C -- sh -c 'mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/u2b,workdir=/w/k2b,$SAFE_U /merged && echo mounted; $ACT' 2>&1 | grep -v IMG_00[01][0-9]"

h "4c userxattr + redirect_dir=nofollow, lower owned by a uid that IS mapped (uid 1000 in the container)"
xs "$I exec $C -- sh -c 'ls -lnd /lower-mapped/2022/01 | cut -c1-40; mount -t overlay overlay -o lowerdir=/lower-mapped,upperdir=/w/u2c,workdir=/w/k2c,$SAFE_U /merged && echo mounted; grep \" /merged \" /proc/mounts | cut -c1-150; $ACT'"
xs "sudo ls -lan $W/u2c/2022/ $W/u2c/2022/01 | grep -v '^total'"
xs "sudo getfattr -d -m - $W/u2c/2022/03 $W/u2c/2022/01/IMG_0002.jpg 2>&1 | grep -v '^$'"

h "4d kernel default options (no userxattr), lower owned by a mapped uid"
xs "$I exec $C -- sh -c 'mount -t overlay overlay -o lowerdir=/lower-mapped,upperdir=/w/u2d,workdir=/w/k2d /merged && echo mounted; $ACT' 2>&1 | grep -v IMG_00[01][0-9]"
xs "sudo dmesg | grep -i 'overlayfs' | grep -viE 'null uuid|xino|file handles' | tail -3 | sed -E 's/^\[[^]]*\] //'"

h "5 the overlay script inside the container (lower and upper on the passed-in ext4 dir, userxattr)"
$I exec $C -- sh -c 'command -v python3 >/dev/null || { apt-get update -qq && apt-get install -y -qq python3 >/dev/null 2>&1; }'
$I file push -q ../../cloud-lab-2026-12-23/overlay/run_tests.sh $C/root/run_tests.sh
xs "$I exec $C -- env BASE=/w/rt OVL_OPTS=userxattr bash /root/run_tests.sh | grep -E '^FAIL|^SUMMARY|INFO  PRE  (kernel|eff)|INFO  T10  st_dev' | cut -c1-240"

h "6 Docker nested in the unprivileged LXC container: volume type=overlay"
$I exec $C -- sh -c 'command -v docker >/dev/null || { apt-get install -y -qq docker.io >/dev/null 2>&1; }; systemctl is-active docker >/dev/null || systemctl start docker; sleep 2'
xs "$I exec $C -- sh -c 'docker info --format \"{{.ServerVersion}} {{.Driver}} {{.SecurityOptions}}\"'"
$I exec $C -- sh -c 'docker rm -f $(docker ps -aq) >/dev/null 2>&1; docker volume rm v-default v-userxattr >/dev/null 2>&1; docker pull -q alpine:3 >/dev/null'
xs "$I exec $C -- sh -c 'mkdir -p /w/u3 /w/k3 /w/u4 /w/k4; docker volume create -d local -o type=overlay -o device=overlay -o o=lowerdir=/lower-mapped,upperdir=/w/u3,workdir=/w/k3 v-default >/dev/null; docker volume create -d local -o type=overlay -o device=overlay -o o=lowerdir=/lower-mapped,upperdir=/w/u4,workdir=/w/k4,userxattr,xino=off,index=off,metacopy=off,redirect_dir=nofollow v-userxattr >/dev/null; docker volume ls -q | tr \"\\n\" \" \"'"
xs "$I exec $C -- sh -c 'docker run --rm -v v-default:/data alpine:3 sh -c \"ls /data | tr \\\"\\\\n\\\" \\\" \\\"; rm -r /data/2022/04; echo rm-r-dir rc=\\\$?\" 2>&1 | tail -4'"
xs "$I exec $C -- sh -c 'docker run --rm -v v-userxattr:/data alpine:3 sh -c \"ls /data | tr \\\"\\\\n\\\" \\\" \\\"; rm -r /data/2022/04; echo rm-r-dir rc=\\\$?; rm /data/2022/01/IMG_0003.jpg; echo x > /data/2022/01/NEW.jpg; ls /data/2022/\" 2>&1 | tail -6'"
xs "$I exec $C -- sh -c 'docker run --rm -u 1000:1000 -v v-userxattr:/data alpine:3 sh -c \"rm /data/2022/01/IMG_0004.jpg && echo delete-as-uid-1000 ok\" 2>&1 | tail -2'"
xs "sudo ls -lan $W/u4/2022/ $W/u4/2022/01 | grep -v '^total'"

h "7 the HOST mounts the overlay (root, default xattrs) and passes the merged dir into the container"
HV=$PGLAB/scratch/blockb-lxcview; sudo umount "$HV" 2>/dev/null; sudo mkdir -p "$HV" "$W/hu" "$W/hk"; sudo chown 0:0 "$W/hu" "$W/hk"
x sudo mount -t overlay overlay -o "lowerdir=$NAS/nfs4ro-ext4/master-lxc,upperdir=$W/hu,workdir=$W/hk,xino=off,index=off,metacopy=off,redirect_dir=off" "$HV"
$I config device remove $C hostview >/dev/null 2>&1
x $I config device add $C hostview disk source="$HV" path=/hostview shift=true
x $I config device add $C hostview disk source="$HV" path=/hostview
xs "$I exec $C -- sh -c 'ls -lnd /hostview/2022/01 | cut -c1-40; rm /hostview/2022/01/IMG_0001.jpg && echo delete-as-root ok; setpriv --reuid 1000 --regid 1000 --clear-groups sh -c \"rm /hostview/2022/01/IMG_0002.jpg && echo delete-as-uid-1000 ok; echo x > /hostview/2022/01/NEW.jpg && echo create-as-uid-1000 ok\"'"
xs "sudo ls -lan $W/hu/2022/01 | grep -v '^total'"
$I config device remove $C hostview >/dev/null 2>&1; sudo umount "$HV"

h "kernel log: AppArmor denials for the container during these steps"
xs "sudo dmesg | grep 'apparmor=\"DENIED\"' | grep -E 'incus|lxc' | sed -E 's/^\[[^]]*\] //; s/audit\([0-9.:]+\)/audit(..)/; s/pid=[0-9]+/pid=N/' | cut -c1-220 | sort | uniq -c | sort -rn | head -8"
$I config device remove $C lowermapped >/dev/null 2>&1; $I config device remove $C lower >/dev/null 2>&1; $I config device remove $C w >/dev/null 2>&1
sudo rm -rf "$NASDISK/ext4/master-lxc" "$W"
