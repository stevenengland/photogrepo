#!/bin/bash
# Alternative: a writable btrfs snapshot / ZFS clone per app instead of an overlay (optional accelerator;
# only possible where the master itself lives on btrfs or ZFS on the same machine).
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
SRC=$NASDISK/ext4/master/originals
ACT='rm $V/2022/01/IMG_0001.jpg; rm -r $V/2022/02; python3 -c "import os,sys; os.rename(sys.argv[1]+\"/2022/03\", sys.argv[1]+\"/2022/03-renamed\")" $V && echo "rename(2) of a directory ok"; chmod 600 $V/2022/04/IMG_0022.jpg; touch -d 2020-01-01 $V/2022/04/IMG_0023.jpg; echo x >> $V/2022/04/IMG_0024.jpg; echo new > $V/2022/04/NEW.jpg; mv $V/2022/05/IMG_0030.jpg $V/2022/05/IMG_0030_renamed.jpg'

h "A btrfs: master subvolume, read-only snapshot, writable snapshot as the app's view"
B=$NASDISK/btrfs/alt; sudo btrfs subvolume delete "$B"/* >/dev/null 2>&1; sudo rm -rf "$B"; sudo mkdir -p "$B"
xs "sudo btrfs subvolume create $B/master >/dev/null && sudo cp -a $SRC/2022 $B/master/ && sudo btrfs subvolume snapshot -r $B/master $B/snap1 && sudo btrfs subvolume snapshot $B/snap1 $B/view-app"
sync; xs "sudo btrfs filesystem du -s $B/master $B/view-app | tail -2"
xs "sudo env V=$B/view-app bash -c '$ACT'"
h "A1 what the app did, read back as a send stream against the snapshot (no data)"
xs "sudo btrfs subvolume snapshot -r $B/view-app $B/view-app.ro >/dev/null && sudo btrfs send -q --no-data -p $B/snap1 $B/view-app.ro | sudo btrfs receive --dump | awk '{print \$1, \$2, \$3, \$4}' | sed 's#\\./view-app.ro/##g' | grep -v '^utimes' | cut -c1-150"
h "A2 the master subvolume and its snapshot are untouched; space used by the view"
xs "cd $B && sudo sh -c 'cd master && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum'; sudo sh -c 'cd $SRC && find ./2022 -type f -print0 | sort -z | xargs -0 sha256sum | sed \"s#  \\./#  ./#\" | sha256sum'"
sync; xs "sudo btrfs filesystem du -s $B/master $B/view-app | tail -2"
h "A3 the clone through NFS: can the app host use it? (the NAS would have to create snapshots on request)"
xs "ls $NAS/nfs4-btrfs/alt/ | tr '\n' ' '; ls $NAS/nfs4-btrfs/alt/view-app 2>&1 | head -2 | tr '\n' ' '"
sudo btrfs subvolume delete "$B"/view-app.ro "$B"/view-app "$B"/snap1 "$B"/master >/dev/null 2>&1; sudo rmdir "$B"

h "B ZFS: dataset, snapshot, clone as the app's view, zfs diff"
IMG=$IMG_DIR/alt-zfs.img; sudo zpool destroy pgalt 2>/dev/null; sudo rm -f "$IMG"; sudo truncate -s 4G "$IMG"
xs "sudo zpool create -m $PGLAB/scratch/pgalt pgalt $IMG && sudo zfs create pgalt/master && sudo cp -a $SRC/2022 $PGLAB/scratch/pgalt/master/ && sudo zfs snapshot pgalt/master@s1 && sudo zfs clone pgalt/master@s1 pgalt/view-app && zfs version | head -1"
xs "sudo env V=$PGLAB/scratch/pgalt/view-app bash -c '$ACT'"
h "B1 zfs diff of the clone against the snapshot"
xs "sudo zfs diff -F pgalt/master@s1 pgalt/view-app | sed 's#$PGLAB/scratch/pgalt/view-app/##g' | cut -c1-150"
h "B2 space: the clone holds only what changed"
xs "sudo zfs list -o name,used,refer -r pgalt | sed 's/^/ /'"
h "B3 overlay on top of a ZFS lower and with a ZFS upper"
sudo mkdir -p $PGLAB/scratch/pgalt/master/.. $PGLAB/scratch/zm; sudo zfs create pgalt/upper; sudo mkdir -p $PGLAB/scratch/pgalt/upper/u $PGLAB/scratch/pgalt/upper/w
xs "sudo mount -t overlay overlay -o lowerdir=$PGLAB/scratch/pgalt/master,upperdir=$PGLAB/scratch/pgalt/upper/u,workdir=$PGLAB/scratch/pgalt/upper/w,xino=off,index=off,metacopy=off,redirect_dir=nofollow $PGLAB/scratch/zm && sudo rm $PGLAB/scratch/zm/2022/01/IMG_0002.jpg && sudo python3 ../lib/upper_ls.py $PGLAB/scratch/pgalt/upper/u | head -4; sudo umount $PGLAB/scratch/zm"
sudo zpool destroy pgalt; sudo rm -f "$IMG"
