#!/bin/bash
# Block B, part 1: which Docker privileges does a service container need to mount the overlay itself?
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ./lib.sh
LOWER=$NAS/nfs4ro-ext4/master            # read-only, root-squashed NFS mount of the test library
W=$LOCAL/ext4/blockb/caps; sudo rm -rf "$W"; sudo mkdir -p "$W"
OPTS=xino=off,index=off,metacopy=off,redirect_dir=off
MNT='mkdir -p /w/upper /w/work /merged && mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/upper,workdir=/w/work,'$OPTS' /merged && ls /merged | head -3 && rm /merged/2022/01/IMG_0001.jpg && ls -la /w/upper/2022/01/ && umount /merged'
h "host: docker security defaults"
xs "docker info --format '{{.ServerVersion}} {{.Driver}} {{.SecurityOptions}}'"
xs "sysctl kernel.apparmor_restrict_unprivileged_userns kernel.unprivileged_userns_clone"
run() { h "$1"; shift; x docker run --rm -v "$LOWER":/lower:ro -v "$W":/w "$@" alpine:3 sh -c "$MNT"; sudo rm -rf "$W"/upper "$W"/work; }
run "1 default container (no extra privileges)"
run "2 --cap-add SYS_ADMIN (AppArmor docker-default and seccomp default still active)" --cap-add SYS_ADMIN
run "3 --cap-add SYS_ADMIN --security-opt apparmor=unconfined (seccomp default active)" --cap-add SYS_ADMIN --security-opt apparmor=unconfined
run "4 --cap-add SYS_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined" --cap-add SYS_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined
run "5 --privileged" --privileged
UNS='apk add -q util-linux >/dev/null 2>&1; mkdir -p /w/upper /w/work /merged; unshare -Urm sh -c "mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/upper,workdir=/w/work,userxattr /merged && ls /merged | head -3 && rm -r /merged/2022/01 && ls -la /w/upper/2022/"'
h "6 no capabilities, own user namespace inside a default container (unshare -Urm + userxattr)"
x docker run --rm -v "$LOWER":/lower:ro -v "$W":/w alpine:3 sh -c "$UNS"; sudo rm -rf "$W"/upper "$W"/work
h "7 same, with seccomp=unconfined and apparmor=unconfined"
x docker run --rm --security-opt seccomp=unconfined --security-opt apparmor=unconfined -v "$LOWER":/lower:ro -v "$W":/w alpine:3 sh -c "$UNS"; sudo rm -rf "$W"/upper "$W"/work
h "8 same, with seccomp=unconfined only"
x docker run --rm --security-opt seccomp=unconfined -v "$LOWER":/lower:ro -v "$W":/w alpine:3 sh -c "$UNS"; sudo rm -rf "$W"
h "kernel log (apparmor denials during the runs)"
xs "sudo dmesg | grep -E 'apparmor=\"DENIED\"' | grep -E 'mount|userns' | tail -6 | sed -E 's/^\[[^]]*\] //; s/audit\([0-9.:]+\)/audit(..)/' | cut -c1-260"
