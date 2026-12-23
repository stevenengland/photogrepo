#!/bin/bash
# Alternative: fuse-overlayfs instead of the kernel overlay (for hosts where the kernel mount is not allowed).
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
LOWER=$NAS/nfs4ro-ext4/master/originals
W=$LOCAL/ext4/alt-fuse; M=$PGLAB/scratch/alt-fuse-merged; MK=$PGLAB/scratch/alt-kernel-merged
sudo umount "$M" "$MK" 2>/dev/null; sudo rm -rf "$W"; sudo mkdir -p "$W"/{u-root,w-root,u-user,w-user,u-k,w-k} "$M" "$MK"; sudo chown "$(id -u)" "$W"/u-user "$W"/w-user "$M"
ACT='rm $M/2022/01/IMG_0001.jpg && echo file-delete ok; rm -r $M/2022/02 && echo dir-delete ok; python3 -c "import os,sys; os.rename(sys.argv[1]+\"/2022/03\", sys.argv[1]+\"/2022/03-renamed\")" $M && echo "rename(2) of a lower dir ok"; chmod 600 $M/2022/04/IMG_0022.jpg && echo chmod ok; echo new > $M/2022/04/NEW.jpg && echo new-file ok'
h "version"; xs "fuse-overlayfs --version | head -2"
h "1 as root, lower = read-only NFS mount"
x sudo fuse-overlayfs -o "lowerdir=$LOWER,upperdir=$W/u-root,workdir=$W/w-root,allow_other" "$M"
xs "sudo env M=$M bash -c '$ACT'"
xs "sudo python3 ../lib/upper_ls.py $W/u-root | head -12; sudo getfattr -d -m - $W/u-root/2022/03-renamed $W/u-root/2022/04/IMG_0022.jpg 2>/dev/null | grep -v '^$' | cut -c1-120"
xs "sudo python3 ../../reconciler/classify_upper.py --lower $LOWER --upper $W/u-root | python3 -c \"import json,sys; d=json.load(sys.stdin); print(d['summary'], d['whiteout_representations_seen'], d['overlay_xattr_namespaces_seen'])\""
h "2 the same view in an unprivileged Docker container (bind mount of the FUSE mount)"
xs "docker run --rm -v $M:/data alpine:3 sh -c 'ls /data/2022 | tr \"\\n\" \" \"; rm /data/2022/05/IMG_0030.jpg && echo delete-in-container ok'"
h "3 read throughput: 300 MiB file in the upper-less view, cold cache, kernel overlay vs fuse-overlayfs vs direct"
sudo sh -c "head -c 314572800 /dev/urandom > $NASDISK/ext4/master/originals/_big.bin"; sleep 1
sudo mount -t overlay overlay -o "lowerdir=$LOWER,upperdir=$W/u-k,workdir=$W/w-k,xino=off,index=off,metacopy=off,redirect_dir=nofollow" "$MK"
for p in "$LOWER" "$MK" "$M"; do sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'; xs "dd if=$p/_big.bin of=/dev/null bs=1M 2>&1 | tail -1 | sed 's/.*s, //'"; done
h "4 metadata walk: find over the whole view (cold cache)"
for p in "$LOWER" "$MK" "$M"; do sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'; xs "/usr/bin/time -f '%e s' find $p -type f 2>&1 | tail -1"; done
sudo umount "$MK"; sudo umount "$M"; sudo rm -f "$NASDISK/ext4/master/originals/_big.bin"
h "5 as an ordinary user (no root, no capabilities)"
x fuse-overlayfs -o "lowerdir=$LOWER,upperdir=$W/u-user,workdir=$W/w-user" "$M"
xs "env M=$M bash -c '$ACT'"
xs "sudo python3 ../lib/upper_ls.py $W/u-user | head -12; getfattr -d -m - $W/u-user/2022/03-renamed 2>/dev/null | grep -v '^$' | cut -c1-120"
xs "sudo python3 ../../reconciler/classify_upper.py --lower $LOWER --upper $W/u-user | python3 -c \"import json,sys; d=json.load(sys.stdin); print(d['summary'], d['whiteout_representations_seen'], d['overlay_xattr_namespaces_seen'], d['warnings'])\""
fusermount3 -u "$M" 2>/dev/null || sudo umount "$M"; sudo rm -rf "$W"
