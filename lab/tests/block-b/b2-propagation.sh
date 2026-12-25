#!/bin/bash
# Block B, part 2: a service container mounts the overlay and shares the merged dir with
# app containers through mount propagation. What do app containers see, also across a refresh?
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ./lib.sh
LOWER=$NAS/nfs4ro-ext4/master
W=$LOCAL/ext4/blockb/prop; V=$PGLAB/scratch/blockb-views
docker rm -f pgb-svc pgb-app-slave pgb-app-private pgb-app-late >/dev/null 2>&1
sudo umount "$V/app" 2>/dev/null; sudo rm -rf "$W" "$V"; sudo mkdir -p "$W/upper" "$W/work" "$V/app"
OPTS=xino=off,index=off,metacopy=off,redirect_dir=off
SVC="--cap-add SYS_ADMIN --security-opt apparmor=unconfined"
MOUNT="mount -t overlay overlay -o lowerdir=/lower,upperdir=/w/upper,workdir=/w/work,$OPTS /views/app"

h "host: propagation of the filesystem that holds the view directory"
xs "findmnt -no TARGET,PROPAGATION -T $V"

h "1 app container started BEFORE the view is mounted (rslave and private bind of the still empty dir)"
x docker run -d --name pgb-app-slave   -v "$V/app":/data:rslave alpine:3 sleep 3600
x docker run -d --name pgb-app-private -v "$V/app":/data        alpine:3 sleep 3600

h "2 service container mounts the overlay into a bind mount with rshared propagation"
x docker run -d --name pgb-svc $SVC -v "$LOWER":/lower:ro -v "$W":/w --mount type=bind,src="$V",dst=/views,bind-propagation=rshared alpine:3 sh -c "$MOUNT && sleep 3600"
sleep 2
xs "findmnt -no TARGET,FSTYPE $V/app; ls $V/app | head -3"
xs "docker exec pgb-app-slave   sh -c 'ls /data | head -3; grep -c \" /data \" /proc/mounts'"
xs "docker exec pgb-app-private sh -c 'ls /data | head -3; grep -c \" /data \" /proc/mounts'"

h "3 app container started AFTER the mount (plain bind, no propagation flag)"
x docker run -d --name pgb-app-late -v "$V/app":/data alpine:3 sleep 3600
xs "docker exec pgb-app-late sh -c 'ls /data | head -3; rm /data/2022/01/IMG_0002.jpg; ls -la /data/2022/01 | head -4'"
xs "sudo ls -la $W/upper/2022/01/"

h "4 refresh while app containers keep running: service unmounts and mounts again"
xs "docker exec pgb-svc umount /views/app; echo umount rc=\$?"
xs "docker exec pgb-app-slave sh -c 'ls /data | wc -l'"
xs "docker exec pgb-app-late  sh -c 'ls /data | wc -l'   # plain bind: still holds the old overlay?"
xs "grep -c 'overlay $V/app' /proc/mounts; sudo grep -l 'blockb/prop/upper' /proc/[0-9]*/mountinfo 2>/dev/null | wc -l   # processes still pinning the old overlay"
xs "sudo touch $W/upper/REFRESH_MARKER.jpg"
xs "docker exec pgb-svc sh -c '$MOUNT; echo mount rc=\$?'"
xs "docker exec pgb-app-slave sh -c 'ls /data | tr \"\\n\" \" \"'"
xs "docker exec pgb-app-late  sh -c 'ls /data | tr \"\\n\" \" \"'"

h "5 service container dies: does the view survive for the apps and on the host?"
x docker rm -f pgb-svc
xs "findmnt -no TARGET,FSTYPE $V/app; docker exec pgb-app-slave sh -c 'ls /data | wc -l'"

h "6 app container restarted while the view is NOT mounted (the empty-library failure mode)"
xs "sudo umount $V/app; docker restart -t 1 pgb-app-slave >/dev/null; docker exec pgb-app-slave sh -c 'ls /data | wc -l'"
docker rm -f pgb-svc pgb-app-slave pgb-app-private pgb-app-late >/dev/null 2>&1
sudo umount "$V/app" 2>/dev/null; sudo rm -rf "$W" "$V"
