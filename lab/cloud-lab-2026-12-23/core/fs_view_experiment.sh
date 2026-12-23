#!/bin/bash
# Which filesystem-independent "immutable view" really protects originals?
#   (a) hardlink tree   cp -al originals view
#   (b) read-only bind  mount --bind + mount -o remount,ro,bind
# Everything happens in ./_work/fsview ; mounts are removed at the end (and by the trap).
set -u
cd "$(dirname "$0")"
W="$PWD/_work/fsview"
cleanup() { mountpoint -q "$W/view_ro" 2>/dev/null && umount "$W/view_ro"; chattr -i "$W"/originals/2024/* 2>/dev/null; true; }
trap cleanup EXIT
cleanup; rm -rf "$W"; mkdir -p "$W/originals/2024"
O="$W/originals/2024"
mk() { for n in a b c d e f; do head -c 200000 /dev/urandom > "$O/$n.jpg"; done; (cd "$O" && sha256sum *.jpg > "$W/sums.txt"); }
check() { # prints for every original: unchanged / CHANGED / MISSING
  (cd "$O" && while read -r sum name; do
     if [ ! -e "$name" ]; then echo "    original $name: MISSING";
     elif [ "$(sha256sum < "$name" | cut -d' ' -f1)" = "$sum" ]; then echo "    original $name: unchanged";
     else echo "    original $name: CHANGED (size now $(stat -c %s "$name"))"; fi; done < "$W/sums.txt"); }
try() { echo "  \$ $*"; out=$(eval "$@" 2>&1); rc=$?; echo "    -> rc=$rc ${out:+| $out}"; }

echo "kernel $(uname -r), fs $(findmnt -no FSTYPE -T "$W"), uid $(id -u)"
echo
echo "=== (a) hardlink tree, files rw, process = root ==="
mk; cp -al "$W/originals" "$W/view_hl"; V="$W/view_hl/2024"
echo "  inode/links original a.jpg: $(stat -c '%i links=%h' "$O/a.jpg")   view a.jpg: $(stat -c '%i links=%h' "$V/a.jpg")"
try ": > '$V/a.jpg'"                                            # truncate through the view
try "printf XXXX | dd of='$V/b.jpg' bs=1 seek=1000 conv=notrunc status=none"   # in-place overwrite
try "cp '$V/c.jpg' '$V/c.tmp' && printf XXXX >> '$V/c.tmp' && mv '$V/c.tmp' '$V/c.jpg'"  # 'safe save': temp + rename
try "rm '$V/d.jpg'"                                             # delete in the view
try "chmod 600 '$V/e.jpg'"                                      # metadata is shared too
echo "  mode of original e.jpg now: $(stat -c %a "$O/e.jpg") ; links of original d.jpg now: $(stat -c %h "$O/d.jpg")"
check

echo
echo "=== (a2) hardlink tree, originals chmod 0444 root-owned, view dirs owned by app user (uid 65534) ==="
rm -rf "$W/view_hl" "$W/originals/2024"; mkdir -p "$O"; mk; chmod 444 "$O"/*.jpg
cp -al "$W/originals" "$W/view_hl"; chown -R 65534:65534 "$W/view_hl" 2>/dev/null
echo "  note: chown -R on the view also chowned the ORIGINAL inodes: owner of original a.jpg = $(stat -c %u "$O/a.jpg")"
chown 0:0 "$O"/*.jpg; chown 65534:65534 "$W/view_hl" "$W/view_hl/2024"; chmod 755 "$W" "$W/.." 2>/dev/null
AS="setpriv --reuid=65534 --regid=65534 --clear-groups"
try "$AS sh -c ': > \"$V/a.jpg\"'"
try "$AS sh -c 'printf XXXX | dd of=\"$V/b.jpg\" bs=1 seek=1000 conv=notrunc status=none'"
try "$AS sh -c 'rm -f \"$V/d.jpg\"'"
try "$AS sh -c 'chmod 666 \"$V/e.jpg\"'"
echo "  as root (e.g. app container running as root), same 0444 file:"
try ": > '$V/f.jpg'"
echo "  view listing after app actions: $(ls "$V" | tr '\n' ' ')"
check

echo
echo "=== (a3) chattr +i on originals (filesystem specific; shown for comparison) ==="
rm -rf "$W/view_hl" "$W/originals/2024"; mkdir -p "$O"; mk; cp -al "$W/originals" "$W/view_hl"
try "chattr +i '$O'/*.jpg"
try ": > '$V/a.jpg'"
try "rm '$V/d.jpg'"
try "ln '$O/a.jpg' '$W/newlink.jpg'"
chattr -i "$O"/*.jpg 2>/dev/null
check

echo
echo "=== (b) read-only bind mount, process = root ==="
rm -rf "$W/view_hl" "$W/originals/2024"; mkdir -p "$O" "$W/view_ro"; mk
try "mount --bind '$W/originals' '$W/view_ro'"
try "mount -o remount,ro,bind '$W/view_ro'"
echo "  $(findmnt -no TARGET,OPTIONS "$W/view_ro" 2>&1)"
V="$W/view_ro/2024"
try ": > '$V/a.jpg'"
try "printf XXXX | dd of='$V/b.jpg' bs=1 seek=1000 conv=notrunc status=none"
try "rm '$V/d.jpg'"
try "chmod 600 '$V/e.jpg'"
try "touch '$V/new.jpg'"
try "mv '$V/c.jpg' '$V/c2.jpg'"
check
echo "  service keeps writing through the real path; view is live:"
try "cp '$O/a.jpg' '$O/g.jpg' && ls '$V' | tr '\n' ' '"
try "umount '$W/view_ro'"
echo "  still mounted? $(mountpoint -q "$W/view_ro" && echo yes || echo no)"
