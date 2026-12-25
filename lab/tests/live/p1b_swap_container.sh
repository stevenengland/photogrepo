#!/bin/bash
# Part 1b: swap the view underneath a RUNNING container (NFS v4.2 lower, master changed through the rw mount).
#   sudo flock /srv/pglab/scratch/caches.lock ./p1b_swap_container.sh
# In the container: a loop lists a directory and reads a file as fast as it can, one process writes an upload
# during the swaps, one holds a master file open, inotifywait watches a directory.
set -u; cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
RW=$NAS/nfs4-ext4/live-p1b; RO=$NAS/nfs4ro-ext4/live-p1b; W=$LOCAL/ext4/live-p1b; V=$PGLAB/scratch/live-views; C=pgl-swap
OPT=xino=off,index=off,metacopy=off,redirect_dir=nofollow
clean() { umount -l $V/view 2>/dev/null; for g in $PGLAB/scratch/live-gen/*; do umount -l $g 2>/dev/null; done; rm -rf --one-file-system $PGLAB/scratch/live-gen; docker rm -f $C >/dev/null 2>&1; umount -l $V/view 2>/dev/null; rm -rf $RW $W $V; }
clean; mkdir -p $RW/a $W/upper $W/work $V/view; for i in $(seq 50); do echo old$i > $RW/a/f$i.jpg; done
./swapview.py $V/view $RO $W/upper $W/work
docker build -q -t pgl-inotify - >/dev/null <<<'FROM alpine:3
RUN apk add -q --no-cache inotify-tools python3'
docker run -d --name $C -v $V:/mnt:rslave pgl-inotify sleep 3600 >/dev/null
docker exec -d $C sh -c 'inotifywait -m -e create,delete,moved_to,modify /mnt/view/a > /tmp/ino 2>&1'
docker exec -d $C python3 -c '
import os,time,collections
c=collections.Counter(); t=time.time(); worst=0; bad=None
while not os.path.exists("/tmp/stop"):
    try:
        n=len([x for x in os.listdir("/mnt/view/a") if x.startswith("f")]); k="listing of %d files" % n if n>=48 else "SHORT listing (%d)" % n
    except OSError as e: k="listing error "+e.strerror
    c[k]+=1
    try: r=open("/mnt/view/a/f1.jpg").read().strip(); k="read f1: "+r
    except OSError as e: k="read error "+e.strerror
    c[k]+=1
open("/tmp/loop","w").write("\n".join("  %-34s %d" % x for x in sorted(c.items()))+"\n")'
docker exec -d $C python3 -c '
import time
f=open("/mnt/view/a/upload.jpg","w",buffering=1)
for i in range(120): f.write("%04d\n" % i); time.sleep(.05)
f.close(); open("/tmp/up","w").write("done")'
docker exec -d $C python3 -c '
import os,time
f=open("/mnt/view/a/f9.jpg"); f.read()
while not os.path.exists("/tmp/stop"): time.sleep(.1)
f.seek(0); open("/tmp/held","w").write(f.read())'
sleep 1.5
change() { echo "$1" > $RW/a/.t; mv $RW/a/.t $RW/a/f1.jpg; echo "$1" > $RW/a/f9.jpg; echo x > $RW/a/fnew-$1.jpg; rm $RW/a/f$2.jpg; sync; }
h "method: ${1:-beneath}; three changes to the master, each followed by the refresh ("gen" drops no cache)"
for n in 1 2 3; do
  change new$n $((40+n)); s=$(date +%s%N); [ "${1:-}" = gen ] || echo 2 > /proc/sys/vm/drop_caches; d=$(date +%s%N)
  if [ "${1:-beneath}" = beneath ]; then ./swapview.py $V/view $RO $W/upper $W/work >/dev/null || exit 1
  elif [ "$1" = gen ]; then   # new NFS mount of the master per generation, then swap beneath; the old one is detached
    mkdir -p $PGLAB/scratch/live-gen/$n; mount -t nfs -o ro,vers=4.2,nosharecache 127.0.0.1:$NASDISK_RO/ext4 $PGLAB/scratch/live-gen/$n
    ./swapview.py $V/view $PGLAB/scratch/live-gen/$n/live-p1b $W/upper $W/work >/dev/null || exit 1
    [ $n -gt 1 ] && umount -l $PGLAB/scratch/live-gen/$((n-1))
  else umount -l $V/view; mount -t overlay overlay -o lowerdir=$RO,upperdir=$W/upper,workdir=$W/work,$OPT $V/view; fi
  e=$(date +%s%N); echo "  swap $n: drop_caches $(( (d-s)/1000000 )) ms, swap $(( (e-d)/1000000 )) ms, container sees f1=$(docker exec $C cat /mnt/view/a/f1.jpg) new file: $(docker exec $C ls /mnt/view/a | grep -c fnew-new$n) deleted file gone: $(docker exec $C sh -c "[ -e /mnt/view/a/f$((40+n)).jpg ] && echo no || echo yes")"
  sleep 1
done
until docker exec $C test -e /tmp/up; do sleep .3; done
docker exec $C sh -c 'echo after > /mnt/view/a/after-swap.jpg; touch /tmp/stop'; sleep 1.5
h "what the reading loop saw (counts)"; docker exec $C cat /tmp/loop
h "upload that ran across all swaps: lines in the new view and in the write layer (120 written)"; echo "  $(docker exec $C sh -c 'wc -l < /mnt/view/a/upload.jpg') $(wc -l < $W/upper/a/upload.jpg)"
h "file held open since before the swaps reads"; echo "  $(docker exec $C cat /tmp/held)  (master now: $(cat $RW/a/f9.jpg))"
h "events the app's inotify watch got (created after the swaps: after-swap.jpg)"; docker exec $C cat /tmp/ino | sort | uniq -c | sort -rn | head -5; docker exec $C grep -c after-swap /tmp/ino
h "mounts of the view: host $(grep -c " $V/view " /proc/mounts), container $(docker exec $C grep -c ' /mnt/view ' /proc/mounts)"
clean
