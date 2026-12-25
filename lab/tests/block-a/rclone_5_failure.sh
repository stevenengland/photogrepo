#!/bin/bash
# rclone 5: rclone or the NAS dies under a running app; container start without the mount; automount.
#   sudo ./rclone_5_failure.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"
PART=${1:-}
if [ -z "$PART" ]; then for i in A B1 B2 C D; do "./$(basename "$0")" $i > "$PGLAB/scratch/rclone5-$i.out" 2>&1 & done; wait; cat "$PGLAB"/scratch/rclone5-*.out; rm -f "$PGLAB"/scratch/rclone5-*.out; exit; fi
W=$W-$PART; FL=fl$PART; rm -rf "$W"; mkdir -p "$W"; F=$TREE/fail$PART; rm -rf "$F"; mkdir -p "$F/a"; for i in 1 2 3 4 5 6 7 8 9; do head -c 200000 /dev/urandom > "$F/a/f$i"; done; chown -R $SMB_USER: "$F"
vol() { mkdir -p "$W/$1/u" "$W/$1/k"; docker volume rm "pgf-$1" >/dev/null 2>&1; docker volume create -d local -o type=overlay -o device=overlay -o "o=lowerdir=$2,upperdir=$W/$1/u,workdir=$W/$1/k,$SAFE" "pgf-$1" >/dev/null; }
start() { docker run -d --name "pgf-$1" -v "pgf-$1:/v" alpine:3 sleep 3600 >/dev/null 2>"$W/err"; local rc=$?; echo "  container start: $([ $rc = 0 ] && echo ok || echo "FAILED: $(grep -o 'error.*' "$W/err" | cut -c1-230)")"; [ $rc = 0 ]; }
look() { echo "  $1"; timeout 60 docker exec -e N="$3" "pgf-$2" sh -c 't=$(date +%s); r() { x=$("$@" 2>&1 >/dev/null) && echo ok || echo "$x" | sed "s/.*: //" | head -1; }; echo "    ls: $(r ls /v/a) | read a file not read before: $(r cat /v/a/f$N) | read one read before: $(r cat /v/a/f1) | the app'"'"'s own file: $(r cat /v/a/own) | write: $(r sh -c "echo x > /v/a/w$N") | $(($(date +%s)-t)) s"' 2>&1 || echo "    (docker exec: no answer within 60 s)"; }
gone() { docker rm -f "pgf-$1" >/dev/null 2>&1; docker volume rm "pgf-$1" >/dev/null 2>&1; }
prep() { vol "$1" "$2"; start "$1" && docker exec "pgf-$1" sh -c 'echo own > /v/a/own; cat /v/a/f1 >/dev/null; ls /v/a >/dev/null'; }

if [ $PART = A ]; then
h "A rclone is killed under a running container"
rcmount $FL --allow-other --read-only --dir-cache-time 87600h; prep a $MNT/$FL/fail$PART; look "before:" a 2
kill -9 "$(pgrep -f "rclone mount pgnas:$TREE $MNT/$FL ")"; sleep 1; look "rclone killed:" a 3
umount -l $MNT/$FL; rcmount $FL --allow-other --read-only --dir-cache-time 87600h >/dev/null; echo "  rclone started again at the same path: $(ls $MNT/$FL/fail$PART/a | wc -l) files there"; look "the running container:" a 4
docker restart -t 0 pgf-a >/dev/null 2>"$W/err" && echo "  docker restart: ok" || echo "  docker restart: $(cut -c1-200 "$W/err")"; look "after docker restart:" a 5; gone a; rcumount $FL
fi

case $PART in B1) P=2121; o=;; B2) P=2122; o="--contimeout 5s --timeout 10s --low-level-retries 2";; *) P=;; esac
if [ -n "$P" ]; then
  h "B the SFTP server is away, rclone keeps running; ${o:-default timeouts}"
  sftpd $P; rcmount $FL --allow-other --read-only --dir-cache-time 87600h $SFTPOPT $o >/dev/null; prep "$PART" $MNT/$FL/fail$PART
  sftpd_stop $P; look "server stopped:" "$PART" 6; sftpd_start $P; sleep 5; look "server back for 5 s:" "$PART" 7; gone "$PART"; rcumount $FL; sftpd_end $P
fi

if [ $PART = C ]; then
h "C container start while the rclone mount is missing"
mkdir -p $MNT/$FL
echo "- lowerdir is a subdirectory of the mount point"; vol c $MNT/$FL/fail$PART; start c; gone c
echo "- lowerdir is the mount point itself (an empty directory now)"; vol c2 $MNT/$FL; start c2 && echo "  files in the view: $(docker exec pgf-c2 find /v -type f | wc -l)  <- the app would see an empty library"; gone c2; rmdir $MNT/$FL
fi

if [ $PART = D ]; then
h "D systemd automount from fstab with an idle timeout"
cp /etc/fstab "$W/fstab.before"
for n in auto1:$F auto2:$F; do mkdir -p $MNT/${n%%:*}; echo "pgnas:${n#*:} $MNT/${n%%:*} rclone config=$CONF,allow_other,ro,read_only,noauto,_netdev,x-systemd.automount,x-systemd.idle-timeout=20 0 0  # pglab-test" >> /etc/fstab; done
systemctl daemon-reload; systemctl start mnt-pglab-auto1.automount mnt-pglab-auto2.automount
st() { echo "  $1: mount unit $(systemctl is-active mnt-pglab-$2.mount), rclone processes: $(pgrep -f "rclone mount pgnas:$F $MNT/$2 " | wc -l)"; }
st "before the container starts" auto1; echo "- lowerdir = the automount point itself"; vol d1 $MNT/auto1; start d1; st "after" auto1; dmesg --since "10 sec ago" | grep -i overlayfs | grep auto1 | tail -1 | sed -E 's/^\[[^]]*\] /  kernel: /'; docker exec pgf-d1 find /v -type f 2>/dev/null | wc -l | sed 's/^/  files in the view: /'; gone d1
ls $MNT/auto1 >/dev/null; st "after an ls of the path by hand" auto1; vol d1b $MNT/auto1; start d1b && docker exec pgf-d1b find /v -type f | wc -l | sed 's/^/  files in the view: /'; gone d1b
echo "- lowerdir = a subdirectory below the automount point"; vol d2 $MNT/auto2/a; st "before" auto2; start d2 && docker exec pgf-d2 find /v -type f | wc -l | sed 's/^/  files in the view: /'; st "after" auto2
echo "- the view stays in use, nobody touches the automount path"
use() { echo "    read: $(docker exec pgf-d2 sh -c "cat /v/f$1 2>&1 >/dev/null && echo ok" | sed 's/.*: //') | ls: $(docker exec pgf-d2 sh -c 'ls /v 2>&1 >/dev/null && echo ok' | sed 's/.*: //')"; }
for t in 5 15 15 15; do sleep $t; s=$((${s:-0}+t)); st "$s s" auto2; use $((s%9+1)); done
ls $MNT/auto2 >/dev/null; st "path touched again" auto2; use 9
docker restart -t 0 pgf-d2 >/dev/null 2>&1 && echo "  docker restart: ok" ; use 8; gone d2
systemctl stop mnt-pglab-auto1.automount mnt-pglab-auto2.automount mnt-pglab-auto1.mount mnt-pglab-auto2.mount 2>/dev/null
sed -i '/# pglab-test$/d' /etc/fstab; systemctl daemon-reload; rmdir $MNT/auto1 $MNT/auto2; cmp /etc/fstab "$W/fstab.before" && echo "  fstab restored"
fi
rm -rf "$F" "$W"
