#!/bin/bash
# The lab VM has about 7 GB RAM; Immich (with machine learning) plus PhotoPrism get close
# to that. A swap file keeps the OOM killer away from the test stacks. Idempotent.
set -euo pipefail
F=/swapfile-pglab
if ! swapon --show=NAME --noheadings | grep -qx "$F"; then
  [ -f "$F" ] || { sudo fallocate -l 4G "$F"; sudo chmod 600 "$F"; sudo mkswap -q "$F"; }
  sudo swapon "$F"
fi
grep -q "^$F " /etc/fstab || echo "$F none swap sw,nofail 0 0  # pglab" | sudo tee -a /etc/fstab >/dev/null
swapon --show
