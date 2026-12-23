#!/bin/bash
# rclone 3a: does a MOUNTED overlay survive the expiry of rclone's directory cache? NOTHING is changed on
# the NAS in this test. The view is mounted, used, left alone for a while, and used again.
#   sudo ./rclone_3a_dircache.sh <older rclone binary> [case ...]
set -u; OLD=${1:?}; shift; ONLY=${*:-}; . "$(dirname "$0")/rclone_lib.sh"
D=$TREE/dircache; rm -rf "$D" "$W"; mkdir -p "$D/a/sub" "$W"; for i in 1 2 3; do echo $i > "$D/a/f$i"; echo $i > "$D/a/sub/g$i"; done; chown -R $SMB_USER: "$D"
one() { case $1 in $2) echo ok;; *[Ss]tale*) echo ESTALE;; *) echo "[$1]";; esac; }
probe() { echo "list=$(one "$(ls "$1/a" 2>&1 | tr '\n' ' ')" 'f1 f2 f3 *') read=$(one "$(cat "$1/a/f2" 2>&1)" 2) read-in-subdir=$(one "$(cat "$1/a/sub/g2" 2>&1)" 2)"; }
# try NAME WAIT HOW [rclone options]; HOW: mount | mount2 | old | bind | fuseovl | nfs
#   pin: like mount, but directories and a file of the view are held open, so that a drop_caches by somebody
#        else cannot evict (and thereby repair) them;  active: like mount, view used every 20 s
try() { local n=$1 wait=$2 how=$3 bin=rclone sub=mount lo d0; shift 3
  [ -n "$ONLY" ] && case " $ONLY " in *" $n "*) ;; *) return;; esac
  local m=$MNT/dc-$n v=$W/$n/m; mkdir -p "$m" "$v" "$W/$n/upper" "$W/$n/work"; lo=$m/dircache
  [ $how = old ] && bin=$OLD; [ $how = mount2 ] && sub=mount2
  if [ $how = nfs ]; then
    rclone serve nfs "pgnas:$TREE" --config "$CONF" --addr 127.0.0.1:12049 --read-only "$@" >"$W/$n/nfs.log" 2>&1 & local np=$!
    sleep 2; mount -t nfs -o ro,vers=3,nolock,tcp,port=12049,mountport=12049,soft 127.0.0.1:/ "$m" 2>&1
  else "$bin" $sub "pgnas:$TREE" "$m" --config "$CONF" --allow-other --read-only "$@" --daemon >/dev/null 2>&1 </dev/null; fi
  [ $how = bind ] && { mkdir -p "$W/$n/b"; mount --bind "$m" "$W/$n/b"; lo=$W/$n/b/dircache; }
  local ov="lowerdir=$lo,upperdir=$W/$n/upper,workdir=$W/$n/work"
  mnt() { if [ $how = fuseovl ]; then fuse-overlayfs -o "$ov" "$v"; else mount -t overlay overlay -o "$ov,$SAFE" "$v"; fi; }
  mnt; ls -R "$v" >/dev/null; d0=$(drops)
  { echo "== $n: $how ${*:-(defaults: --dir-cache-time 5m --attr-timeout 1s)}"
    echo "   at once       view: $(probe "$v")"
    [ $how = pin ] && { exec 5<"$v/a" 6<"$v/a/sub" 7<"$v/a/f2"; }
    if [ $how = active ]; then local t0=$SECONDS bad=; while [ $((SECONDS-t0)) -lt $wait ]; do sleep 20; [ -z "$bad" ] && ! ls -R "$v" >/dev/null 2>&1 && { bad=$((SECONDS-t0)); echo "   first error after $bad s of steady use"; }; done; [ -z "$bad" ] && echo "   no error during $wait s of steady use"
    else sleep "$wait"; fi
    echo "   after $wait s$( [ $wait -lt 100 ] && echo ' ' )  view: $(probe "$v")"; sleep 3
    echo "   +3 s          view: $(probe "$v")   (drop_caches by anybody meanwhile: $(($(drops)-d0)))"
    echo "         the lower mount itself: $(probe "$lo")"
    echo "         writing into the view: $(sh -c "echo x > '$v/a/new'" 2>&1 | sed 's/.*: //' | grep . || echo ok)"
    [ $how = pin ] && exec 5<&- 6<&- 7<&-
    umount "$v"; mnt; echo "         view mounted again: $(probe "$v")"
    umount "$v"; [ $how = bind ] && umount "$W/$n/b"; umount "$m"; rmdir "$m"; [ $how = nfs ] && kill $np; } > "$W/$n.out" 2>&1; }
echo "$(rclone version | head -1) and $("$OLD" version | head -1), kernel $(uname -r), $(fuse-overlayfs --version | head -1)"
L="--dir-cache-time 10s"
try default 660 mount &            try default-65s 65 mount &
try dc10s 25 mount $L &            try dc10s-full 25 mount $L --vfs-cache-mode full &
try dc10s-attr1h 25 mount $L --attr-timeout 1h &
try dc10s-usemod 25 mount $L --use-server-modtime &
try dc10s-old 25 old $L &          try dc10s-mount2 25 mount2 $L &
try dc10s-bind 25 bind $L &        try dc10s-fuse-overlayfs 25 fuseovl $L &
try dc10s-serve-nfs 25 nfs $L &    try dc-long 660 mount --dir-cache-time 87600h &
try dc-long-attr0 660 mount --dir-cache-time 87600h --attr-timeout 0s &
try default-pinned 660 pin &        try default-active 660 active &
wait
for n in default-65s default default-pinned default-active dc10s dc10s-full dc10s-attr1h dc10s-usemod dc10s-old dc10s-mount2 dc10s-bind dc10s-fuse-overlayfs dc10s-serve-nfs dc-long dc-long-attr0; do cat "$W/$n.out" 2>/dev/null; done
rm -rf "$D" "$W"
