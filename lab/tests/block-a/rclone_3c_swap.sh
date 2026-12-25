#!/bin/bash
# rclone 3c: swap the view underneath a RUNNING container after a change of the master (made on the NAS disk).
#   sudo ./rclone_3c_swap.sh [gen|hup|refresh|refresh0|drop|drop0]  without argument all: the first four at the same time, then the drops
# gen: a new rclone process per generation; hup / refresh: one rclone process, SIGHUP or rc vfs/refresh of the
# changed directory, then the swap. In the container: a loop lists and reads as fast as it can, one process
# writes an upload across all swaps, one holds a master file open. 
# drop: rc vfs/refresh, then drop_caches=2, the view stays mounted (no swap). refresh0 / drop0: the same with --attr-timeout 0s.
# The changed file grows with every change, so a reader that still uses the old size gets a cut-off file.
M=${1:-}; set -u; . "$(dirname "$0")/rclone_lib.sh"
if [ -z "$M" ]; then for i in gen hup refresh refresh0; do "./$(basename "$0")" $i > "$PGLAB/scratch/rclone3c-$i.out" 2>&1 & done; wait; for i in drop drop0; do "./$(basename "$0")" $i > "$PGLAB/scratch/rclone3c-$i.out" 2>&1; done; cat "$PGLAB"/scratch/rclone3c-{gen,hup,refresh,refresh0,drop,drop0}.out; rm -f "$PGLAB"/scratch/rclone3c-*.out; exit; fi
W=$W-$M; N=12; F=$TREE/swap$M; V=$PGLAB/scratch/rclone-view-$M; C=pgs-$M; S=$PGLAB/scratch/rclone-swap$M.sock
rm -rf "$W" "$F"; mkdir -p "$F/a" "$W/upper" "$W/work" "$V/view"; for i in $(seq 60); do echo old$i > "$F/a/f$i.jpg"; done; printf "old1 END\n" > "$F/a/f1.jpg"; chown -R $SMB_USER: "$F"
R="--allow-other --read-only --dir-cache-time 87600h"; case $M in *0) R="$R --attr-timeout 0s";; esac
body() { printf "%s %s END\n" "$1" "$(head -c $(($2*3000)) /dev/zero | tr "\0" x)"; }   # content that grows with $2
rcmount sw$M-0 $R --rc --rc-no-auth --rc-addr "unix://$S" >/dev/null; L=$MNT/sw$M-0
SV() { python3 -B ../live/swapview.py "$V/view" "$L/swap$M" "$W/upper" "$W/work"; }
SV >/dev/null; docker run -d --name $C -v "$V:/mnt:rslave" python:3-alpine sleep 600 >/dev/null 2>&1 || { docker pull -q python:3-alpine >/dev/null; docker rm -f $C >/dev/null 2>&1; docker run -d --name $C -v "$V:/mnt:rslave" python:3-alpine sleep 600 >/dev/null; }
docker exec -d $C python3 -c '
import os,collections
c=collections.Counter()
while not os.path.exists("/tmp/stop"):
    try: n=len([x for x in os.listdir("/mnt/view/a") if x.startswith("f")]); c["listing complete" if n>=59 else "SHORT listing (%d)"%n]+=1
    except OSError as e: c["listing error: "+e.strerror]+=1
    try: r=open("/mnt/view/a/f1.jpg").read().strip(); c["read complete" if r.endswith("END") else "read CUT OFF"]+=1
    except OSError as e: c["read error: "+e.strerror]+=1
open("/tmp/loop","w").write("\n".join("    %-34s %d" % x for x in sorted(c.items()))+"\n")'
docker exec -d $C python3 -c '
import time,os
f=open("/mnt/view/a/upload.jpg","w",buffering=1); i=0
while not os.path.exists("/tmp/stopup"): f.write("%04d\n" % i); i+=1; time.sleep(.02)
f.close(); open("/tmp/up","w").write(str(i))'
docker exec -d $C python3 -c '
import os,time
f=open("/mnt/view/a/f9.jpg"); f.read()
while not os.path.exists("/tmp/stop"): time.sleep(.1)
try: f.seek(0); r=f.read().strip()
except OSError as e: r=e.strerror
open("/tmp/held","w").write(r)'
docker exec $C sh -c 'rm /mnt/view/a/f20.jpg; echo app > /mnt/view/a/f21.jpg'; sleep 1.5
rss() { local s=0 p n=0; for p in $(pgrep -f "rclone mount pgnas:$TREE $MNT/sw$M-"); do s=$((s+$(awk '/VmRSS/{print $2}' /proc/$p/status))); n=$((n+1)); done; echo "$n rclone process(es), $((s/1024)) MB"; }
h "method $M"; echo "  at the start: $(rss)"; ok=0; T=()
for n in $(seq $N); do
  body new$n $n > "$F/a/.t"; mv "$F/a/.t" "$F/a/f1.jpg"; echo new$n > "$F/a/f9.jpg"; echo x > "$F/a/fnew$n.jpg"; rm "$F/a/f$((40+n)).jpg"; echo master$n > "$F/a/f21.jpg"
  s=$(date +%s%N)
  case ${M%0} in
    gen) mkdir -p $MNT/sw$M-$n; rclone mount "pgnas:$TREE" $MNT/sw$M-$n --config $CONF $R --daemon >/dev/null 2>&1 </dev/null; L=$MNT/sw$M-$n;;
    hup) kill -HUP "$(pgrep -f "rclone mount pgnas:$TREE $MNT/sw$M-0 ")"; sleep .2;;
    refresh|drop) rclone rc --unix-socket "$S" vfs/refresh dir=swap$M/a >/dev/null;;
  esac
  if [ ${M%0} = drop ]; then dropc 2; else SV >/dev/null || echo "  SWAP FAILED"; fi; e=$(date +%s%N); [ $M = gen ] && { umount -l $MNT/sw$M-$((n-1)); rmdir $MNT/sw$M-$((n-1)); }
  T+=($(( (e-s)/1000000 )))
  r=$(docker exec $C sh -c "tr -d x < /mnt/view/a/f1.jpg; cat /mnt/view/a/fnew$n.jpg /mnt/view/a/f21.jpg; test -e /mnt/view/a/f$((40+n)).jpg && echo there || echo gone; test -e /mnt/view/a/f20.jpg && echo there || echo gone" | tr '\n' ' ')
  [ "$r" = "new$n  END x app gone gone " ] && ok=$((ok+1)) || echo "  swap $n: view shows: $r"
done
echo "  $N changes; right at the first look after the swap: $ok (new content, new file, deleted file gone, the app's own delete and edit still win)"
echo "  change to view in ms: ${T[*]}"; echo "  at the end: $(rss)"
docker exec $C sh -c 'touch /tmp/stopup; sleep 1; echo after > /mnt/view/a/after.jpg; touch /tmp/stop'; sleep 1.5
echo "  what the reading loop saw:"; docker exec $C cat /tmp/loop
echo "  upload written across all swaps: $(docker exec $C cat /tmp/up) lines written, $(wc -l < "$W/upper/a/upload.jpg") in the write layer"
echo "  file held open since before the first swap reads: $(docker exec $C cat /tmp/held) (master now: $(cat "$F/a/f9.jpg"))"
echo "  after the held files are closed: $(sleep 2; rss)"
docker rm -f $C >/dev/null; umount -l "$V/view"; for m in $MNT/sw$M-*; do umount -l "$m"; rmdir "$m"; done; rm -rf --one-file-system "$V" "$F" "$W" "$S"
