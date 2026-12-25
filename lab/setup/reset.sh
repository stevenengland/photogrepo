#!/bin/bash
# Reset the test state of the lab VM. Proxmox snapshots are the owner's; this script is
# the lab's own way back to a known state.
#
#   reset.sh scratch   unmount stray test overlays, clear scratch dirs and block-test leftovers
#   reset.sh apps      stop the app stacks, delete app state, write layers and the test library
#                      (run 40-apps.sh afterwards to rebuild)
#   reset.sh nas       scratch + apps, then remove NFS/SMB exports, mounts, loop disks and images
#   reset.sh all       nas + Incus container, firewall table and systemd units of the lab
# Packages and Docker images are kept.
set -u
cd "$(dirname "$0")"; . ./lab.env
level=${1:?usage: reset.sh scratch|apps|nas|all}
say() { echo "== $*"; }

do_scratch() {
  say "unmount test overlays below $PGLAB/scratch"
  awk '$3=="overlay" || $3=="fuse.fuse-overlayfs" {print $2}' /proc/mounts | grep "^$PGLAB/scratch" | sort -r | while read -r m; do sudo umount "$m" || sudo umount -l "$m"; done
  mountpoint -q "$PGLAB/scratch/tmpfs" && sudo umount "$PGLAB/scratch/tmpfs"
  docker ps -aq --filter name=pgb- | xargs -r docker rm -f >/dev/null
  docker volume ls -q --filter name=pgb- | xargs -r docker volume rm >/dev/null
  sudo rm -rf "$PGLAB/scratch"
  for fs in $FSTYPES; do
    sudo rm -rf "$LOCAL/$fs"/pgo-test-* "$LOCAL/$fs"/blockb "$LOCAL/$fs"/_stale "$NASDISK/$fs"/pgo-test-* "$NASDISK/$fs"/_stale "$NASDISK/$fs"/master-lxc
  done
}

do_apps() {
  say "stop app stacks"
  for app in immich photoprism; do
    f=../apps/$app/compose.yml
    [ -f "$f" ] && docker compose -f "$f" --env-file "../apps/$app/.env" down -v --remove-orphans 2>/dev/null
  done
  say "unmount views"
  awk '$3=="overlay" {print $2}' /proc/mounts | grep "^$PGLAB/views" | sort -r | while read -r m; do sudo umount "$m"; done
  say "delete app state, write layers, test library"
  sudo rm -rf "$PGLAB/apps" "$PGLAB/views" "$LOCAL/ext4/views" "$NASDISK/ext4/master"
}

do_nas() {
  say "unmount NAS mounts"
  sudo systemctl disable -q --now pglab-mounts.service 2>/dev/null
  [ -x /usr/local/sbin/pglab-mounts ] && sudo /usr/local/sbin/pglab-mounts down
  say "remove exports and shares"
  sudo rm -f /etc/exports.d/pglab.exports /etc/nfs.conf.d/pglab.conf; sudo exportfs -ra 2>/dev/null
  [ -f /etc/samba/smb.conf.pglab-orig ] && sudo mv /etc/samba/smb.conf.pglab-orig /etc/samba/smb.conf
  sudo systemctl restart nfs-server smbd 2>/dev/null
  sudo smbpasswd -x "$SMB_USER" >/dev/null 2>&1; sudo rm -rf "$(dirname "$SMB_CRED")"
  say "unmount and delete loop disks"
  for fs in $FSTYPES; do
    for mp in "$NASDISK_RO/$fs" "$NASDISK/$fs" "$LOCAL/$fs"; do mountpoint -q "$mp" && sudo umount "$mp"; done
  done
  sudo sed -i '/# pglab$/d' /etc/fstab; sudo systemctl daemon-reload
  sudo rm -rf "$IMG_DIR" "$NASDISK" "$NASDISK_RO" "$NAS" "$LOCAL"
}

do_all() {
  say "remove Incus test container, firewall table and lab units"
  sudo incus delete -f pgb-lxc 2>/dev/null
  for u in pglab-mounts pglab-firewall pglab-incus-forward; do sudo systemctl disable -q --now $u.service 2>/dev/null; sudo rm -f /etc/systemd/system/$u.service; done
  sudo nft delete table inet pglab 2>/dev/null
  sudo rm -f /etc/nftables.d-pglab.nft /usr/local/sbin/pglab-mounts /usr/local/sbin/pglab-incus-forward
  sudo systemctl daemon-reload
  sudo rm -rf "$PGLAB"
}

case $level in
  scratch) do_scratch ;;
  apps)    do_apps ;;
  nas)     do_scratch; do_apps; do_nas ;;
  all)     do_scratch; do_apps; do_nas; do_all ;;
  *)       echo "unknown level: $level" >&2; exit 2 ;;
esac
say "done ($level)"
