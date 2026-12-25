#!/bin/bash
# Block C, step 4: the NAS mount is missing when the app starts. Does the app ever see an empty library?
. "$(dirname "$0")/common.sh"
APP=../../apps/immich; PP=../../apps/photoprism; LIB=$(cat "$PGLAB/scratch/immich-lib.id"); MP=$NAS/nfs4ro-ext4
dc() { docker compose -f $APP/compose.yml --env-file $APP/.env "$@"; }
W="IMG_0020.jpg IMG_0030.jpg IMG_0050.jpg PORTRAIT_01_1.jpg"
python3 state.py $W > "$PGLAB/scratch/im.guard.before"

h "1 stop the apps, unmount the NAS (as after a reboot with the NAS down)"
xs "docker compose -f $PP/compose.yml --env-file $PP/.env stop -t 20 2>&1 | tail -1; docker compose -f $APP/compose.yml --env-file $APP/.env stop -t 20 2>&1 | tail -1"
xs "sudo umount $MP && ls -A $MP | wc -l"
h "2 start Immich: lowerdir is <mount>/master/originals, which does not exist on the bare mount point"
xs "docker compose -f $APP/compose.yml --env-file $APP/.env up -d 2>&1 | grep -iE 'error|failed' | cut -c1-330; docker ps --filter name=pg_immich_server --format '{{.Names}} {{.Status}}'; docker inspect pg_immich_server --format 'state={{.State.Status}} restarts={{.RestartCount}}'"
sleep 20
xs "docker inspect pg_immich_server --format 'after 20 s: state={{.State.Status}} restarts={{.RestartCount}} error={{.State.Error}}' | cut -c1-260"
h "3 the NAS comes back: no manual step besides starting the stack (restart policy alone does not retry a failed create)"
xs "sudo mount $MP && ls $MP/master | tr '\n' ' '"
xs "docker compose -f $APP/compose.yml --env-file $APP/.env up -d 2>&1 | tail -1; sleep 25; docker ps --filter name=pg_immich_server --format '{{.Names}} {{.Status}}'"
x im call POST "/libraries/$LIB/scan"; im wait 600 >/dev/null
python3 state.py $W > "$PGLAB/scratch/im.guard.after"
xs "diff $PGLAB/scratch/im.guard.before $PGLAB/scratch/im.guard.after && echo 'Immich state identical: it never saw the empty directory'"

h "4 the failure mode WITHOUT that guard: the lowerdir path exists as an empty directory on the bare mount point"
dc stop -t 20 >/dev/null 2>&1
xs "sudo umount $MP && sudo mkdir -p $MP/master/originals && docker compose -f $APP/compose.yml --env-file $APP/.env up -d 2>&1 | tail -1"
sleep 25
xs "docker exec pg_immich_server sh -c 'find /mnt/view -type f | wc -l'"
x im call POST "/libraries/$LIB/scan"; im wait 600 >/dev/null
python3 state.py $W > "$PGLAB/scratch/im.guard.empty"
xs "diff $PGLAB/scratch/im.guard.before $PGLAB/scratch/im.guard.empty | cut -c1-200 | head -24"
h "5 recovery: NAS mounted again, restart, rescan. Does Immich bring the assets back with their state?"
dc stop -t 20 >/dev/null 2>&1
xs "sudo rm -r $MP/master && sudo mount $MP && docker compose -f $APP/compose.yml --env-file $APP/.env up -d 2>&1 | tail -1"
sleep 25
x im call POST "/libraries/$LIB/scan"; im wait 900 >/dev/null
python3 state.py $W > "$PGLAB/scratch/im.guard.recovered"
xs "diff $PGLAB/scratch/im.guard.before $PGLAB/scratch/im.guard.recovered && echo 'Immich state identical after recovery'"
h "6 PhotoPrism back up; write layers and master"
xs "docker compose -f $PP/compose.yml --env-file $PP/.env up -d 2>&1 | tail -1"
rm -f "$SNAP"; upper
