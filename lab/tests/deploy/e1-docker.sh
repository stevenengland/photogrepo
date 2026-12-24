#!/bin/bash
# The service as a Docker container next to the apps on a Docker host. Master on NFS (loopback).   sudo ./e1-docker.sh
cd "$(dirname "$0")"; . ./common.sh; HERE=$PWD; D=docker; R=/srv/pglab/nasdisk/ext4/dep; W=/srv/pglab/local/ext4/dep
mkdir -p $R/originals/2024 $W/work $W/views
for i in 1 2 3 4 5 6; do echo "photo $i, original" > $R/originals/2024/p$i.jpg; done
mountpoint -q $W/views || { mount --bind $W/views $W/views; mount --make-shared $W/views; }
svc() { docker run -d --name dep-svc --network host "$@" -v $HERE:/t:ro -v $HERE/../../names/names.py:/l/names.py:ro -v $HERE/../live/swapview.py:/l/swapview.py:ro -e PYTHONPATH=/l \
  -v /srv/pglab/nas/nfs4-ext4/dep:/repo -v $W/work:/work -v $W/views:/views:rshared -v /var/run/docker.sock:/var/run/docker.sock \
  -e REPO=/repo -e DATA=nfs4:127.0.0.1:/srv/pglab/nasdisk-ro/ext4/dep -e WORK=/work -e VIEWS=/views -e APPS=a=dep-a,b=dep-b -e OWNER=1000:1000 python:3-alpine sleep infinity >/dev/null; }
S="docker exec dep-svc python3 -B /t/svc.py"
say "rights the service needs"
svc; $S 2>&1 | tail -1; docker rm -f dep-svc >/dev/null; rm -rf /srv/pglab/local/ext4/dep/work/*
svc --cap-add SYS_ADMIN; $S 2>&1 | tail -1; docker rm -f dep-svc >/dev/null; rm -rf /srv/pglab/local/ext4/dep/work/*
echo "-- SYS_ADMIN and no AppArmor profile:"; svc --cap-add SYS_ADMIN --security-opt apparmor=unconfined; $S
for a in a b; do docker run -d --name dep-$a --security-opt no-new-privileges --cap-drop ALL -v $W/views/$a:/live:rslave alpine:3 sleep infinity >/dev/null; done
say "apps without any capability, uid 1000"; user_actions; say "renewal by the service, apps running"; $S; show
say "master"; (cd $R && find . -type f | sort | tr '\n' ' '; cat originals/2024/p2.jpg)
say "service killed: views stay; new service container renews them"; docker kill dep-svc >/dev/null; docker rm dep-svc >/dev/null; show | head -1
app dep-a 'rm /live/view/2024/p6.jpg && echo delete while the service is away ok'; svc --cap-add SYS_ADMIN --security-opt apparmor=unconfined; $S; show
say "app restarted"; docker restart -t 1 dep-a >/dev/null; show | head -1
say "can an app reach the master?"; docker exec dep-a sh -c 'grep -c . /proc/mounts; grep -E "nfs|/repo" /proc/mounts || echo "no master mount in the app container"; mount -o remount,rw /live/view 2>&1 | tail -1'
