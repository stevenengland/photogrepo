#!/bin/bash
# Bring up the test library and both apps on their views. Idempotent; safe to re-run after reset.sh apps.
#   master repo:  $NASDISK/ext4/master/{originals,trash,derived,meta,state}   (the "NAS side")
#   view lower:   $NAS/nfs4ro-ext4/master/originals    (read-only, root-squashed NFS mount)
#   write layers: $LOCAL/ext4/views/<app>/{upper,work} (local ext4)
#   app state:    $PGLAB/apps/<app>
set -euo pipefail
cd "$(dirname "$0")"; . ./lab.env
MASTER=$NASDISK/ext4/master
gen() { head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9'; }

if [ ! -d "$MASTER/originals" ]; then
  [ -d "$PGLAB/testdata-src/portraits" ] || ./31-portraits.sh
  sudo mkdir -p "$MASTER/originals"; sudo chown "$(id -u):$(id -g)" "$MASTER" "$MASTER/originals"
  python3 -I ./30-testdata.py "$MASTER/originals" --count 240 --portraits "$PGLAB/testdata-src/portraits"
fi
sudo mkdir -p "$MASTER"/{trash,derived,meta,state} "$PGLAB/scratch"; sudo chown "$(id -u)" "$PGLAB/scratch"
ls "$NAS/nfs4ro-ext4/master/originals" >/dev/null     # fails if the NAS mount is missing

for app in immich photoprism; do
  sudo mkdir -p "$PGLAB/apps/$app" "$LOCAL/ext4/views/$app/upper" "$LOCAL/ext4/views/$app/work"
  env=../apps/$app/.env
  [ -f "$env" ] || sed -E "s/^(DB_PASSWORD|PP_ADMIN_PASSWORD|PP_DB_PASSWORD)=.*/\1=$(gen)/" "../apps/$app/example.env" > "$env"
done
sudo mkdir -p "$PGLAB/apps/photoprism"/{storage,import,database}

docker compose -f ../apps/immich/compose.yml --env-file ../apps/immich/.env up -d
docker compose -f ../apps/photoprism/compose.yml --env-file ../apps/photoprism/.env up -d
until curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping >/dev/null 2>&1; do sleep 2; done
until curl -fsS -m 2 http://127.0.0.1:2342/api/v1/status >/dev/null 2>&1; do sleep 2; done

# Immich: admin user, API key (kept outside the repo) and the external library on the view
cred=$PGLAB/apps/immich/lab-admin.json
[ -f "$cred" ] || { sudo touch "$cred"; sudo chown "$(id -u)" "$cred"; chmod 600 "$cred"; echo '{}' > "$cred"; }
im="python3 ../tests/block-c/immich.py"
$im init
if [ ! -s "$PGLAB/scratch/immich-lib.id" ]; then
  uid=$(python3 -c "import json;print(json.load(open('$cred'))['userId'])")
  $im call POST /libraries "{\"ownerId\":\"$uid\",\"name\":\"photogrepo view\",\"importPaths\":[\"/mnt/view\"],\"exclusionPatterns\":[\"**/eingang/immich/**\"]}" \
    | tail -n +2 | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' > "$PGLAB/scratch/immich-lib.id"
  $im call POST "/libraries/$(cat "$PGLAB/scratch/immich-lib.id")/scan" | head -1
fi
docker ps --format '{{.Names}}\t{{.Status}}' | grep pg_
echo "Immich: http://127.0.0.1:2283   PhotoPrism: http://127.0.0.1:2342   (loopback only)"
echo "PhotoPrism admin password: lab/apps/photoprism/.env   Immich admin: $cred"
