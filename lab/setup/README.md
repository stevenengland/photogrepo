# lab/setup

Scripts that build the VM test lab from scratch. Run them in order; each is idempotent.

| Script | What it does |
|---|---|
| `lab.env` | Paths and names shared by all scripts. Everything lives below `/srv/pglab`. |
| `00-packages.sh` | apt packages: NFS server, Samba, cifs-utils, xfs/btrfs/ZFS tools, par2, exiftool, fuse-overlayfs, Incus, ffmpeg. Docker must already be there. |
| `10-disks.sh` | Six sparse 20 GB images on loop devices: `nasdisk/{ext4,xfs,btrfs}` (the simulated NAS) and `local/{ext4,xfs,btrfs}` (local disks of the app host). |
| `20-nas.sh` | NFS (v3 + v4.2) and SMB exports of the NAS disks, bound to loopback and firewalled, mounted back under `nas/`: `nfs4-*`, `nfs3-*` (rw, no_root_squash), `nfs4ro-*` (ro, root_squash), `smb-*`, `smbro-*`. |
| `21-rclone.sh` | rclone 1.76.1 (checksum verified) and an own SFTP server on loopback as a second kind of NAS, with a copy of the test library. Mounted with rclone's defaults under `/mnt/pglab/rclone-{ro,rw}`: fine for tests, not for a view (see `lab/results/2026-12-23-rclone/`). `RESET=1` renews the library. |
| `25-incus.sh` | Incus (LXC) with a local bridge, plus the forward rule Docker's firewall needs. |
| `30-testdata.py`, `31-portraits.sh` | Synthetic test library with EXIF dates, sidecars, videos; public-domain portraits for face recognition. |
| `05-swap.sh` | 4 GB swap file (the VM has about 7 GB RAM). |
| `40-apps.sh` | Test library in repo layout, Immich and PhotoPrism per Compose on their overlay views, Immich admin and external library. |
| `90-status.sh` | Mounts, exports, listeners, firewall. |
| `reset.sh` | Back to a known state: `scratch`, `apps`, `nas`, `all`. |

Mounts come back after a reboot: loop disks through `/etc/fstab`, network mounts through `pglab-mounts.service` (ordered before Docker).

No secrets are stored in the repo. The SMB password is generated on the VM into `/etc/pglab/smb.cred`.
