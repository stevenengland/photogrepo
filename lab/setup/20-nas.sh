#!/bin/bash
# Simulated NAS inside the VM: export the three NAS disks via NFS and SMB, bound to
# loopback only, and mount them back the way an app host would. Idempotent.
#
#   NFS  $NASDISK/<fs>     rw, no_root_squash     -> $NAS/nfs4-<fs>, $NAS/nfs3-<fs>
#   NFS  $NASDISK_RO/<fs>  ro, root_squash        -> $NAS/nfs4ro-<fs>
#        (same disk through a bind mount: one client cannot get two option sets for
#         one export path, and a second loopback address is folded into the first
#         connection by the NFSv4 client)
#   SMB  //127.0.0.1/pg-<fs>     read-write       -> $NAS/smb-<fs>
#   SMB  //127.0.0.1/pg-<fs>-ro  read-only        -> $NAS/smbro-<fs>
set -euo pipefail
cd "$(dirname "$0")"; . ./lab.env

# ---- firewall: belt and braces, nothing of the lab NAS is reachable from outside the VM
sudo tee /etc/nftables.d-pglab.nft >/dev/null <<'NFT'
table inet pglab
delete table inet pglab
table inet pglab {
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "lo" accept
    tcp dport { 111, 139, 445, 2049, 20048, 32765, 32803 } drop
    udp dport { 111, 137, 138, 2049, 20048, 32765, 32803 } drop
  }
}
NFT
sudo nft -f /etc/nftables.d-pglab.nft
sudo tee /etc/systemd/system/pglab-firewall.service >/dev/null <<'UNIT'
[Unit]
Description=photogrepo lab: keep NFS/SMB test services local
Before=nfs-server.service smbd.service network-pre.target
Wants=network-pre.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/nftables.d-pglab.nft
[Install]
WantedBy=multi-user.target
UNIT

# ---- NFS server
for fs in $FSTYPES; do
  sudo mkdir -p "$NASDISK_RO/$fs"
  grep -q " $NASDISK_RO/$fs " /etc/fstab || echo "$NASDISK/$fs $NASDISK_RO/$fs none bind,nofail,x-systemd.requires-mounts-for=$NASDISK/$fs 0 0  # pglab" | sudo tee -a /etc/fstab >/dev/null
  mountpoint -q "$NASDISK_RO/$fs" || sudo mount "$NASDISK_RO/$fs"
done
sudo mkdir -p /etc/nfs.conf.d /etc/exports.d
sudo tee /etc/nfs.conf.d/pglab.conf >/dev/null <<NFSCONF
[nfsd]
host=$NFS_ADDR
vers3=y
vers4=y
[mountd]
port=20048
[statd]
port=32765
[lockd]
port=32803
udp-port=32803
NFSCONF
{
  i=0
  for fs in $FSTYPES; do
    i=$((i+1))
    echo "$NASDISK/$fs $NFS_ADDR(rw,sync,no_subtree_check,no_root_squash,fsid=10$i)"
    echo "$NASDISK_RO/$fs $NFS_ADDR(ro,sync,no_subtree_check,root_squash,fsid=20$i)"
  done
} | sudo tee /etc/exports.d/pglab.exports >/dev/null
sudo systemctl enable -q nfs-server
sudo systemctl restart nfs-server
sudo exportfs -ra

# ---- SMB server
if [ ! -f "$SMB_CRED" ]; then
  sudo mkdir -p "$(dirname "$SMB_CRED")"
  pw=$(head -c 18 /dev/urandom | base64 | tr -d '/+=')
  printf 'username=%s\npassword=%s\n' "$SMB_USER" "$pw" | sudo tee "$SMB_CRED" >/dev/null
  sudo chmod 600 "$SMB_CRED"
fi
id "$SMB_USER" >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin "$SMB_USER"
pw=$(sudo sed -n 's/^password=//p' "$SMB_CRED")
printf '%s\n%s\n' "$pw" "$pw" | sudo smbpasswd -s -a "$SMB_USER" >/dev/null
[ -f /etc/samba/smb.conf.pglab-orig ] || sudo cp /etc/samba/smb.conf /etc/samba/smb.conf.pglab-orig
{
  cat <<SMBCONF
# photogrepo lab: written by lab/setup/20-nas.sh
[global]
   workgroup = WORKGROUP
   server role = standalone server
   interfaces = lo
   bind interfaces only = yes
   disable netbios = yes
   smb ports = 445
   server min protocol = SMB3
   map to guest = never
   load printers = no
   printcap name = /dev/null
   log file = /var/log/samba/log.%m
   max log size = 1000
SMBCONF
  for fs in $FSTYPES; do
    printf '[pg-%s]\n   path = %s\n   read only = no\n   valid users = %s\n   force user = root\n   force group = root\n' "$fs" "$NASDISK/$fs" "$SMB_USER"
    printf '[pg-%s-ro]\n   path = %s\n   read only = yes\n   valid users = %s\n   force user = root\n   force group = root\n' "$fs" "$NASDISK/$fs" "$SMB_USER"
  done
} | sudo tee /etc/samba/smb.conf >/dev/null
sudo systemctl disable -q --now nmbd 2>/dev/null || true
sudo systemctl enable -q smbd
sudo systemctl restart smbd

# ---- client side: mount the exports back
add_fstab() { # mountpoint line
  sudo mkdir -p "$1"
  grep -q " $1 " /etc/fstab || echo "$2  # pglab" | sudo tee -a /etc/fstab >/dev/null
}
for fs in $FSTYPES; do
  add_fstab "$NAS/nfs4-$fs"   "$NFS_ADDR:$NASDISK/$fs $NAS/nfs4-$fs nfs4 vers=4.2,noauto,_netdev 0 0"
  add_fstab "$NAS/nfs3-$fs"   "$NFS_ADDR:$NASDISK/$fs $NAS/nfs3-$fs nfs vers=3,nolock,noauto,_netdev 0 0"
  add_fstab "$NAS/nfs4ro-$fs" "$NFS_ADDR:$NASDISK_RO/$fs $NAS/nfs4ro-$fs nfs4 vers=4.2,ro,noauto,_netdev 0 0"
  add_fstab "$NAS/smb-$fs"    "//127.0.0.1/pg-$fs $NAS/smb-$fs cifs credentials=$SMB_CRED,vers=3.1.1,noauto,_netdev 0 0"
  add_fstab "$NAS/smbro-$fs"  "//127.0.0.1/pg-$fs-ro $NAS/smbro-$fs cifs credentials=$SMB_CRED,vers=3.1.1,ro,noauto,_netdev 0 0"
done
sudo install -m 755 pglab-mounts /usr/local/sbin/pglab-mounts
sudo sed -i "s#^PGLAB=.*#PGLAB=$PGLAB#" /usr/local/sbin/pglab-mounts
sudo tee /etc/systemd/system/pglab-mounts.service >/dev/null <<'UNIT'
[Unit]
Description=photogrepo lab: mount the simulated NAS exports back
After=nfs-server.service smbd.service local-fs.target network-online.target
Wants=nfs-server.service smbd.service network-online.target
Before=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/pglab-mounts up
ExecStop=/usr/local/sbin/pglab-mounts down
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable -q pglab-firewall.service pglab-mounts.service
sudo /usr/local/sbin/pglab-mounts up
./90-status.sh
