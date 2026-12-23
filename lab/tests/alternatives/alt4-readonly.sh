#!/bin/bash
# Alternative (fallback): the master is mounted read-only into the app, no overlay. What do delete,
# metadata edit and upload do then, and what would an adapter have to fetch through the app API?
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
APP=../../apps/immich; PPENV=../../apps/photoprism/.env; LOWER=$NAS/nfs4ro-ext4/master/originals
im() { python3 ../block-c/immich.py "$@"; }
dc() { docker compose -f $APP/compose.yml -f ./alt4-immich-ro.override.yml --env-file $APP/.env "$@"; }
ro_sum() { (cd "$NASDISK/ext4/master/originals/2022/06" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum | sha256sum | cut -c1-16); }
S0=$(ro_sum)

h "A Immich: second external library on a read-only bind mount of originals/2022/06"
xs "docker compose -f $APP/compose.yml -f ./alt4-immich-ro.override.yml --env-file $APP/.env up -d immich-server 2>&1 | tail -1"
until curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping >/dev/null 2>&1; do sleep 2; done
xs "docker exec pg_immich_server sh -c 'ls /mnt/ro | wc -l; touch /mnt/ro/x 2>&1'"
OWNER=$(python3 -c "import json;print(json.load(open('$PGLAB/apps/immich/lab-admin.json'))['userId'])")
LIB=$(im call POST /libraries "{\"ownerId\":\"$OWNER\",\"name\":\"alt4 read-only\",\"importPaths\":[\"/mnt/ro\"]}" | tail -n +2 | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
im call POST "/libraries/$LIB/scan" | head -1; sleep 3; im wait 600 >/dev/null
aid() { python3 -c "import sys; sys.path.insert(0,'../block-c'); import immich; print([a['id'] for a in immich.find('$1') if a['originalPath'].startswith('/mnt/ro/')][0])"; }
ainfo() { python3 -c "
import sys; sys.path.insert(0,'../block-c'); import immich
s, a = immich.call('GET', '/assets/$1')
print('  asset: HTTP', s, {k: a.get(k) for k in ('originalPath','isTrashed','isOffline','status')} if s == 200 else a.get('message'))"; }
h "A1 trash, then empty the trash"
A=$(aid IMG_0037.jpg); x im call DELETE /assets "{\"ids\":[\"$A\"]}"; x im call POST /trash/empty; im wait 120 >/dev/null; sleep 3; ainfo "$A"
xs "ls $LOWER/2022/06/IMG_0037.jpg; docker logs --since 60s pg_immich_server 2>&1 | grep -iE 'EROFS|read-only|error|fail' | sed -E 's/\x1b\[[0-9;]*m//g' | cut -c1-250 | head -6"
h "A2 rescan: does the deleted photo come back?"
im call POST "/libraries/$LIB/scan" | head -1; sleep 3; im wait 300 >/dev/null
xs "python3 -c \"import sys; sys.path.insert(0,'../block-c'); import immich; print([(a['id'][:8], a['originalPath'], 'trashed' if a['isTrashed'] else 'active') for a in immich.find('IMG_0037.jpg') if a['originalPath'].startswith('/mnt/ro/')], 'old id was', '$A'[:8])\""
h "A3 metadata edit (description, rating): the sidecar would go next to the photo"
A=$(aid IMG_0038.jpg); x im call PUT "/assets/$A" '{"description":"edited on a read-only mount","rating":3}'; im wait 120 >/dev/null; sleep 3
xs "python3 -c \"import sys; sys.path.insert(0,'../block-c'); import immich; s,a=immich.call('GET','/assets/$A'); print('description in Immich:', repr(a['exifInfo'].get('description')), 'rating:', a['exifInfo'].get('rating'))\""
xs "ls $LOWER/2022/06/ | grep -c xmp; docker logs --since 60s pg_immich_server 2>&1 | grep -iE 'EROFS|read-only|sidecar' | sed -E 's/\x1b\[[0-9;]*m//g' | cut -c1-250 | head -4"
h "A4 clean up the extra library"
x im call DELETE "/libraries/$LIB"; im wait 300 >/dev/null
xs "docker compose -f $APP/compose.yml --env-file $APP/.env up -d immich-server 2>&1 | tail -1"

h "B PhotoPrism: throwaway instance (SQLite) with originals mounted read-only"
VER=$(grep ^PHOTOPRISM_VERSION= $PPENV | cut -d= -f2); ST=$PGLAB/scratch/alt4-pp; EF=$PGLAB/scratch/alt4-pp.env
grep ^PP_ADMIN_PASSWORD= $PPENV | sed 's/^PP_ADMIN_PASSWORD/PHOTOPRISM_ADMIN_PASSWORD/' > "$EF"; chmod 600 "$EF"
pp() { PP_URL=http://127.0.0.1:2343 python3 ../block-d/pp.py "$@"; }
for RO in false true; do
  docker rm -f pg_alt_pp >/dev/null 2>&1; sudo rm -rf "$ST"; mkdir -p "$ST"
  h "B/$RO PHOTOPRISM_READONLY=$RO"
  xs "docker run -d --name pg_alt_pp -p 127.0.0.1:2343:2342 --env-file <password file> -e PHOTOPRISM_READONLY=$RO -e PHOTOPRISM_DATABASE_DRIVER=sqlite -e PHOTOPRISM_DISABLE_TLS=true -e PHOTOPRISM_DETECT_NSFW=false -v $LOWER/2022/06:/photoprism/originals:ro -v $ST:/photoprism/storage photoprism/photoprism:$VER >/dev/null 2>&1; docker run -d --name pg_alt_pp -p 127.0.0.1:2343:2342 --env-file $EF -e PHOTOPRISM_READONLY=$RO -e PHOTOPRISM_DATABASE_DRIVER=sqlite -e PHOTOPRISM_DISABLE_TLS=true -e PHOTOPRISM_DETECT_NSFW=false -v $LOWER/2022/06:/photoprism/originals:ro -v $ST:/photoprism/storage photoprism/photoprism:$VER | cut -c1-12"
  until curl -fsS -m 2 http://127.0.0.1:2343/api/v1/status >/dev/null 2>&1; do sleep 2; done
  xs "docker exec pg_alt_pp photoprism index 2>&1 | grep -E 'indexed|level=(warn|error)' | cut -c1-200 | tail -3"
  xs "PP_URL=http://127.0.0.1:2343 python3 -c \"import sys; sys.path.insert(0,'../block-d'); import pp; s,c=pp.call('GET','/api/v1/config'); print('photos:', c['count']['photos'], 'readonly:', c.get('readonly'), 'features off:', sorted(k for k,v in c['settings']['features'].items() if not v))\""
  U=$(pp uid IMG_0037.jpg); pp call POST /api/v1/batch/photos/archive "{\"photos\":[\"$U\"]}" >/dev/null
  x pp call POST /api/v1/batch/photos/delete "{\"photos\":[\"$U\"]}"; sleep 2
  xs "ls $LOWER/2022/06/IMG_0037.jpg; PP_URL=http://127.0.0.1:2343 python3 ../block-d/pp.py uid IMG_0037.jpg | sed 's/^$/(photo no longer in the index)/'; docker logs --since 30s pg_alt_pp 2>&1 | grep -iE 'read-only|delete|level=(warn|error)' | cut -c1-220 | tail -4"
  xs "docker exec pg_alt_pp photoprism index 2>&1 | grep -E 'indexed' | cut -c1-200; PP_URL=http://127.0.0.1:2343 python3 ../block-d/pp.py uid IMG_0037.jpg | sed 's/^$/(photo not in the index after re-index)/; s/^p.*/photo is back in the index after re-index/'"
  U=$(pp uid IMG_0038.jpg); xs "PP_URL=http://127.0.0.1:2343 python3 ../block-d/pp.py call PUT /api/v1/photos/$U '{\"Title\":\"edited read-only\",\"TitleSrc\":\"manual\"}' | cut -c1-60; sudo find $ST/sidecar -name 'IMG_0038*' | sed 's#$ST/##'"
  cp "$LOWER/2022/07/IMG_0050.jpg" "$PGLAB/scratch/alt4-upload.jpg"
  xs "PP_URL=http://127.0.0.1:2343 python3 ../block-d/pp.py upload $PGLAB/scratch/alt4-upload.jpg | cut -c1-260; docker logs --since 20s pg_alt_pp 2>&1 | grep -iE 'read-only|upload|import|level=(warn|error)' | cut -c1-220 | tail -4"
done
docker rm -f pg_alt_pp >/dev/null 2>&1; sudo rm -rf "$ST" "$EF" "$PGLAB/scratch/alt4-upload.jpg"
h "master part used here"
echo "  originals/2022/06 digest before $S0, after $(ro_sum)"
