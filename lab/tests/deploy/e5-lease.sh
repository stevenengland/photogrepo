#!/bin/bash
# open-file check inside the service container; and the values of redirect_dir with a names layer.   sudo ./e5-lease.sh
cd "$(dirname "$0")"; H=$PWD; W=/srv/pglab/local/ext4/dep5; C=pgb-lxc; mkdir -p $W/f; echo x > $W/f/a; chown -R 1000:1000 $W/f
r() { docker run --rm -v $H:/t:ro -v $W/f:/f "$@" python:3-alpine python3 -B /t/lease_probe.py /f/a; }
echo "Docker, rights of the design (SYS_ADMIN)"; r --cap-add SYS_ADMIN --security-opt apparmor=unconfined; echo "Docker, plus CAP_LEASE"; r --cap-add SYS_ADMIN --cap-add LEASE --security-opt apparmor=unconfined
incus file push -q lease_probe.py $C/root/lease_probe.py; incus exec $C -- sh -c 'mkdir -p /root/f5; echo x > /root/f5/a; chown 1000:1000 /root/f5/a'
for o in "" "--cap-add LEASE"; do echo "unprivileged LXC, Docker inside, SYS_ADMIN $o"; incus exec $C -- docker run --rm --cap-add SYS_ADMIN $o --security-opt apparmor=unconfined -v /root/lease_probe.py:/p.py:ro -v /root/f5:/f python:3-alpine python3 -B /p.py /f/a; done
incus exec $C -- rm -r /root/f5 /root/lease_probe.py
echo; echo "redirect_dir with names::master, kernel $(uname -r)"; mkdir -p $W/n $W/m $W/v; echo data > $W/m/real; truncate -s 5 $W/n/name; setfattr -n trusted.overlay.metacopy $W/n/name; setfattr -n trusted.overlay.redirect -v /real $W/n/name
P=/sys/module/overlay/parameters/redirect_always_follow; old=$(cat $P)
for af in Y N; do echo $af > $P; for o in off follow nofollow followdata; do mkdir -p $W/u$af$o $W/w$af$o; if mount -t overlay overlay -o lowerdir=$W/n::$W/m,upperdir=$W/u$af$o,workdir=$W/w$af$o,xino=off,index=off,metacopy=off,redirect_dir=$o $W/v 2>/dev/null; then echo "  always_follow=$af redirect_dir=$o: $(cat $W/v/name 2>&1)"; umount $W/v; else echo "  always_follow=$af redirect_dir=$o: mount refused"; fi; done; done
echo $old > $P; echo "  setting restored: $(cat $P)"; rm -rf /srv/pglab/local/ext4/dep5
