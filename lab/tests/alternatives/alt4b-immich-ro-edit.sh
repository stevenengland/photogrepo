#!/bin/bash
# Follow-up to alt4 step A3: what exactly happens to a metadata edit when the library is read-only?
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
APP=../../apps/immich
im() { python3 ../block-c/immich.py "$@"; }
docker compose -f $APP/compose.yml -f ./alt4-immich-ro.override.yml --env-file $APP/.env up -d immich-server >/dev/null 2>&1
until curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping >/dev/null 2>&1; do sleep 2; done
OWNER=$(python3 -c "import json;print(json.load(open('$PGLAB/apps/immich/lab-admin.json'))['userId'])")
LIB=$(im call POST /libraries "{\"ownerId\":\"$OWNER\",\"name\":\"alt4b read-only\",\"importPaths\":[\"/mnt/ro\"]}" | tail -n +2 | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
im call POST "/libraries/$LIB/scan" >/dev/null; sleep 3; im wait 600 >/dev/null
h "metadata edit on a read-only external library, polled"
python3 - <<PY
import sys, time, subprocess; sys.path.insert(0, '../block-c'); import immich
a = [a for a in immich.find('IMG_0039.jpg') if a['originalPath'].startswith('/mnt/ro/')][0]
t0 = time.time()
s, r = immich.call('PUT', '/assets/' + a['id'], {'description': 'edited on a read-only mount', 'rating': 3})
print('  PUT /assets/<id> {description, rating:3} -> HTTP', s, '| response shows description=%r rating=%r' % (r['exifInfo']['description'], r['exifInfo']['rating']))
for d in (0.5, 2, 5, 15, 40):
    time.sleep(max(0, t0 + d - time.time()))
    s, g = immich.call('GET', '/assets/' + a['id'])
    print('  t=%4.1fs GET -> description=%r rating=%r' % (d, g['exifInfo']['description'], g['exifInfo']['rating']))
PY
xs "docker logs --since 70s pg_immich_server 2>&1 | sed -E 's/\x1b\[[0-9;]*m//g' | grep -iE 'error|warn|EROFS|sidecar|exiftool' | grep -v RouterExplorer | cut -c1-260 | head -8"
xs "ls $NAS/nfs4ro-ext4/master/originals/2022/06/ | grep -c xmp"
im call DELETE "/libraries/$LIB" >/dev/null; im wait 300 >/dev/null
docker compose -f $APP/compose.yml --env-file $APP/.env up -d immich-server 2>&1 | tail -1
