#!/bin/bash
# Block C, step 1: external library on the view, full scan, thumbnails, ML. Does the write layer grow?
. "$(dirname "$0")/common.sh"
h "state before: master digest (taken on the NAS disk), empty write layer"
master_sum > "$PGLAB/scratch/master.sum"; echo "  master digest: $(cat "$PGLAB/scratch/master.sum")  files: $(sudo find "$MASTER_DISK" -type f | wc -l)"
rm -f "$SNAP"; upper
xs "docker exec pg_immich_server sh -c 'id -u; grep \" /mnt/view \" /proc/mounts | cut -c1-90; ls /mnt/view | tr \"\\n\" \" \"'"

h "create the external library with import path /mnt/view and scan it"
UID_=$(python3 -c "import json;print(json.load(open('/srv/pglab/apps/immich/lab-admin.json'))['userId'])")
LIB=$(im call POST /libraries "{\"ownerId\":\"$UID_\",\"name\":\"photogrepo view\",\"importPaths\":[\"/mnt/view\"]}" | tail -n +2 | jqr 'print(d["id"])')
echo "$LIB" > "$PGLAB/scratch/immich-lib.id"; echo "  library id: $LIB"
x im call POST "/libraries/$LIB/validate" '{"importPaths":["/mnt/view"]}'
t0=$(date +%s)
x im call POST "/libraries/$LIB/scan"
x im wait 3600
echo "  scan + all jobs took $(( $(date +%s) - t0 )) s"
x im call GET "/libraries/$LIB/statistics"
xs "python3 ./immich.py call GET /queues | tail -n +2 | python3 -c \"import json,sys; [print('  %-22s completed=%-5d failed=%d' % (q['name'], q['statistics']['completed'], q['statistics']['failed'])) for q in json.load(sys.stdin) if q['statistics']['completed'] or q['statistics']['failed']]\""

h "write layer after scan, thumbnails, metadata extraction, face detection, smart search, OCR"
upper
master_check

h "people found by face clustering"
xs "python3 ./immich.py call GET '/people?withHidden=true' | tail -n +2 | python3 -c \"import json,sys; d=json.load(sys.stdin); print('  people:', d.get('total'), [p['id'][:8] for p in d['people']])\""
xs "sudo du -sh /srv/pglab/apps/immich/library/thumbs 2>/dev/null; sudo find /srv/pglab/apps/immich/library -type f | sed 's#/srv/pglab/apps/immich/library/##; s#/.*##' | sort | uniq -c"
