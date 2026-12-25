#!/bin/bash
# rclone 3a, the reason: FUSE requests between kernel and rclone around the expiry of the directory cache.
#   sudo ./rclone_3a_why.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"
D=$TREE/dbg; mkdir -p "$D/a"; echo 1 > "$D/a/f1"; chown -R $SMB_USER: "$D"; m=$MNT/t-dbg; mkdir -p "$m"; L=$PGLAB/scratch/rclone-dbg.log; rm -f "$L"
echo '$ rclone mount ... --read-only --dir-cache-time 5s --debug-fuse -vv; overlay on top; ls a; wait 12 s; ls a'
rclone mount "pgnas:$TREE" "$m" --config "$CONF" --allow-other --read-only --dir-cache-time 5s --debug-fuse -vv --log-file "$L" --daemon >/dev/null 2>&1 </dev/null
ovl "$m/dbg" "$W" "$W/m"; echo "1st: $(ls "$W/m/a" 2>&1)"; sleep 12; echo "=== second access ===" >> "$L"; echo "2nd: $(ls "$W/m/a" 2>&1 | grep -o 'Stale file handle\|f1')"
umount "$W/m"; umount "$m"; rmdir "$m"
echo "rclone log (kernel request 'Lookup a' in directory dbg, and rclone's answer with the node number):"
grep -E '=== |Lookup \[.*"a"|orgetting directory cache|-> \[ID=.*Lookup.*' "$L" | grep -E '===|"a"|dbg|Lookup' | sed -E 's/^[0-9/]+ ([0-9:]+) DEBUG : /\1 /' | cut -c1-200 | head -20
rm -rf "$W" "$D" "$L"
