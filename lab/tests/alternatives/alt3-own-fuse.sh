#!/bin/bash
# Alternative: an own FUSE filesystem in the data path. Not a prototype of the live view, only the
# cost floor: the cloud lab's read-only passthrough (Python, mfusepy, no kernel passthrough) in front
# of the same NFS mount, compared with the kernel overlay.
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
LOWER=$NAS/nfs4ro-ext4/master/originals; VENV=$PGLAB/scratch/venv-fuse; M=$PGLAB/scratch/alt-passfs; MK=$PGLAB/scratch/alt-kernel-merged; W=$LOCAL/ext4/alt-own
[ -x "$VENV/bin/python" ] || { python3 -m venv "$VENV" && "$VENV/bin/pip" -q install mfusepy; }
sudo umount "$M" "$MK" 2>/dev/null; sudo rm -rf "$W"; sudo mkdir -p "$M" "$MK" "$W/u" "$W/w"
h "versions"; xs "$VENV/bin/pip list 2>/dev/null | grep -i fuse; fusermount3 --version"
sudo sh -c "head -c 314572800 /dev/urandom > $NASDISK/ext4/master/originals/_big.bin"; sleep 1
sudo "$VENV/bin/python" ../../cloud-lab-2026-12-23/overlay/tools/passfs.py "$LOWER" "$M" > "$PGLAB/scratch/passfs.log" 2>&1 &
sleep 3
sudo mount -t overlay overlay -o "lowerdir=$LOWER,upperdir=$W/u,workdir=$W/w,xino=off,index=off,metacopy=off,redirect_dir=nofollow" "$MK"
h "read throughput, 300 MiB file, cold cache: NFS mount directly, kernel overlay, Python FUSE passthrough"
for p in "$LOWER" "$MK" "$M"; do sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'; xs "sudo dd if=$p/_big.bin of=/dev/null bs=1M 2>&1 | tail -1 | sed 's/.*s, //'"; done
h "metadata walk over 280 files, cold cache"
for p in "$LOWER" "$MK" "$M"; do sudo sh -c 'echo 3 > /proc/sys/vm/drop_caches'; xs "sudo /usr/bin/time -f '%e s' find $p -type f 2>&1 | tail -1"; done
h "if the FUSE process dies, what do readers see?"
xs "sudo pkill -9 -f passfs.py; sleep 1; sudo ls $M 2>&1 | head -2"
sudo umount -l "$M" 2>/dev/null; sudo umount "$MK"; sudo rm -f "$NASDISK/ext4/master/originals/_big.bin"; sudo rm -rf "$W"
