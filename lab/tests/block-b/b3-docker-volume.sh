#!/bin/bash
# Block B, part 3: Docker mounts the overlay itself, as a local volume with type=overlay.
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ./lib.sh
LOWER=$NAS/nfs4ro-ext4/master
W=$LOCAL/ext4/blockb/vol
docker rm -f pgb-v1 pgb-v2 >/dev/null 2>&1; docker volume rm pgb-view pgb-view-bad pgb-view-nomount >/dev/null 2>&1
sudo rm -rf "$W"; sudo mkdir -p "$W/upper" "$W/work"
OPTS=xino=off,index=off,metacopy=off,redirect_dir=off
mkvol() { docker volume create --driver local --opt type=overlay --opt device=overlay --opt "o=lowerdir=$2,upperdir=$3,workdir=$4,$OPTS" "$1"; }

h "1 create the volume: nothing is mounted yet"
x mkvol pgb-view "$LOWER" "$W/upper" "$W/work"
xs "grep -c 'volumes/pgb-view' /proc/mounts"

h "2 two default (unprivileged) containers use the volume; the daemon mounts it on first use"
x docker run -d --name pgb-v1 -v pgb-view:/data alpine:3 sleep 3600
x docker run -d --name pgb-v2 -v pgb-view:/data alpine:3 sleep 3600
xs "grep 'volumes/pgb-view' /proc/mounts | cut -c1-230"
xs "docker exec pgb-v1 sh -c 'ls /data | tr \"\\n\" \" \"; rm /data/2022/01/IMG_0003.jpg; echo new > /data/2022/01/UPLOAD.jpg; chmod 600 /data/2022/01/IMG_0004.jpg'"
xs "docker exec pgb-v2 sh -c 'ls /data/2022/01 | tr \"\\n\" \" \"'"
xs "sudo ls -la $W/upper/2022/01/"
xs "docker exec -u 1000:1000 pgb-v1 sh -c 'id -u; rm /data/2022/01/IMG_0005.jpg && echo deleted-as-uid-1000; touch /data/2022/01/x && echo created-as-uid-1000'"

h "3 stop one container: still mounted. Stop the last one: the daemon unmounts"
xs "docker rm -f pgb-v1 >/dev/null; grep -c 'volumes/pgb-view' /proc/mounts"
xs "docker rm -f pgb-v2 >/dev/null; grep -c 'volumes/pgb-view' /proc/mounts"

h "4 refresh: with all users stopped the layers are free; change lower offline, clean upper, start again"
xs "sudo touch $NASDISK/ext4/master/2022/01/ADDED_OFFLINE.jpg; sudo rm $W/upper/2022/01/IMG_0003.jpg   # un-delete IMG_0003"
x docker run --rm -v pgb-view:/data alpine:3 sh -c 'ls /data/2022/01 | tr "\n" " "'
xs "sudo rm $NASDISK/ext4/master/2022/01/ADDED_OFFLINE.jpg"

h "5 failure: lower path does not exist (e.g. NAS not mounted and lowerdir is a subdirectory of the mount point)"
x mkvol pgb-view-bad "$PGLAB/scratch/not-mounted/master" "$W/upper" "$W/work"
x docker run --rm -v pgb-view-bad:/data alpine:3 ls /data

h "6 failure: NAS not mounted and lowerdir IS the bare mount point (empty directory exists)"
sudo mkdir -p "$PGLAB/scratch/empty-mountpoint" "$W/upper2" "$W/work2"
x mkvol pgb-view-nomount "$PGLAB/scratch/empty-mountpoint" "$W/upper2" "$W/work2"
x docker run --rm -v pgb-view-nomount:/data alpine:3 sh -c 'ls /data | wc -l; echo "container started on an EMPTY view"'

h "7 failure: upper directory missing"
xs "sudo rm -rf $W/upper2"
x docker run --rm -v pgb-view-nomount:/data alpine:3 ls /data

h "8 the same volume in compose syntax"
cat <<'YML' | sed 's/^/  /'
volumes:
  view:
    driver: local
    driver_opts:
      type: overlay
      device: overlay
      o: "lowerdir=<nas-mount>/master,upperdir=<local>/upper,workdir=<local>/work,xino=off,index=off,metacopy=off,redirect_dir=off"
YML
docker volume rm pgb-view pgb-view-bad pgb-view-nomount >/dev/null 2>&1; sudo rm -rf "$W" "$PGLAB/scratch/empty-mountpoint"
