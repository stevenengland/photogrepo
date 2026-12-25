#!/bin/bash
# Create the simulated disks: three "NAS" filesystems and three local filesystems
# (ext4, xfs, btrfs each) as sparse images on loop devices. Idempotent.
set -euo pipefail
cd "$(dirname "$0")"; . ./lab.env
sudo mkdir -p "$IMG_DIR" "$NASDISK" "$NAS" "$LOCAL"
for role in nas local; do
  for fs in $FSTYPES; do
    img=$IMG_DIR/$role-$fs.img
    [ "$role" = nas ] && mp=$NASDISK/$fs || mp=$LOCAL/$fs
    if [ ! -f "$img" ]; then
      sudo truncate -s "$IMG_SIZE" "$img"
      case $fs in
        ext4)  sudo mkfs.ext4 -q -L "pg-$role-ext4" "$img" ;;
        xfs)   sudo mkfs.xfs -q -L "pg$role" "$img" ;;      # xfs labels: max 12 chars
        btrfs) sudo mkfs.btrfs -q -L "pg-$role-btrfs" "$img" ;;
      esac
    fi
    sudo mkdir -p "$mp"
    grep -q " $mp " /etc/fstab || echo "$img $mp $fs loop,nofail 0 0  # pglab" | sudo tee -a /etc/fstab >/dev/null
    mountpoint -q "$mp" || sudo mount "$mp"
    sudo chmod 755 "$mp"
  done
done
sudo systemctl daemon-reload
findmnt -rno TARGET,FSTYPE,SIZE,SOURCE | grep "$PGLAB" || true
