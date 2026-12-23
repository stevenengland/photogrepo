#!/bin/bash
# Simulated NAS, part 2: the same NAS disk over SFTP, mounted with rclone by root. Idempotent.
#
#   sshd (own instance, internal-sftp only, key login)  127.0.0.1:$SFTP_PORT, user $SMB_USER
#   $NASDISK/ext4/rclone-lab/master   copy of the test library in repo layout, owned by that user
#   $MNT/rclone-rw   read-write mount        (allow_other, no uid/gid/umask: everything looks 0:0)
#   $MNT/rclone-ro   read-only mount         (same options plus read_only)
#   ($MNT is below /mnt because Ubuntu's AppArmor profile for fusermount3 refuses FUSE mounts
#    anywhere except /mnt, /media, /tmp and home directories, also for root)
#
# Keys and the rclone config are generated on the VM below /etc/pglab, never committed.
# RESET=1 replaces the test library with a fresh copy.
set -euo pipefail
cd "$(dirname "$0")"; . ./lab.env
RCLONE_VERSION=v1.76.1
RCLONE_SHA256=76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31
SFTP_PORT=2022
D=/etc/pglab/sftp
TREE=$NASDISK/ext4/rclone-lab
MNT=/mnt/pglab

# ---- rclone, pinned and verified
if [ "$(rclone version 2>/dev/null | awk 'NR==1{print $2}')" != "$RCLONE_VERSION" ]; then
  t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
  curl -fsSL -o "$t/rclone.zip" "https://downloads.rclone.org/$RCLONE_VERSION/rclone-$RCLONE_VERSION-linux-amd64.zip"
  echo "$RCLONE_SHA256  $t/rclone.zip" | sha256sum -c --quiet
  python3 -I -m zipfile -e "$t/rclone.zip" "$t/x"
  sudo install -m 755 "$t/x/rclone-$RCLONE_VERSION-linux-amd64/rclone" /usr/local/bin/rclone
fi
sudo ln -sfn /usr/local/bin/rclone /sbin/mount.rclone      # lets mount(8) and fstab use type "rclone"

# ---- SFTP server, loopback only, separate from the system sshd
sudo mkdir -p "$D"; sudo chmod 755 "$D"
sudo test -f "$D/host_key"   || sudo ssh-keygen -q -t ed25519 -N '' -C pglab-host   -f "$D/host_key"
sudo test -f "$D/client_key" || sudo ssh-keygen -q -t ed25519 -N '' -C pglab-client -f "$D/client_key"
sudo install -m 644 "$D/client_key.pub" "$D/authorized_keys"
echo "[127.0.0.1]:$SFTP_PORT $(sudo cut -d' ' -f1,2 "$D/host_key.pub")" | sudo tee "$D/known_hosts" >/dev/null
sudo tee "$D/sshd_config" >/dev/null <<CONF
ListenAddress 127.0.0.1:$SFTP_PORT
HostKey $D/host_key
PidFile /run/pglab-sftp.pid
AllowUsers $SMB_USER
AuthorizedKeysFile $D/authorized_keys
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM yes
AllowTcpForwarding no
X11Forwarding no
Subsystem sftp internal-sftp
ForceCommand internal-sftp -u 0022
CONF
sudo tee /etc/systemd/system/pglab-sftp.service >/dev/null <<UNIT
[Unit]
Description=photogrepo lab: SFTP server on loopback (rclone test NAS)
RequiresMountsFor=$NASDISK/ext4
After=network.target
[Service]
RuntimeDirectory=sshd
RuntimeDirectoryPreserve=yes
ExecStart=/usr/sbin/sshd -D -f $D/sshd_config
Restart=on-failure
[Install]
WantedBy=multi-user.target
UNIT
sudo tee /etc/pglab/rclone.conf >/dev/null <<CONF
[pgnas]
type = sftp
host = 127.0.0.1
port = $SFTP_PORT
user = $SMB_USER
key_file = $D/client_key
known_hosts_file = $D/known_hosts
shell_type = none
CONF
sudo chmod 600 /etc/pglab/rclone.conf

# ---- test library: a copy, so nothing here touches the master the apps use
if [ "${RESET:-0}" = 1 ]; then sudo rm -rf "$TREE/master"; fi
if ! sudo test -d "$TREE/master/originals"; then
  sudo mkdir -p "$TREE/master"/{trash,derived,meta,state}
  sudo cp -r --preserve=timestamps "$NASDISK/ext4/master/originals" "$TREE/master/originals"
  sudo chown -R "$SMB_USER:$SMB_USER" "$TREE"; sudo chmod -R u=rwX,go=rX "$TREE"
fi

# ---- mounts, the way fstab does it: root, allow_other, nothing about ownership
for m in rw ro; do
  sudo mkdir -p "$MNT/rclone-$m"
  o="config=/etc/pglab/rclone.conf,allow_other,noauto,_netdev"; [ $m = ro ] && o="ro,read_only,$o"
  grep -q " $MNT/rclone-$m " /etc/fstab || echo "pgnas:$TREE $MNT/rclone-$m rclone $o 0 0  # pglab" | sudo tee -a /etc/fstab >/dev/null
done
sudo tee /etc/systemd/system/pglab-rclone.service >/dev/null <<UNIT
[Unit]
Description=photogrepo lab: rclone mounts of the SFTP test NAS
Wants=pglab-sftp.service
After=pglab-sftp.service
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'for m in rw ro; do mountpoint -q $MNT/rclone-\$m || mount $MNT/rclone-\$m; done'
ExecStop=/bin/sh -c 'for m in rw ro; do ! mountpoint -q $MNT/rclone-\$m || umount $MNT/rclone-\$m; done'
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable -q --now pglab-sftp.service
for _ in $(seq 20); do ss -ltn | grep -q "127.0.0.1:$SFTP_PORT " && break; sleep .5; done
sudo systemctl enable -q --now pglab-rclone.service
findmnt -t fuse.rclone -o TARGET,SOURCE,FSTYPE,OPTIONS
