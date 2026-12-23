#!/bin/bash
# Block D, step 2b: WebDAV on the originals folder (the first attempt in d2 had a quoting bug in
# MKCOL and wrong paths; the directory MOVE result there, HTTP 403 / EXDEV, is valid).
. "$(dirname "$0")/common.sh"
PW=$(sed -n 's/^PP_ADMIN_PASSWORD=//p' ../../apps/photoprism/.env)
dav() { echo "\$ curl -u admin:*** $*" | sed 's#http://127.0.0.1:2342##g'; curl -sS -o /dev/null -w '  HTTP %{http_code}\n' -u "admin:$PW" "$@"; }
O=http://127.0.0.1:2342/originals
upper >/dev/null
h "new directory, new file, rename of the new file"
dav -X MKCOL $O/dav-in/
dav -T "$PGLAB/scratch/ppupl/PPNEW_2.jpg" $O/dav-in/PPNEW_2.jpg
dav -X MOVE -H "Destination: $O/dav-in/PPNEW_2_renamed.jpg" $O/dav-in/PPNEW_2.jpg
h "rename of the new directory (exists only in the write layer)"
dav -X MOVE -H "Destination: $O/dav-in-renamed" $O/dav-in
h "move a master file to another directory"
dav -X MOVE -H "Destination: $O/2023/IMG_0101_moved.jpg" $O/2023/02/IMG_0101.jpg
h "rename a master directory"
dav -X MOVE -H "Destination: $O/2023/05-renamed" $O/2023/05
xs "docker logs --since 10s pg_photoprism 2>&1 | grep -iE 'cross-device' | tail -1 | sed 's/time=\"[^\"]*\" //' | cut -c1-200; docker exec pg_photoprism sh -c 'ls /photoprism/originals/2023 | tr \"\\n\" \" \"'"
h "delete a master file and a master directory"
dav -X DELETE $O/2023/02/IMG_0105.jpg
dav -X DELETE $O/2023/12/
sleep 3; upper
orig_check
xs "sudo python3 ../../reconciler/reconcile.py plan --repo $NAS/nfs4-ext4/master --upper photoprism=$UPPER | grep -vE ' 2022/01/2022| 2023/0[34]/| 2023/10/' | cut -c1-150"
