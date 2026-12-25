#!/bin/bash
# Part 3: PhotoPrism with redirect_dir=on: directory renames by WebDAV, then index, delete, upload,
# restart; what a switch back to nofollow does; then both apps back to the saved state.
#   ./r4-apps.sh save | on | actions | back-to-nofollow | restore
. "$(dirname "$0")/common.sh"
SAVE=$PGLAB/scratch/rd-save; V=$LOCAL/ext4/views; A=$PGLAB/apps
MD=$NASDISK/ext4/master
C="docker compose -f ../../apps/photoprism/compose.yml --env-file ../../apps/photoprism/.env"
CI="docker compose -f ../../apps/immich/compose.yml --env-file ../../apps/immich/.env"
ON="$C -f photoprism-redirect-on.override.yml"
pp() { python3 ../block-d/pp.py "$@"; }
PHOTOS="IMG_0020.jpg IMG_0101.jpg IMG_0130.jpg IMG_0131.jpg IMG_0132.jpg IMG_0140.jpg PORTRAIT_01_1.jpg"
IMMICH="IMG_0020.jpg IMG_0030.jpg IMG_0050.jpg IMG_0110.jpg IMG_0130.jpg IMG_0140.jpg IMG_0225.jpg PORTRAIT_01_1.jpg"
sql() { docker exec pg_photoprism_mariadb sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD" photoprism -N -B -e "$0"' "$1"; }
uids() { sql "select p.photo_uid, f.file_hash, f.file_name, if(p.deleted_at is null,'live','deleted') from files f join photos p on p.id=f.photo_id where f.file_root='/' and f.file_missing=0 order by f.file_name, f.id"; }
master() { (cd "$MD" && sudo find . -type f -print0 | sort -z | sudo xargs -0 sha256sum | sha256sum | cut -c1-16; sudo find . -printf '%p %m %u %s %T@\n' | sort | sha256sum | cut -c1-16) | tr '\n' ' '; echo; }
layers() { sudo python3 -c "
import sys; sys.dont_write_bytecode=True; sys.path.insert(0,'.'); import rd, os
for a in ('immich','photoprism'):
    print(a+':', '; '.join(rd.upper_list(os.path.join('$V',a,'upper'))) or '(empty)')" ; }
wait_pp() { until curl -fsS -m 2 http://127.0.0.1:2342/api/v1/status >/dev/null 2>&1; do sleep 1; done; }
wait_im() { until curl -fsS -m 2 http://127.0.0.1:2283/api/server/ping >/dev/null 2>&1; do sleep 1; done; }
idx() { xs "docker exec pg_photoprism photoprism index --cleanup 2>&1 | grep -E 'level=(warn|error)|indexed|removed|moved|renamed' | sed 's/time=\"[^\"]*\" //' | cut -c1-200 | sort | uniq -c | sort -rn | head -12"; }
moptions() { xs "docker exec pg_photoprism sh -c 'grep \" /photoprism/originals \" /proc/mounts' | sed 's/.*workdir=[^,]*,//'"; }
dav() { local pw; pw=$(sed -n 's/^PP_ADMIN_PASSWORD=//p' ../../apps/photoprism/.env); echo "\$ curl -u admin:*** $*" | sed 's#http://127.0.0.1:2342##g'; curl -sS -o /dev/null -w '  HTTP %{http_code}\n' -u "admin:$pw" "$@"; }
O=http://127.0.0.1:2342/originals
state_all() { (cd ../block-c && python3 state.py $IMMICH) > "$SAVE/im.$1"; pp state $PHOTOS > "$SAVE/pp.$1"; uids > "$SAVE/uids.$1"; layers > "$SAVE/layers.$1"; master > "$SAVE/master.$1"; }
remount() { # compose command; removes and recreates the volume definition, the write layer stays
  $C down -t 30 >/dev/null 2>&1; docker volume rm pg-photoprism_view >/dev/null; "$@" up -d >/dev/null 2>&1; wait_pp; }

case ${1:?phase} in
save)
  h "save: state of both apps, database dumps, then a copy of write layers and app state with both stacks stopped"
  sudo rm -rf "$SAVE"; sudo mkdir -p "$SAVE"; sudo chown "$(id -u)" "$SAVE"
  state_all start
  docker exec pg_photoprism_mariadb sh -c 'mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" --skip-dump-date photoprism' > "$SAVE/photoprism.sql"; echo "  mariadb-dump rc=$?"
  docker exec pg_immich_postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$SAVE/immich.sql"; echo "  pg_dump rc=$?"
  $C stop -t 30 >/dev/null 2>&1; $CI stop -t 30 >/dev/null 2>&1
  xs "grep -c 'volumes/pg-.*_view/_data' /proc/mounts"
  sudo cp -a "$V" "$SAVE/views"; sudo cp -a "$A" "$SAVE/apps"
  xs "sudo diff -r --no-dereference $V $SAVE/views 2>&1 | grep -v 'character special' | head -3; sudo du -sh $SAVE | cut -f1; grep -c . $SAVE/uids.start; cat $SAVE/master.start $SAVE/layers.start"
  $CI up -d >/dev/null 2>&1; $C up -d >/dev/null 2>&1; wait_im; wait_pp; echo "  both apps answer again";;
on)
  h "PhotoPrism view with redirect_dir=on (same lower, same write layer)"
  remount $ON; moptions
  h "control: nothing changed by the remount"; pp state $PHOTOS | diff "$SAVE/pp.start" - && echo "  PhotoPrism state identical to the start";;
actions)
  h "1 WebDAV MOVE of three master directories (HTTP 403 with nofollow, block D)"
  dav -X MOVE -H "Destination: $O/2023/06-renamed" $O/2023/06
  dav -X MOVE -H "Destination: $O/2025/06-portraits" $O/2025/06
  dav -X MOVE -H "Destination: $O/2022-archive" $O/2022
  xs "docker exec pg_photoprism sh -c 'cd /photoprism/originals; ls; ls 2023; ls 2023/06-renamed | wc -l; ls 2022-archive | tr \"\\n\" \" \"'"
  layers | sed 's/^/  /'
  h "2 index, then the state against the start (< before, > after)"
  idx; pp state $PHOTOS > "$SAVE/pp.renamed"; uids > "$SAVE/uids.renamed"
  xs "diff $SAVE/pp.start $SAVE/pp.renamed | cut -c1-230"
  xs "python3 - $SAVE/uids.start $SAVE/uids.renamed <<'PY'
import sys
r=lambda f: [l.rstrip('\n').split('\t') for l in open(f)]
a,b=r(sys.argv[1]),r(sys.argv[2]); live=lambda x:[y for y in x if y[3]=='live']
A={(h):(u,n) for u,h,n,_ in live(a)}; B={(h):(u,n) for u,h,n,_ in live(b)}
moved=[h for h in A if h in B and A[h][1]!=B[h][1]]
print('files before %d, after %d; files with a new path: %d, of these with the same photo uid: %d' % (len(live(a)),len(live(b)),len(moved),sum(A[h][0]==B[h][0] for h in moved)))
print('files whose uid changed: %d; hashes missing after: %d' % (sum(A[h][0]!=B[h][0] for h in A if h in B), len(set(A)-set(B))))
PY"
  h "3 delete and upload inside a renamed directory"
  U=$(pp uid IMG_0135.jpg); xs "python3 ../block-d/pp.py call POST /api/v1/batch/photos/archive '{\"photos\":[\"$U\"]}'; python3 ../block-d/pp.py call POST /api/v1/batch/photos/delete '{\"photos\":[\"$U\"]}'"
  dav -X DELETE $O/2022-archive/03/IMG_0021.jpg
  cp "$PGLAB/scratch/ppupl/PPNEW_2.jpg" "$SAVE/RD_NEW.jpg"; exiftool -q -overwrite_original -DateTimeOriginal="2023:06:20 10:00:00" -Comment=rd "$SAVE/RD_NEW.jpg"
  dav -T "$SAVE/RD_NEW.jpg" $O/2023/06-renamed/RD_NEW.jpg
  sleep 2; idx; layers | sed 's/^/  /'; pp state IMG_0130.jpg IMG_0135.jpg IMG_0021.jpg RD_NEW.jpg | sed 's/^/  /' | cut -c1-230
  h "4 restart the container, then down and up again (new mount)"
  list() { docker exec pg_photoprism sh -c 'cd /photoprism/originals && find . -type f | sort | sha256sum | cut -c1-16; find . -type f | wc -l' | tr '\n' ' '; }
  pp state $PHOTOS > "$SAVE/pp.a"; a=$(list); docker restart -t 30 pg_photoprism >/dev/null; wait_pp; b=$(list); remount $ON; c=$(list); idx; pp state $PHOTOS > "$SAVE/pp.b"
  echo "  view listing (digest, files): before $a| after restart $b| after down/up $c"; cmp "$SAVE/pp.a" "$SAVE/pp.b" && echo "  PhotoPrism state identical before and after"
  h "5 what the classifier says about this write layer (read-only)"
  xs "sudo python3 -B ../../reconciler/classify_upper.py --lower $NAS/nfs4ro-ext4/master/originals --upper $V/photoprism/upper | python3 -c \"
import json,sys
for c in json.load(sys.stdin)['changes']: print({k:c[k] for k in ('type','path','from','lower_path','source_exists_in_lower') if k in c})\""
  h "6 master on the NAS disk, and Immich's write layer and state"
  master > "$SAVE/master.actions"; xs "cmp $SAVE/master.start $SAVE/master.actions && echo master identical to the start";;
back-to-nofollow)
  h "7 the write layer with redirects mounted with the normal compose file (nofollow)"
  remount $C; moptions
  xs "docker exec pg_photoprism sh -c 'cd /photoprism/originals; ls -d 2022-archive 2023/06-renamed; ls 2022-archive; ls 2023/06-renamed; find . -type f 2>/dev/null | wc -l'"
  xs "docker ps --filter name=pg_photoprism\$ --format '{{.Status}}'"
  h "8 index in this state"
  idx; pp state $PHOTOS | diff "$SAVE/pp.b" - | cut -c1-200 | sed 's/^/  /'
  h "9 and with redirect_dir=on again, after another index"
  remount $ON; idx; pp state $PHOTOS | diff "$SAVE/pp.b" - | cut -c1-200 | sed 's/^/  /'; [ "${PIPESTATUS[1]}" = 0 ] && echo "  PhotoPrism state identical to step 4";;
restore)
  h "restore: write layers and app state from the copy, compose files as committed (nofollow)"
  $C down -t 30 >/dev/null 2>&1; docker volume rm pg-photoprism_view >/dev/null; $CI stop -t 30 >/dev/null 2>&1
  if grep -q 'volumes/pg-.*_view/_data' /proc/mounts; then echo "  view still mounted, stop"; exit 1; fi
  for a in immich photoprism; do sudo rm -rf "$V/$a" "$A/$a"; sudo cp -a "$SAVE/views/$a" "$V/$a"; sudo cp -a "$SAVE/apps/$a" "$A/$a"; done
  $CI up -d >/dev/null 2>&1; $C up -d >/dev/null 2>&1; wait_im; wait_pp; sleep 5; moptions
  state_all end
  for f in im pp uids layers master; do cmp "$SAVE/$f.start" "$SAVE/$f.end" && echo "  $f: identical to the start"; done
  cat "$SAVE/master.end" "$SAVE/layers.end" | sed 's/^/  /'
  xs "docker ps --format '{{.Names}} {{.Status}}' | grep '^pg_' | sed -E 's/Up [^(]*/Up /' | sort";;
esac
