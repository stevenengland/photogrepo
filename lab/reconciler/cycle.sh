#!/bin/bash
# cycle.sh - one refresh cycle of the lab: stop apps, reconcile, verify the views, start apps, rescan.
#   cycle.sh [app ...]          default: every app that has a compose project and an upper dir
# Environment: MAX_DELETES (50), CONFIRM_DELETES=1, PRE_START_HOOK (command run after reconcile,
#              before the views come back: the place where new photos are ingested into the master),
#              CACHE_SYNC=drop|none (how the NAS client cache is made coherent, default drop),
#              RESCAN=1 (trigger the apps' own scan instead of waiting for their schedule)
set -u
HERE=$(cd "$(dirname "$0")" && pwd); . "$HERE/../setup/lab.env"
REPO_RW=${REPO_RW:-$NAS/nfs4-ext4/master}          # the service's read-write path to the repo
APPS=${*:-}; [ -z "$APPS" ] && for a in immich photoprism; do [ -d "$LOCAL/ext4/views/$a/upper" ] && [ -f "$HERE/../apps/$a/.env" ] && APPS="$APPS $a"; done
ts() { date +%s.%N; }; el() { python3 -c "import sys; print('%.1f' % (float(sys.argv[2])-float(sys.argv[1])))" "$1" "$2"; }
log() { echo "[cycle $(date -u +%H:%M:%S)] $*"; }
compose() { local a=$1; shift; docker compose -f "$HERE/../apps/$a/compose.yml" --env-file "$HERE/../apps/$a/.env" "$@"; }
landing_of() { case $1 in immich) echo "$PGLAB/apps/immich/library/upload";; esac; }

T0=$(ts)
log "apps:$APPS"
for a in $APPS; do compose $a stop -t 30 >/dev/null 2>&1; done
T1=$(ts); log "apps stopped after $(el $T0 $T1) s"
for a in $APPS; do
  if grep -q "volumes/pg-${a}_view/_data" /proc/mounts; then log "ABORT: view of $a is still mounted"; exit 1; fi
done
log "views unmounted"

args=(); for a in $APPS; do args+=(--upper "$a=$LOCAL/ext4/views/$a/upper"); l=$(landing_of $a); [ -n "$l" ] && args+=(--landing "$a=$l"); done
sudo python3 "$HERE/reconcile.py" apply --repo "$REPO_RW" "${args[@]}" --max-deletes "${MAX_DELETES:-50}" ${CONFIRM_DELETES:+--confirm-deletes} > "$PGLAB/scratch/last-reconcile.json"; rc=$?
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print('  plan:', json.dumps(d['plan'])); print('  result: applied=%d skipped=%d blocked=%s' % (d['result']['applied'], len(d['result']['skipped']), d['result']['blocked'])); [print('  skipped:', s) for s in d['result']['skipped']]" "$PGLAB/scratch/last-reconcile.json"
T2=$(ts); log "reconcile done after $(el $T1 $T2) s (rc=$rc)"
if [ -n "${PRE_START_HOOK:-}" ]; then log "hook: $PRE_START_HOOK"; bash -c "$PRE_START_HOOK"; fi
sync
case ${CACHE_SYNC:-drop} in
  drop) sudo sh -c 'echo 2 > /proc/sys/vm/drop_caches'; log "NAS client cache dropped (drop_caches=2)";;
  none) log "NAS client cache NOT synced";;
esac

fail=0
for a in $APPS; do
  # the view must be the compose-defined overlay volume; a plain `docker run -v name:...` would
  # silently create an EMPTY local volume of that name
  docker volume inspect "pg-${a}_view" >/dev/null 2>&1 || compose $a create >/dev/null 2>&1
  vt=$(docker volume inspect -f '{{index .Options "type"}}' "pg-${a}_view" 2>/dev/null)
  if [ "$vt" != overlay ]; then log "view volume of $a is not an overlay volume (type='$vt')"; fail=1; continue; fi
  sudo python3 "$HERE/reconcile.py" expect --repo "$REPO_RW" --upper "$LOCAL/ext4/views/$a/upper" > "$PGLAB/scratch/expect-$a.txt"
  docker run --rm -v "pg-${a}_view:/v:ro" alpine:3 sh -c 'cd /v && find . -type f | sed "s#^\./##" | sort' > "$PGLAB/scratch/merged-$a.txt" 2> "$PGLAB/scratch/merged-$a.err" || { log "view of $a does not mount: $(head -c 300 "$PGLAB/scratch/merged-$a.err")"; fail=1; continue; }
  sort -o "$PGLAB/scratch/expect-$a.txt" "$PGLAB/scratch/expect-$a.txt"
  if cmp -s "$PGLAB/scratch/expect-$a.txt" "$PGLAB/scratch/merged-$a.txt"; then log "view of $a verified: $(wc -l < "$PGLAB/scratch/merged-$a.txt") files, identical to the expected listing"
  else log "VIEW OF $a DIFFERS from the expected listing:"; diff "$PGLAB/scratch/expect-$a.txt" "$PGLAB/scratch/merged-$a.txt" | head -10; fail=1; fi
done
T3=$(ts)
if [ $fail = 1 ]; then log "ABORT: apps stay stopped (a wrong view would make them drop assets)"; exit 1; fi
for a in $APPS; do compose $a up -d >/dev/null 2>&1; done
for a in $APPS; do
  case $a in
    immich) until curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping >/dev/null 2>&1; do sleep 1; done;;
    photoprism) until curl -fsS -m 2 http://127.0.0.1:2342/api/v1/status >/dev/null 2>&1; do sleep 1; done;;
  esac
done
T4=$(ts); log "apps answer again: downtime $(el $T0 $T4) s (stop $(el $T0 $T1), reconcile $(el $T1 $T2), verify $(el $T2 $T3), start $(el $T3 $T4))"
if [ "${RESCAN:-1}" = 1 ]; then
  for a in $APPS; do
    case $a in
      immich) python3 "$HERE/../tests/block-c/immich.py" call POST "/libraries/$(cat "$PGLAB/scratch/immich-lib.id")/scan" | head -1; python3 "$HERE/../tests/block-c/immich.py" wait 1800;;
      photoprism) docker exec pg_photoprism photoprism index --cleanup 2>&1 | tail -2;;
    esac
  done
  log "rescan finished $(el $T4 $(ts)) s after start"
fi
