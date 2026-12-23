#!/bin/bash
# rclone 4b: does the program that writes learn about a failed upload? The NAS refuses the write (directory
# not writable for the SFTP user) or is gone (SFTP connection stopped with SIGSTOP / server stopped).
#   sudo ./rclone_4b_writeback.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"
W0=$W; rm -rf "$W0"; mkdir -p "$W0"
rcs() { rclone rc --unix-socket "$S" "$@" 2>&1; }
queue() { rcs vfs/stats | python3 -c 'import json,sys; d=json.load(sys.stdin).get("diskCache") or {}; print("uploadsInProgress=%s uploadsQueued=%s erroredFiles=%s" % (d.get("uploadsInProgress"), d.get("uploadsQueued"), d.get("erroredFiles")))'; }
wr() { python3 - "$1" "$2" <<'PY'
import os, sys, time
t = time.time(); step = "open"
try:
    fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC); step = "write"; os.write(fd, os.urandom(int(sys.argv[2])))
    step = "fsync"; os.fsync(fd); step = "close"; os.close(fd); step = "rename"; os.rename(sys.argv[1], sys.argv[1] + ".done"); r = "open, write, fsync, close, rename: all reported success"
except OSError as e: r = "error reported at %s: %s" % (step, e.strerror)
print("  %s (%.1f s)" % (r, time.time() - t))
PY
}
onnas() { echo "$(stat -c '%n %s bytes' "$R"/d/* 2>/dev/null | sed "s#$R/d/##" | tr '\n' ' ' | grep . || echo nothing)"; }
one() { # NUMBER FAULT mode...
  local n=$1 fault=$2; shift 2; R=$TREE/wb$n; S=$PGLAB/scratch/rclone-wb$n.sock; W=$W0/$n; mkdir -p "$W" "$R/d"; chown -R $SMB_USER: "$R"; SFTPOPT=
  [ $fault = down ] && sftpd $((2100+n))
  mt() { rcmount t-wb$n --allow-other --cache-dir "$W/c" --rc --rc-no-auth --rc-addr "unix://$S" --contimeout 5s --timeout 10s --low-level-retries 2 $SFTPOPT "$@" >/dev/null; }
  mt --vfs-cache-mode "$@"; ls "$MNT/t-wb$n/wb$n/d"
  h "--vfs-cache-mode $*; $([ $fault = down ] && echo 'the SFTP server is stopped' || echo 'the NAS refuses the write (permission)')"
  [ $fault = refused ] && chown root: "$R/d" || sftpd_stop $((2100+n))
  timeout 45 bash -c "$(declare -f wr); wr '$MNT/t-wb$n/wb$n/d/f' 3000000" || echo "  still blocked after 45 s"
  sleep 3; echo "  on the NAS: $(onnas)"; [ "$1" = off ] || echo "  rc vfs/stats: $(queue)"
  [ $fault = refused ] && chown $SMB_USER: "$R/d" || sftpd_start $((2100+n))
  sleep 60; echo "  fault removed, 60 s later on the NAS: $(onnas)"
  if [ "$1" != off ]; then umount "$MNT/t-wb$n"; rm -f "$S"; mt --vfs-cache-mode "$@"; sleep 12; echo "  rclone unmounted and started again, 12 s later on the NAS: $(onnas)"; fi
  rcumount t-wb$n; [ $fault = down ] && sftpd_end $((2100+n)); rm -rf "$R" "$S"; }
wait60() { h "waiting for the upload: --vfs-cache-mode writes (5 s write-back), 60 MB file"; R=$TREE/wb9; S=$PGLAB/scratch/rclone-wb9.sock; mkdir -p "$R/d" "$W0/9"; chown -R $SMB_USER: "$R"
  rcmount t-wb9 --allow-other --cache-dir "$W0/9/c" --rc --rc-no-auth --rc-addr "unix://$S" --vfs-cache-mode writes >/dev/null
  wr "$MNT/t-wb9/wb9/d/big" 60000000; for i in 0 2 2 2 2 2; do sleep $i; echo "  $(queue) | NAS: $(onnas)"; done; rcumount t-wb9; rm -rf "$R" "$S"; }
i=0; for m in "off" "writes --vfs-write-back 0s" "writes"; do for f in refused down; do i=$((i+1)); (one $i $f $m) > "$W0/$i.out" 2>&1 & done; done
(wait60) > "$W0/7.out" 2>&1 & wait; cat "$W0"/[1-7].out; rm -rf "$W0"
