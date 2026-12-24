#!/bin/bash
# After the master mount died: which entries of a view can still be listed and stat'ed?   sudo ./dead_stat.sh
cd "$(dirname "$0")"; T=names-dead; N=/srv/pglab/nasdisk/ext4/$T; W=/srv/pglab/local/ext4/$T; M=/mnt/pglab/$T; mkdir -p $N/originals $M $W/v
for i in 1 2 3 4 5 6; do echo "photo $i" > $N/originals/p$i.jpg; done; chown -R pglab: $N; chmod 755 $N $N/originals
rclone mount pgnas:$N $M --read-only --allow-other --default-permissions --dir-cache-time 87600h --attr-timeout 0s --contimeout 5s --config=/etc/pglab/rclone.conf & pid=$!
for i in $(seq 50); do mountpoint -q $M && break; sleep .1; done
python3 -B - <<P
import sys; sys.path.insert(0, "../../names"); import names
n = names.Names("$N", "$W/names.json", {"a": {"policy": "stable"}}); n.cycle({"a": None}, {"a": ("$W/n", "$W/u")})
P
mkdir $W/w; mount -t overlay overlay -o lowerdir=$W/n::$M/originals,upperdir=$W/u,workdir=$W/w,xino=off,index=off,metacopy=off,redirect_dir=nofollow $W/v
look() { for i in 1 2 3 4 5 6; do printf '  p%s: %s\n' $i "$(stat -c 'stat ok, %s bytes' $W/v/p$i.jpg 2>&1 | sed 's/.*: //')"; done; }
cat $W/v/p1.jpg $W/v/p2.jpg > /dev/null; echo "p1 and p2 were read, then rclone is killed"; kill -9 $pid; sleep .5
echo "listed: $(ls $W/v | wc -l) of 6"; look; echo 2 > /proc/sys/vm/drop_caches; echo "after drop_caches=2"; look
umount $W/v; umount -l $M; rmdir $M; rm -r /srv/pglab/nasdisk/ext4/names-dead /srv/pglab/local/ext4/names-dead
