#!/bin/bash
# Part 2a: what does the host notice when an app in a container writes, renames or deletes in its view, and how
# can it tell that a file is complete?   sudo ./p2a_signals.sh
set -u; cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
RW=$NAS/nfs4-ext4/live-p2a; RO=$NAS/nfs4ro-ext4/live-p2a; W=$LOCAL/ext4/live-p2a; V=$PGLAB/scratch/live-views; C=pgl-sig; O=$PGLAB/scratch/live-sig
clean() { docker rm -f $C >/dev/null 2>&1; kill ${PIDS:-} 2>/dev/null; umount -l $V/view 2>/dev/null; rm -rf $RW $W $V $O; }
PIDS=""; clean; mkdir -p $RW/a/d $W/upper $W/work $V/view $O; for i in 1 2 3 4; do echo m$i > $RW/a/m$i.jpg; echo d$i > $RW/a/d/d$i.jpg; done
./swapview.py $V/view $RO $W/upper $W/work >/dev/null
docker run -d --name $C -v $V:/mnt:rslave pgl-inotify sleep 3600 >/dev/null
inotifywait -m -r --timefmt %s --format '%w%f %e' $V/view > $O/view 2>/dev/null & PIDS="$!"
inotifywait -m -r --timefmt %s --format '%w%f %e' $W/upper > $O/upper 2>/dev/null & PIDS="$PIDS $!"
python3 fanwatch.py $V/view > $O/fan 2>&1 & PIDS="$PIDS $!"
sleep 1; docker exec $C ls -R /mnt/view >/dev/null
act() { h "$1"; for f in view upper fan; do : > $O/$f.mark; wc -l < $O/$f > $O/$f.mark; done; docker exec $C sh -c "$2"; sleep .7
  for f in view upper fan; do printf '  %-36s ' "$(case $f in view) echo 'inotify on the mounted view:';; upper) echo 'inotify on the write layer:';; fan) echo 'fanotify, whole view, one mark:';; esac)"
    tail -n +$(( $(cat $O/$f.mark)+1 )) $O/$f | sed "s#$V/view/##; s#$W/upper/##" | grep -vE 'ACCESS|OPEN|ISDIR.*(CLOSE|NOWRITE)|NOWRITE' | awk '!s[$0]++' | paste -sd'|' | cut -c1-330; done; }
act "new file, written in two steps with a pause" 'cd /mnt/view/a; (echo 1; sleep .3; echo 2) > up.jpg'
act "delete a master file" 'rm /mnt/view/a/m1.jpg'
act "rename a master file (copy up + whiteout)" 'mv /mnt/view/a/m2.jpg /mnt/view/a/m2b.jpg'
act "change a master file" 'echo more >> /mnt/view/a/m3.jpg'
act "upload to a temporary name, then rename" 'cd /mnt/view/a; echo x > .part && mv .part done.jpg'
act "delete a master directory" 'rm -r /mnt/view/a/d'
act "new directory with a file in it" 'mkdir /mnt/view/a/n && echo n > /mnt/view/a/n/n1.jpg'
h "is a file still being written? A read lease on the file in the write layer is refused while anybody has it open for writing"
docker exec -d $C python3 -c 'import time; f=open("/mnt/view/a/slow.jpg","wb"); f.write(b"half"); f.flush(); time.sleep(4); f.write(b"-rest"); f.close()'
for t in 0.7 2 3; do sleep $t; echo "  +$t s: size $(stat -c %s $W/upper/a/slow.jpg), $(python3 live.py writer-open $W/upper/a/slow.jpg)"; done
h "the same after the view was swapped while the file was open (writer still on the old view)"
docker exec -d $C python3 -c 'import time; f=open("/mnt/view/a/slow2.jpg","wb"); f.write(b"half"); f.flush(); time.sleep(3); f.write(b"-rest"); f.close()'
sleep .7; ./swapview.py $V/view $RO $W/upper $W/work; echo "  $(python3 live.py writer-open $W/upper/a/slow2.jpg)"; sleep 3; echo "  +3 s: $(python3 live.py writer-open $W/upper/a/slow2.jpg), content $(cat $W/upper/a/slow2.jpg)"
clean
