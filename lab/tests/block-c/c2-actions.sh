#!/bin/bash
# Block C, step 2: user actions in Immich. After each action: what is in the write layer?
. "$(dirname "$0")/common.sh"
LIB=$(cat "$PGLAB/scratch/immich-lib.id")
aid() { python3 -c "import immich,sys; r=immich.find(sys.argv[1]); print(r[0]['id'] if r else '')" "$1"; }
ainfo() { python3 -c "
import immich,sys,json
s,a=immich.call('GET','/assets/'+sys.argv[1])
e=a.get('exifInfo') or {}
print('  asset', a.get('originalPath'), '| trashed=%s offline=%s favorite=%s visibility=%s' % (a.get('isTrashed'),a.get('isOffline'),a.get('isFavorite'),a.get('visibility')))
print('  description=%r rating=%s dateTimeOriginal=%s lat=%s tags=%s people=%s edited=%s' % (e.get('description'),e.get('rating'),e.get('dateTimeOriginal'),e.get('latitude'),[t['name'] for t in a.get('tags') or []],len(a.get('people') or []),a.get('isEdited')))
" "$1"; }
upper >/dev/null   # baseline snapshot

h "A1 move a photo to the Immich trash (the delete button)"
A=$(aid IMG_0010.jpg); x im call DELETE /assets "{\"ids\":[\"$A\"]}"; im wait 120 >/dev/null; ainfo "$A"; upper
h "A2 empty the trash"
x im call POST /trash/empty; im wait 120 >/dev/null; sleep 3
xs "python3 ./immich.py find IMG_0010.jpg | sed 's/^/found: /'; docker exec pg_immich_server ls -la /mnt/view/2022/02/ | grep -c IMG_0010"
upper
h "A3 delete permanently in one step (force), a photo that has a pre-existing sidecar"
A=$(aid IMG_0040.jpg); x im call DELETE /assets "{\"ids\":[\"$A\"],\"force\":true}"; im wait 120 >/dev/null; sleep 3; upper
h "A4 delete a video permanently"
A=$(aid VID_0080.mp4); x im call DELETE /assets "{\"ids\":[\"$A\"],\"force\":true}"; im wait 120 >/dev/null; sleep 3; upper

h "B1 edit description and rating of a photo without sidecar"
A=$(aid IMG_0020.jpg); x im call PATCH "/assets/$A" '{"description":"edited in Immich","rating":4}'; im wait 120 >/dev/null; sleep 2; ainfo "$A"; upper
xs "sudo cat $UPPER/2022/03/IMG_0020.jpg.xmp 2>/dev/null | head -30"
h "B2 change date and location"
x im call PATCH "/assets/$A" '{"dateTimeOriginal":"2021-05-05T10:00:00.000Z","latitude":48.137,"longitude":11.575}'; im wait 120 >/dev/null; sleep 2; upper
h "B3 add a tag"
T=$(im call PUT /tags '{"tags":["lab/holiday"]}' | tail -n +2 | jqr 'print(d[0]["id"])')
x im call PUT /tags/assets "{\"assetIds\":[\"$A\"],\"tagIds\":[\"$T\"]}"; im wait 120 >/dev/null; sleep 2; ainfo "$A"; upper
h "B4 edit the description of a photo that HAS a sidecar in the master"
A2=$(aid IMG_0080.jpg); x im call PATCH "/assets/$A2" '{"description":"overwrites the old sidecar"}'; im wait 120 >/dev/null; sleep 2; upper
xs "sudo diff <(sudo cat $MASTER_DISK/2022/11/IMG_0080.jpg.xmp) <(sudo cat $UPPER/2022/11/IMG_0080.jpg.xmp) | cut -c1-200 | head -8"
h "B5 favourite, archive, album (database only?)"
A3=$(aid IMG_0030.jpg); A4=$(aid IMG_0031.jpg)
x im call PATCH "/assets/$A3" '{"isFavorite":true}'
x im call PATCH "/assets/$A4" '{"visibility":"archive"}'
ALB=$(im call POST /albums "{\"albumName\":\"Lab album\",\"assetIds\":[\"$A3\",\"$A4\",\"$A\"]}" | tail -n +2 | jqr 'print(d["id"])'); echo "$ALB" > "$PGLAB/scratch/immich-album.id"; echo "  album $ALB"
im wait 120 >/dev/null; upper

h "C1 non-destructive edit: crop + rotate"
A5=$(aid IMG_0050.jpg); x im call PUT "/assets/$A5/edits" '{"edits":[{"action":"crop","parameters":{"x":100,"y":100,"width":800,"height":600}},{"action":"rotate","parameters":{"angle":90}}]}'
im wait 300 >/dev/null; sleep 2; ainfo "$A5"; upper
xs "sudo find /srv/pglab/apps/immich/library -newer $SNAP -type f | sed 's#/srv/pglab/apps/immich/library/##' | head -8"

h "D1 upload through the API (what the mobile app and the web upload do)"
python3 -I ../../setup/30-testdata.py "$PGLAB/scratch/upl" --count 2 --seed 77 >/dev/null
F1=$(find "$PGLAB/scratch/upl" -name 'IMG_0001.jpg'); F2=$(find "$PGLAB/scratch/upl" -name 'IMG_0002.jpg')
x im upload "$F1"; im wait 300 >/dev/null
h "D2 upload through a public shared link with allowUpload"
KEY=$(im call POST /shared-links "{\"type\":\"ALBUM\",\"albumId\":\"$ALB\",\"allowUpload\":true}" | tail -n +2 | jqr 'print(d["key"])')
export KEY   # passed by environment so that the key does not end up in the log
xs "python3 ./immich.py upload '$F2' \"\$KEY\" | cut -c1-120"; im wait 300 >/dev/null; sleep 2
upper
xs "sudo find /srv/pglab/apps/immich/library/upload /srv/pglab/apps/immich/library/library -type f 2>/dev/null | sed 's#/srv/pglab/apps/immich/library/##; s#/[0-9a-f-]\{36\}/#/<user-id>/#'"

h "master after all actions"
master_check
h "classifier on the write layer"
xs "sudo python3 ../../cloud-lab-2026-12-23/overlay/classify_upper.py --lower $NAS/nfs4ro-ext4/master --upper $UPPER --short-hashes | python3 -c \"import json,sys; d=json.load(sys.stdin); print(json.dumps(d['summary'])); [print(' ', c['type'], c['path'], c.get('changed','')) for c in d['changes']]; print(' warnings:', d['warnings'])\""
