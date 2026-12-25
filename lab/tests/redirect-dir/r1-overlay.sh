#!/bin/bash
# Part 1: directory renames on a plain overlay, redirect_dir=on versus nofollow.
#   ./r1-overlay.sh > ../../results/2026-12-23-redirect-dir/r1-overlay.log 2>&1
. "$(dirname "$0")/common.sh"; T=$(mktemp -d)
h "kernel defaults of this VM"
xs "uname -r; cd /sys/module/overlay/parameters && for p in redirect_dir redirect_always_follow redirect_max; do echo \$p=\$(cat \$p); done"
h "1 actions, local ext4 lower"
sudo python3 rd.py cases "$LOW" "$UPR" | tee "$T/cases"
h "2 the master changes between two mounts of the same write layer (redirect_dir=on), local ext4 lower"
sudo python3 rd.py under "$LOW" "$UPR" | tee "$T/under"
h "3 the same on NFS v4.2 and SMB lowers (written and mounted through the same client mount): differences from the local run"
for l in nfs4-ext4 smb-ext4; do for k in cases under; do
  echo "\$ rd.py $k on $l | diff - <local run>"
  sudo python3 rd.py $k "$NAS/$l" "$UPR" | diff "$T/$k" - | sed 's/^/  /'; r=("${PIPESTATUS[@]}"); echo "  [rd.py rc=${r[0]}, diff rc=${r[1]}: 0 = identical]"
done; done
h "4 what the kernel logs when a write layer with redirects is mounted with nofollow"
xs "sudo dmesg --since '3 min ago' | grep -i overlayfs | grep -iE 'redirect|refus' | sed -E 's/^\[[^]]*\] //' | sort | uniq -c | sort -rn | head -5"
h "5 redirect_dir=on together with userxattr, on the host as root"
xs "sudo python3 rd.py cases $LOW $UPR --extra-opts userxattr --case rename"
xs "sudo dmesg --since '1 min ago' | grep -i 'overlayfs.*userxattr' | tail -2 | sed -E 's/^\[[^]]*\] //'"
rm -rf "$T"
