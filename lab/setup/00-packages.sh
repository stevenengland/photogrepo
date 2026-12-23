#!/bin/bash
# Install everything the lab needs. Idempotent.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo apt-get install -y -qq \
  nfs-kernel-server samba smbclient cifs-utils \
  xfsprogs btrfs-progs zfsutils-linux \
  par2 libimage-exiftool-perl \
  fuse3 fuse-overlayfs bindfs attr inotify-tools \
  incus nftables \
  ffmpeg imagemagick python3-pil python3-venv fio jq tmux
command -v docker >/dev/null || { echo "docker is missing: install docker-ce + compose plugin first" >&2; exit 1; }
docker compose version
