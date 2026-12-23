#!/bin/bash
# rclone 4: the reconciler writes the master through an rclone rw mount. Is a file on the NAS when
# reconcile.py removes it from the write layer? Throwaway repo and write layers.
#   sudo ./rclone_4_reconcile.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"
PART=${1:-}
if [ -z "$PART" ]; then                       # run all parts at the same time, print them in order
  echo "reconcile.py of commit $(git -c safe.directory='*' log -1 --format=%h -- ../../reconciler/reconcile.py), $(rclone version | head -1)"
  for i in 1 2 3 4 5 6 7 8; do "./$(basename "$0")" $i > "$PGLAB/scratch/rclone4-$i.out" 2>&1 & done; wait
  cat "$PGLAB"/scratch/rclone4-[1-8].out; rm -f "$PGLAB"/scratch/rclone4-[1-8].out; exit
fi
W=$W-$PART; M=rec-rw$PART; rm -rf "$W"; mkdir -p "$W/rec"; cp ../../reconciler/{reconcile,classify_upper}.py "$W/rec/"
R=$TREE/rec$PART; C=$W/cache
seed() { rm -rf "$R" "$W/v" "$C"; mkdir -p "$R"/originals/2024 "$R"/{trash,derived,meta,state} "$W/v"; for i in 1 2 3 4 5; do head -c 20000 /dev/urandom > "$R/originals/2024/P$i.jpg"; done; touch -d '2024-05-01 10:00:00.123456789' "$R"/originals/2024/*; chown -R $SMB_USER: "$R"; }
actions() { # what an app does in its view; $1 = suffix for the new files
  kill -HUP "$PIDM"; sleep 1; ovl "$MNT/$M/rec$PART/originals" "$W/v" "$W/v/m"
  ( cd "$W/v/m/2024" && rm P$1.jpg && mv P$(($1+2)).jpg renamed$1.jpg && { [ "$1" = 2 ] || echo edit >> P5.jpg; } && echo '<x/>' > P5.jpg.xmp && head -c 30000 /dev/urandom > new-small$1.jpg && head -c 60M /dev/urandom > new-big$1.jpg && touch -d '2025-01-02 03:04:05.678901234' new-*$1.jpg )
  (cd "$W/v/upper/2024" && sha256sum new-* > "$W/sums$1"); umount "$W/v/m"; }
apply() { python3 "$W/rec/reconcile.py" apply --repo "$MNT/$M/rec$PART" --upper "app=$W/v/upper" > "$W/out" 2>&1; echo "  reconcile.py apply: rc=$? $(python3 -c "import json;r=json.load(open('$W/out'))['result'];print('applied=%d skipped=%s'%(r['applied'],r['skipped']))" 2>/dev/null || tail -1 "$W/out")"; }
where() { # $1 = suffix: for each new file: still in the write layer? complete on the NAS disk?
  while read -r s f; do n=$R/originals/2024/$f; if [ ! -e "$n" ]; then a=MISSING; elif [ "$(sha256sum < "$n" | cut -d' ' -f1)" = "$s" ]; then a="complete, mtime $(stat -c %y "$n" | cut -c1-23)"; else a="PARTIAL ($(stat -c %s "$n") bytes)"; fi
    echo "    $f: write layer: $([ -e "$W/v/upper/2024/$f" ] && echo yes || echo no); NAS: $a"; done < "$W/sums$1"
  echo "    journal on the NAS: $(cat "$R/state/journal.jsonl" 2>/dev/null | wc -l) lines, 'ingest' $(grep -c '"ingest"' "$R/state/journal.jsonl" 2>/dev/null); trash: $(find "$R/trash" -type f | wc -l) files; temp files: $(find "$R/originals" -name '*.pg-tmp' | wc -l)"; }
mnt() { rcmount $M --allow-other --cache-dir "$C" "$@"; PIDM=$(pgrep -f "rclone mount pgnas:$TREE $MNT/$M " | head -1); }

MODES=([1]="off" [2]="writes" [3]="writes --vfs-write-back 0s" [4]="off" [5]="writes" [6]="writes --vfs-write-back 0s" [7]=off [8]=writes)
mode=${MODES[$PART]}
if [ $PART -le 3 ]; then
  h "--vfs-cache-mode $mode"
  seed; mnt --vfs-cache-mode $mode; actions 1; apply
  echo "  state the moment apply returned:"; where 1
  sleep 12; echo "  12 s later:"; where 1
  echo "  second cycle (journal exists already):"; actions 2; apply; sleep 12; where 2
  rcumount $M
elif [ $PART -le 6 ]; then
  h "--vfs-cache-mode $mode: rclone killed (SIGKILL) right after apply returned"
  seed; mnt --vfs-cache-mode $mode; actions 1; apply; kill -9 "$PIDM"; sleep 1; echo "  after the kill:"; where 1
  umount -l "$MNT/$M"; mnt --vfs-cache-mode $mode; ls "$MNT/$M/rec$PART/originals/2024" >/dev/null; sleep 15; echo "  rclone started again with the same cache directory, 15 s later:"; where 1; rcumount $M
  if [ "${mode%% *}" != off ]; then
  seed; mnt --vfs-cache-mode $mode; actions 1; apply >/dev/null; kill -9 "$PIDM"; sleep 1; umount -l "$MNT/$M"; rm -rf "$C"; mnt --vfs-cache-mode $mode; ls "$MNT/$M/rec$PART/originals/2024" >/dev/null; sleep 10; echo "  same again, but the cache directory is gone (host lost):"; where 1; rcumount $M; fi
else
h "single file operations on the rw mount, --vfs-cache-mode $mode"
seed; mnt --vfs-cache-mode $mode
python3 - "$MNT/$M/rec$PART" "$R" <<'PY'
import os, sys
b, nas = sys.argv[1:]
def t(name, f):
    try: r = f(); print("    %-46s ok%s" % (name, "" if r is None else " -> %s" % r))
    except OSError as e: print("    %-46s %s" % (name, e))
def app(p, s):
    with open(p, "a") as f: f.write(s); f.flush(); os.fsync(f.fileno())
def upd(p):
    with open(p, "r+b") as f: f.seek(10); f.write(b"XX")
def fsync_then_nas(p):
    f = open(p, "w"); f.write("data"); f.flush(); os.fsync(f.fileno()); n = p.replace(b, nas); r = "on the NAS after fsync, before close: %s" % (os.path.getsize(n) if os.path.exists(n) else "nothing"); f.close(); return r + ", after close: %s" % (os.path.getsize(n) if os.path.exists(n) else "nothing")
j = b + "/state/j"
t("append to a new file", lambda: app(j, "one\n")); t("append to an existing file", lambda: app(j, "two\n")); t("content afterwards", lambda: repr(open(j).read()))
t("change bytes in the middle (r+b)", lambda: upd(b + "/originals/2024/P5.jpg")); t("fsync", lambda: fsync_then_nas(b + "/state/f"))
open(b + "/state/x", "w").write("new"); t("os.replace over an existing file", lambda: os.replace(b + "/state/x", b + "/state/f"))
t("rename of a directory with files", lambda: os.rename(b + "/originals/2024", b + "/originals/2024b"))
def ut():
    p = b + "/originals/2024b/P4.jpg"; os.utime(p, ns=(10**9 * 1700000000 + 123456789,) * 2); return "mount %d, NAS %d" % (os.stat(p).st_mtime_ns, os.stat(p.replace(b, nas)).st_mtime_ns)
t("utime with nanoseconds", ut); t("chmod 600", lambda: (os.chmod(b + "/originals/2024b/P4.jpg", 0o600), "NAS mode %o" % (os.stat(nas + "/originals/2024b/P4.jpg").st_mode & 0o777))[1])
t("set a user xattr", lambda: os.setxattr(b + "/originals/2024b/P4.jpg", "user.x", b"1")); t("hard link", lambda: os.link(b + "/originals/2024b/P4.jpg", b + "/originals/2024b/P4l.jpg"))
PY
rcumount $M
fi
rm -rf "$R" "$W"
