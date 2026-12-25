#!/bin/bash
# Part 4: a batch of soaks, up to 5 at a time, each on its own trees.  ./p4_batch.sh live|recon <log>
cd "$(dirname "$0")"; T=$(mktemp -d)
if [ "$1" = live ]; then J="201:150:nfs4: 202:150:nfs4: 203:150:nfs3: 204:120:smb: 205:300:local:"
elif [ "$1" = recon2 ]; then J="311:120:nfs4:manual 312:120:local:manual 313:100:nfs3:delete 314:100:nfs4:keep 315:120:local:manual"
else J="301:50:nfs4:manual 302:50:nfs3:keep 303:50:nfs4:delete 304:40:smb:manual 305:50:local:manual"; fi
for j in $J; do IFS=: read s n k p <<<"$j"; (sudo env ${p:+ENGINE=recon ON_CONFLICT=$p} timeout 280 ./p4_soak.py $s $n $k > $T/$s 2>&1; echo "  [rc=$?]" >> $T/$s) & done; wait
cat $T/* > "$2"; rm -r $T
