#!/bin/bash
# run_tests.sh - reproduce the core overlayfs experiments T1-T12 of the photogrepo design.
#
# Needs: Linux with overlayfs, bash, python3 (stdlib), coreutils; run as root
#        (or inside `unshare -Urm` with OVL_OPTS=userxattr).
#
# Environment knobs:
#   BASE=/path          scratch dir (default: /var/tmp/photogrepo-ovl-test)
#   LOWER_PARENT=/path  where the synthetic "master repo" (lowerdir) is created.
#                       Point this at an NFS/SMB mount to test a network lower.
#   LOWER_VIEW_PARENT=/path  optional: a second path to the SAME directory as
#                       LOWER_PARENT, used as lowerdir of every mount (e.g. a read-only,
#                       root-squashed NFS mount of the export that LOWER_PARENT writes to).
#                       The script keeps writing the lower through LOWER_PARENT.
#   UPPER_PARENT=/path  where upperdir+workdir are created (must be a local fs:
#                       ext4/xfs/btrfs/tmpfs; NOT overlayfs, NOT NFS/SMB/FUSE).
#   OVL_OPTS=...        extra overlay mount options for every mount, e.g. userxattr
#   BIG_MB=50           size of the big file used for copy-up cost
#   KEEP=1              keep the scratch data after the run
#
# Output: one line per check:  PASS | FAIL | INFO  <test>  <text>
#   PASS = behaves like the design assumes / like the reference run (kernel 6.18)
#   FAIL = deviates -> read the line, the design has to be re-checked on this setup
#   INFO = measurement or setup-dependent observation
# Exit code 1 if any FAIL. The script only touches directories it creates itself.

set -u
BASE=${BASE:-/var/tmp/photogrepo-ovl-test}
RUN=pgo-test-$$
LOWER_PARENT=${LOWER_PARENT:-$BASE}
UPPER_PARENT=${UPPER_PARENT:-$BASE}
OVL_OPTS=${OVL_OPTS:-}
BIG_MB=${BIG_MB:-50}
LOWER_VIEW_PARENT=${LOWER_VIEW_PARENT:-$LOWER_PARENT}
LROOT=$LOWER_PARENT/$RUN.lower
LVROOT=$LOWER_VIEW_PARENT/$RUN.lower
UROOT=$UPPER_PARENT/$RUN.upper
MROOT=$BASE/$RUN.merged
NP=0; NF=0; NI=0; T=T0
pass() { echo "PASS  $T  $*"; NP=$((NP+1)); }
fail() { echo "FAIL  $T  $*"; NF=$((NF+1)); }
info() { echo "INFO  $T  $*"; NI=$((NI+1)); }
ok()   { local d=$1; shift; if "$@" >/dev/null 2>&1; then pass "$d"; else fail "$d"; fi; }   # ok "desc" cmd...
not()  { ! "$@"; }

cleanup() {
  cd /
  grep " $MROOT/" /proc/mounts 2>/dev/null | awk '{print $2}' | sort -r | while read -r m; do umount "$m" 2>/dev/null || umount -l "$m"; done
  if [ "${KEEP:-0}" != 1 ]; then
    [ -n "$RUN" ] && rm -rf "$LROOT" "$UROOT" "$MROOT"
  else echo "INFO  --  kept: $LROOT $UROOT $MROOT"; fi
}
trap cleanup EXIT

# ---------------------------------------------------------------- python helpers
py() { python3 - "$@"; }
is_whiteout() { py "$1" <<'EOF'
import os,stat,sys
try: st=os.lstat(sys.argv[1])
except OSError: sys.exit(1)
if stat.S_ISCHR(st.st_mode) and st.st_rdev==0: sys.exit(0)
if stat.S_ISREG(st.st_mode) and st.st_size==0:
    try: x=os.listxattr(sys.argv[1])
    except OSError: x=[]
    if any(n in x for n in ("trusted.overlay.whiteout","user.overlay.whiteout")): sys.exit(0)
sys.exit(1)
EOF
}
ovl_xattr() { # ovl_xattr <path> <name>  -> prints value (hex if binary), exit 1 if absent in both namespaces
py "$1" "$2" <<'EOF'
import os,sys
for ns in ("trusted.overlay.","user.overlay."):
    try: v=os.getxattr(sys.argv[1], ns+sys.argv[2], follow_symlinks=False)
    except OSError: continue
    try: print(ns+sys.argv[2]+"="+v.decode())
    except UnicodeDecodeError: print(ns+sys.argv[2]+"=0x"+v.hex())
    sys.exit(0)
sys.exit(1)
EOF
}
sys_rename() { python3 -c "import os,sys,errno
try: os.rename(sys.argv[1],sys.argv[2])
except OSError as e: print(errno.errorcode.get(e.errno,e.errno)); sys.exit(1)" "$1" "$2"; }
open_rdwr() { python3 -c "import sys; open(sys.argv[1],'r+b').close()" "$1"; }
open_rdonly() { python3 -c "import sys; open(sys.argv[1],'rb').read()" "$1"; }
setx() { python3 -c "import os,sys; os.setxattr(sys.argv[1],sys.argv[2],sys.argv[3].encode())" "$1" "$2" "$3"; }
ino() { stat -c '%D:%i' "$1"; }
now() { date +%s.%N; }
el() { python3 -c "import sys; print('%.3f s' % (float(sys.argv[2])-float(sys.argv[1])))" "$1" "$2"; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
upper_list() { ( cd "$U" && find . -mindepth 1 | sort | tr '\n' ' ' ); }

# ---------------------------------------------------------------- case setup
mk_lower() { local L=$1 f; mkdir -p "$L/2024/trip" "$L/2023"
  for f in 2024/IMG_1.jpg 2024/IMG_2.jpg 2024/IMG_3.jpg 2024/trip/a.jpg 2024/trip/b.jpg 2023/old.jpg; do head -c 4096 /dev/urandom > "$L/$f"; done
  echo sidecar > "$L/2024/IMG_2.jpg.xmp"; }
manifest() { ( cd "$1" && find . -type f -print0 | sort -z | xargs -0 sha256sum; find . -printf '%p %m %s %T@\n' | sort ); }
new_case() { # sets L LV U W M
  T=$1; L=$LROOT/$1; LV=$LVROOT/$1; U=$UROOT/$1/upper; W=$UROOT/$1/work; M=$MROOT/$1
  mkdir -p "$L" "$U" "$W" "$M"; mk_lower "$L"; [ "${2:-}" = big ] && head -c $((BIG_MB*1048576)) /dev/urandom > "$L/big.bin"
  manifest "$L" > "$UROOT/$1/lower.before"; }
ovm() { mount -t overlay overlay -o "lowerdir=$LV,upperdir=$U,workdir=$W${OVL_OPTS:+,$OVL_OPTS}${1:+,$1}" "$M"; }
ovu() { cd /; umount "$M"; }
lower_same() { manifest "$L" > "$UROOT/$T/lower.after"; if cmp -s "$UROOT/$T/lower.before" "$UROOT/$T/lower.after"; then pass "lower layer byte-identical (content, mode, size, mtime)"; else fail "lower layer CHANGED: $(diff "$UROOT/$T/lower.before" "$UROOT/$T/lower.after" | head -3 | tr '\n' ' ')"; fi; }
DMESG_OK=1; dmesg >/dev/null 2>&1 || DMESG_OK=0
dmesg_mark() { [ $DMESG_OK = 1 ] && DM0=$(dmesg | wc -l); }
dmesg_new() { [ $DMESG_OK = 1 ] && dmesg | tail -n +$((DM0+1)) | grep -i 'overlay' | sed 's/^\[[^]]*\] //'; }

# ---------------------------------------------------------------- preflight
T=PRE
mkdir -p "$BASE" "$LROOT" "$UROOT" "$MROOT" || { echo "FAIL  PRE  cannot create scratch dirs"; exit 2; }
info "kernel $(uname -r), uid=$(id -u), OVL_OPTS='${OVL_OPTS}'"
[ "$LVROOT" != "$LROOT" ] && info "lower is written via $LROOT ($(stat -f -c %T "$LROOT")) and mounted via $LVROOT: $(findmnt -no FSTYPE,OPTIONS -T "$LVROOT" | cut -c1-60)"
info "lower parent fs: $(stat -f -c %T "$LVROOT") ($LVROOT)   upper parent fs: $(stat -f -c %T "$UROOT") ($UROOT)"
if [ -d /sys/module/overlay/parameters ]; then
  info "overlay module defaults: $(cd /sys/module/overlay/parameters && for f in *; do printf '%s=%s ' "$f" "$(cat "$f")"; done)"
else info "/sys/module/overlay/parameters not visible (module not loaded yet or sysfs restricted)"; fi
new_case PRE
if ovm 2>"$UROOT/PRE/err"; then
  pass "overlay mount works with this lower/upper combination"
  info "effective mount options: $(grep " $M " /proc/mounts | awk '{print $4}' | sed "s#$LVROOT#<L>#g; s#$LROOT#<L>#g; s#$UROOT#<U>#g")"
  ovu
else
  fail "overlay mount failed: $(tr '\n' ' ' < "$UROOT/PRE/err")"; exit 1
fi

# ---------------------------------------------------------------- T1 delete
new_case T1; ovm; rm "$M/2024/IMG_1.jpg"
ok "deleted file is gone from merged view" not test -e "$M/2024/IMG_1.jpg"
ok "upper holds only a whiteout marker for it" is_whiteout "$U/2024/IMG_1.jpg"
info "whiteout looks like: $(stat -c '%F rdev=%t:%T size=%s' "$U/2024/IMG_1.jpg")"
ok "lower file still present" test -f "$L/2024/IMG_1.jpg"
ovu; lower_same

# ---------------------------------------------------------------- T2 overwrite / append
new_case T2; ovm
echo NEWCONTENT > "$M/2024/IMG_1.jpg"; echo APPEND >> "$M/2024/IMG_2.jpg"
ok "overwrite: new content lives in upper" test "$(cat "$U/2024/IMG_1.jpg")" = NEWCONTENT
ok "append: upper copy = lower bytes + appended tail" test "$(head -c 4096 "$U/2024/IMG_2.jpg" | sha256sum)" = "$(sha256sum < "$L/2024/IMG_2.jpg")" -a "$(stat -c %s "$U/2024/IMG_2.jpg")" = 4103
ovu; lower_same

# ---------------------------------------------------------------- T3 metadata-only changes
for op in chmod utimes setxattr; do
  new_case T3 big; ovm; sync; t0=$(now)
  case $op in chmod) chmod 600 "$M/big.bin";; utimes) touch -d 2020-01-01 "$M/big.bin";; setxattr) setx "$M/big.bin" user.rating 5;; esac
  rc=$?; t1=$(now)
  if [ $rc != 0 ]; then fail "$op on lower file failed (rc=$rc)"
  elif ovl_xattr "$U/big.bin" metacopy >/dev/null; then info "$op: metacopy active - only metadata copied up ($(du -k "$U/big.bin" | cut -f1) KiB allocated) in $(el $t0 $t1)"
  elif [ "$(stat -c %s "$U/big.bin" 2>/dev/null)" = $((BIG_MB*1048576)) ] && cmp -s "$U/big.bin" "$L/big.bin"; then
    pass "$op: metadata-only change copies the WHOLE file up (${BIG_MB} MiB, identical content) in $(el $t0 $t1)"
  else fail "$op: unexpected upper state: $(ls -la "$U" | tr '\n' ' ')"; fi
  ovu; lower_same; rm -rf "$LROOT/T3" "$UROOT/T3"
done

# ---------------------------------------------------------------- T4 rename file
new_case T4 big; ovm
ok "rename(2) of a lower file within a directory succeeds" sys_rename "$M/2024/IMG_1.jpg" "$M/2024/IMG_1_renamed.jpg"
ok "rename(2) of a lower file across directories succeeds" sys_rename "$M/2024/IMG_2.jpg" "$M/2023/IMG_2.jpg"
t0=$(now); sys_rename "$M/big.bin" "$M/2023/big.bin"; t1=$(now)
ok "old names are whiteouts in upper" eval 'is_whiteout "$U/2024/IMG_1.jpg" && is_whiteout "$U/2024/IMG_2.jpg" && is_whiteout "$U/big.bin"'
ok "new names are full copies in upper (rename = copy-up + whiteout)" eval 'cmp -s "$U/2024/IMG_1_renamed.jpg" "$L/2024/IMG_1.jpg" && cmp -s "$U/2023/IMG_2.jpg" "$L/2024/IMG_2.jpg" && cmp -s "$U/2023/big.bin" "$L/big.bin"'
info "rename of the ${BIG_MB} MiB lower file took $(el $t0 $t1) (cost = full copy from lower)"
info "origin xattr on renamed file: $(ovl_xattr "$U/2024/IMG_1_renamed.jpg" origin | cut -c1-60 || echo none)"
ovu; lower_same

# ---------------------------------------------------------------- T5 rename directory
new_case T5; ovm
e=$(sys_rename "$M/2024/trip" "$M/2024/trip_renamed"); rc=$?
if [ $rc != 0 ] && [ "$e" = EXDEV ]; then pass "rename(2) of a lower directory returns EXDEV (redirect_dir off)"
  ok "mv falls back to copy+delete and succeeds" mv "$M/2024/trip" "$M/2024/trip_renamed"
  ok "upper: whiteout at old dir name" is_whiteout "$U/2024/trip"
  ok "upper: new dir holds full copies of the files" eval 'cmp -s "$U/2024/trip_renamed/a.jpg" "$L/2024/trip/a.jpg" && cmp -s "$U/2024/trip_renamed/b.jpg" "$L/2024/trip/b.jpg"'
  info "copied files carry origin xattr: $(ovl_xattr "$U/2024/trip_renamed/a.jpg" origin >/dev/null && echo yes || echo 'no (plain new files -> rename only detectable by content hash)')"
elif [ $rc = 0 ]; then info "rename(2) of a lower directory succeeded -> redirect_dir is on by default here: $(ovl_xattr "$U/2024/trip_renamed" redirect)"
else fail "rename(2) of a lower directory failed with $e"; fi
ovu; lower_same
new_case T5r
if ovm redirect_dir=on 2>/dev/null; then
  if sys_rename "$M/2024/trip" "$M/2024/trip_renamed" >/dev/null; then
    pass "with redirect_dir=on rename(2) of a lower directory succeeds"
    ok "upper dir carries a redirect xattr and no file copies" eval 'ovl_xattr "$U/2024/trip_renamed" redirect && [ -z "$(ls -A "$U/2024/trip_renamed")" ]'
    info "$(ovl_xattr "$U/2024/trip_renamed" redirect)  (NOTE: redirect_dir makes offline lower changes unsupported)"
  else fail "rename(2) of directory failed even with redirect_dir=on"; fi
  ovu; lower_same
else info "mount with redirect_dir=on not possible here (conflicts with OVL_OPTS='$OVL_OPTS'?) - skipped"; fi

# ---------------------------------------------------------------- T6 new file / sidecar / dir
new_case T6; ovm
head -c 3000 /dev/urandom > "$M/2024/NEW_1.jpg"; echo '<xmp/>' > "$M/2024/IMG_1.jpg.xmp"; mkdir "$M/2025"; echo x > "$M/2025/first.jpg"
ok "new file, new sidecar and new directory exist only in upper" eval 'test -f "$U/2024/NEW_1.jpg" -a -f "$U/2024/IMG_1.jpg.xmp" -a -f "$U/2025/first.jpg" && ! test -e "$L/2024/NEW_1.jpg" -o -e "$L/2024/IMG_1.jpg.xmp" -o -e "$L/2025"'
ok "new files carry no origin xattr (distinguishable from copy-ups)" not ovl_xattr "$U/2024/NEW_1.jpg" origin
ok "sidecar creation did not copy up the photo next to it" not test -e "$U/2024/IMG_1.jpg"
ovu; lower_same

# ---------------------------------------------------------------- T7 delete directory
new_case T7; ovm; rm -r "$M/2024/trip"; rc=$?
ok "rm -r of a directory with lower files succeeds" test $rc = 0 -a ! -e "$M/2024/trip"
ok "upper holds ONE whiteout for the whole directory (no per-file markers)" is_whiteout "$U/2024/trip"
ovu; lower_same

# ---------------------------------------------------------------- T8 delete then recreate
new_case T8; ovm
rm "$M/2024/IMG_1.jpg"; echo RECREATED > "$M/2024/IMG_1.jpg"
rm -r "$M/2024/trip"; mkdir "$M/2024/trip"; echo n > "$M/2024/trip/new.jpg"
ok "recreated file: plain regular file in upper, whiteout replaced" eval 'test -f "$U/2024/IMG_1.jpg" && ! is_whiteout "$U/2024/IMG_1.jpg" && [ "$(cat "$M/2024/IMG_1.jpg")" = RECREATED ]'
ok "recreated file has no origin xattr (looks like 'modified', not like a copy-up)" not ovl_xattr "$U/2024/IMG_1.jpg" origin
ok "recreated directory is marked opaque and hides the lower files" eval 'ovl_xattr "$U/2024/trip" opaque && [ "$(ls "$M/2024/trip")" = new.jpg ]'
ovu; lower_same

# ---------------------------------------------------------------- T9 open r+ without writing
new_case T9; ovm
open_rdonly "$M/2024/IMG_1.jpg"
ok "read-only open does not copy up" not test -e "$U/2024/IMG_1.jpg"
open_rdwr "$M/2024/IMG_1.jpg"
if [ -f "$U/2024/IMG_1.jpg" ] && cmp -s "$U/2024/IMG_1.jpg" "$L/2024/IMG_1.jpg"; then pass "O_RDWR open WITHOUT a write already copies the file up (identical content -> classifier must hash)"
else info "O_RDWR open without write did not copy up on this kernel"; fi
ovu; lower_same

# ---------------------------------------------------------------- T10 inode stability
new_case T10; ovm
i_low=$(ino "$L/2024/IMG_1.jpg"); i0=$(ino "$M/2024/IMG_1.jpg"); d0=$(ino "$M/2024"); o0=$(ino "$M/2023/old.jpg")
chmod 600 "$M/2024/IMG_1.jpg"; i1=$(ino "$M/2024/IMG_1.jpg"); ovu; ovm; i2=$(ino "$M/2024/IMG_1.jpg"); d2=$(ino "$M/2024"); o2=$(ino "$M/2023/old.jpg"); ovu
info "st_dev:st_ino lower=$i_low merged-before=$i0 after-copy-up=$i1 after-remount=$i2"
[ "$i0" = "$i1" ] && pass "file st_ino/st_dev unchanged by copy-up (same mount)" || fail "file st_ino/st_dev CHANGED by copy-up: $i0 -> $i1"
[ "$i1" = "$i2" ] && pass "copied-up file keeps st_ino/st_dev across umount+remount" || fail "copied-up file st_ino/st_dev NOT stable across remount: $i1 -> $i2 (origin file handle not usable: userxattr-in-userns or lower fs without file handles)"
[ "$o0" = "$o2" ] && pass "untouched lower file keeps st_ino/st_dev across remount" || info "untouched lower file st_ino/st_dev differs after remount: $o0 -> $o2"
[ "$d0" = "$d2" ] && info "directory st_ino same after remount ($d0) - not guaranteed when layers are on different filesystems and xino is off" || info "directory st_ino differs after remount: $d0 -> $d2 (expected when layers are on different fs and xino=off)"

# ---------------------------------------------------------------- T11 refresh cycle
new_case T11; dmesg_mark; ovm
rm "$M/2024/IMG_1.jpg"; head -c 3000 /dev/urandom > "$M/2024/NEW_1.jpg"; echo EDIT >> "$M/2024/IMG_3.jpg"; h_new=$(sha "$M/2024/NEW_1.jpg")
ovu
head -c 2000 /dev/urandom > "$L/2024/ADDED_OFFLINE.jpg"; mkdir "$L/2026"; echo y > "$L/2026/x.jpg"; h_add=$(sha "$L/2024/ADDED_OFFLINE.jpg")   # new files in lower
rm "$L/2024/IMG_1.jpg" "$U/2024/IMG_1.jpg"                                   # apply delete: lower file + whiteout
cp -p "$U/2024/NEW_1.jpg" "$L/2024/NEW_1.jpg" && rm "$U/2024/NEW_1.jpg"        # ingest new file, drop from upper
if ovm 2>/dev/null; then pass "remount after offline lower change + upper cleanup succeeds"
  want="ADDED_OFFLINE.jpg IMG_2.jpg IMG_2.jpg.xmp IMG_3.jpg NEW_1.jpg trip "
  got=$(ls "$M/2024" | tr '\n' ' ')
  [ "$got" = "$want" ] && pass "merged listing is exactly the expected set" || fail "merged listing differs: got '$got' want '$want'"
  ok "offline-added files readable with correct content" test "$(sha "$M/2024/ADDED_OFFLINE.jpg")" = "$h_add" -a "$(cat "$M/2026/x.jpg")" = y
  ok "ingested file now served from lower with identical content" test "$(sha "$M/2024/NEW_1.jpg")" = "$h_new" -a ! -e "$U/2024/NEW_1.jpg"
  ok "pending modification (still in upper) is still served" test "$(tail -c 5 "$M/2024/IMG_3.jpg")" = EDIT
  ok "applied delete stays deleted" not test -e "$M/2024/IMG_1.jpg"
  ok "view is still fully writable (append to offline-added file, delete another)" eval 'echo more >> "$M/2024/ADDED_OFFLINE.jpg" && rm "$M/2026/x.jpg" && [ -z "$(ls "$M/2026")" ]'
  ok "every file in merged is readable" eval 'find "$M" -type f -print0 | xargs -0 cat > /dev/null'
  ovu
else fail "remount after refresh failed"; fi
if [ $DMESG_OK = 1 ]; then d=$(dmesg_new); [ -z "$d" ] && pass "no overlayfs messages in dmesg during the refresh cycle" || info "dmesg: $(echo "$d" | tr '\n' ';')"
else info "dmesg not readable - kernel messages not checked"; fi

# ---------------------------------------------------------------- T12 refresh edge cases
new_case T12a; ovm; echo EDIT >> "$M/2024/IMG_1.jpg"; ovu; rm "$L/2024/IMG_1.jpg"; ovm
if [ -f "$M/2024/IMG_1.jpg" ] && [ "$(tail -c 5 "$M/2024/IMG_1.jpg")" = EDIT ]; then pass "(a) lower file deleted offline, upper copy-up left behind: file STAYS VISIBLE (served from upper) -> service must purge upper entries when it deletes in lower"
else fail "(a) unexpected: $(ls -la "$M/2024/IMG_1.jpg" 2>&1)"; fi; ovu

new_case T12b; ovm; rm "$M/2024/IMG_1.jpg"; ovu; rm "$L/2024/IMG_1.jpg"; ovm
ok "(b) stale whiteout (name gone from lower) is invisible and harmless by itself" not test -e "$M/2024/IMG_1.jpg"
ovu; echo BRAND_NEW > "$L/2024/IMG_1.jpg"; ovm
if [ ! -e "$M/2024/IMG_1.jpg" ]; then pass "(b) ...but it HIDES a new lower file that later re-uses the name -> stale whiteouts must be removed"
else info "(b) new lower file re-using a whited-out name is visible on this kernel"; fi; ovu

new_case T12c; ovm; h_old=$(sha "$M/2024/IMG_2.jpg"); touch "$M/2024/OTHER.jpg"; ovu
head -c 5000 /dev/urandom > "$L/2024/IMG_2.tmp"; mv "$L/2024/IMG_2.tmp" "$L/2024/IMG_2.jpg"; h_newl=$(sha "$L/2024/IMG_2.jpg"); ovm
ok "(c) lower file replaced offline, nothing in upper: merged shows the NEW lower content" test "$(sha "$M/2024/IMG_2.jpg")" = "$h_newl" -a "$h_old" != "$h_newl"
ovu

new_case T12c2; ovm; chmod 600 "$M/2024/IMG_2.jpg"; ovu; echo NEW_MASTER_VERSION > "$L/2024/IMG_2.jpg"; ovm
if cmp -s "$M/2024/IMG_2.jpg" "$U/2024/IMG_2.jpg" && [ "$(cat "$M/2024/IMG_2.jpg" | wc -c)" = 4096 ]; then pass "(c2) lower file replaced offline while upper holds a (metadata-only) copy-up: merged serves the STALE upper copy, new master version is hidden"
else info "(c2) merged shows: $(head -c 20 "$M/2024/IMG_2.jpg" | tr -c '[:print:]' '?')"; fi; ovu

new_case T12d; ovm; rm -r "$M/2024/trip"; mkdir "$M/2024/trip"; ovu; echo z > "$L/2024/trip/c_added_offline.jpg"; ovm
if [ -z "$(ls "$M/2024/trip")" ]; then pass "(d) opaque upper dir hides files added offline to the same lower dir"
else info "(d) offline-added file visible through opaque dir: $(ls "$M/2024/trip" | tr '\n' ' ')"; fi; ovu

# ---------------------------------------------------------------- summary
T=SUM
echo "----"
echo "SUMMARY  pass=$NP fail=$NF info=$NI   (kernel $(uname -r), lower fs $(stat -f -c %T "$LVROOT"), upper fs $(stat -f -c %T "$UROOT"), opts '${OVL_OPTS}')"
[ $NF = 0 ]
