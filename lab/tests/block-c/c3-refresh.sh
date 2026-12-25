#!/bin/bash
# Block C, step 3: refresh cycle with the reconciler prototype. Does Immich keep albums, people,
# edits and metadata when the master changes underneath and the write layer is cleaned?
. "$(dirname "$0")/common.sh"
LIB=$(cat "$PGLAB/scratch/immich-lib.id"); R=../../reconciler; APP=../../apps/immich
WATCH="IMG_0010.jpg IMG_0020.jpg IMG_0030.jpg IMG_0031.jpg IMG_0040.jpg IMG_0050.jpg IMG_0080.jpg PORTRAIT_01_1.jpg IMG_0001.jpg IMG_0002.jpg NEW_0001.jpg"
sums() { (cd "$1" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum); }

h "0 one-time: give the master the repo layout (originals/, trash/, ...) and point the view at originals/"
x python3 state.py $WATCH | tee "$PGLAB/scratch/immich-state.before" >/dev/null; sed 's/^/  /' "$PGLAB/scratch/immich-state.before"
xs "docker compose -f $APP/compose.yml --env-file $APP/.env stop -t 30 2>&1 | tail -1; grep -c pg-immich_view /proc/mounts"
sums "$MASTER_DISK" | sed 's#  \./#  #' > "$PGLAB/scratch/originals.before"
xs "sudo mkdir -p $MASTER_DISK/originals && cd $MASTER_DISK && sudo mv 2022 2023 2024 2025 originals/ && ls"
xs "sed -i 's#^PG_LOWER=.*#PG_LOWER=$NAS/nfs4ro-ext4/master/originals#' $APP/.env $APP/example.env; docker compose -f $APP/compose.yml --env-file $APP/.env rm -f immich-server >/dev/null 2>&1; docker volume rm pg-immich_view"
x im call PATCH "/libraries/$LIB" '{"exclusionPatterns":["**/eingang/immich/**"]}' 2>/dev/null || true

h "1 the write layer before the cycle"
xs "sudo python3 $R/reconcile.py plan --repo $NAS/nfs4-ext4/master --upper immich=$UPPER --landing immich=$PGLAB/apps/immich/library/upload | sed 's#[0-9a-f-]\{36\}/#<user-id>/#'"

h "2 the cycle; while the view is down, 5 new photos are ingested into the master (as the core's ingest would)"
HOOK="python3 -I $(cd ../../setup && pwd)/30-testdata.py $PGLAB/scratch/newphotos --count 5 --seed 99 >/dev/null && cd $PGLAB/scratch/newphotos && for f in \$(find . -name '*.jpg'); do n=\$(basename \$f | sed 's/IMG/NEW/'); sudo install -D -m 644 \$f $NAS/nfs4-ext4/master/originals/2026/01/\$n; done; echo '  ingested: '\$(ls $NAS/nfs4-ext4/master/originals/2026/01 | tr '\n' ' ')"
PRE_START_HOOK="$HOOK" $R/cycle.sh immich 2>&1 | sed 's#[0-9a-f-]\{36\}#<uuid>#g; s/^/  /'

h "3 master after the cycle (checked on the NAS disk)"
sums "$MASTER_DISK/originals" | sed 's#  \./#  #' > "$PGLAB/scratch/originals.after"
xs "diff <(sort -k2 $PGLAB/scratch/originals.before) <(sort -k2 $PGLAB/scratch/originals.after) | sed 's#[0-9a-f-]\{36\}#<uuid>#g; s/^\([<>]\) [0-9a-f]\{52\}/\1 /' "
xs "cd $MASTER_DISK && sudo find trash derived meta -type f | sed 's#[0-9a-f-]\{36\}#<uuid>#g'"
xs "sudo cat $MASTER_DISK/state/journal.jsonl | python3 -c \"import json,sys; [print(' ', r['app'], r['action'], r['path'][:60].replace(r['path'][15:51],'<uuid>') if 'eingang' in r['path'] else r['path'], r.get('via','')) for r in map(json.loads, sys.stdin)]\""

h "4 the write layer after the cycle"
rm -f "$SNAP"; upper

h "5 Immich state after the cycle and rescan, compared with before"
python3 state.py $WATCH > "$PGLAB/scratch/immich-state.after"
xs "diff $PGLAB/scratch/immich-state.before $PGLAB/scratch/immich-state.after"
xs "python3 ./immich.py call GET /libraries/$LIB/statistics | grep -E 'photos|videos|total'"
