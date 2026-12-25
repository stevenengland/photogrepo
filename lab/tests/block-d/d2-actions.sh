#!/bin/bash
# Block D, step 2: user actions in PhotoPrism. After each action: what is in the write layer?
. "$(dirname "$0")/common.sh"
PW=$(sed -n 's/^PP_ADMIN_PASSWORD=//p' ../../apps/photoprism/.env)
dav() { curl -sS -o /dev/null -w 'HTTP %{http_code}\n' -u "admin:$PW" "$@"; }
upper >/dev/null
st() { sudo find "$STORAGE" -type f -newer "$PGLAB/scratch/pp-mark" ! -path '*/cache/*' 2>/dev/null | sed "s#$STORAGE/##" | sort | head -${1:-6} | sed 's/^/  storage: /'; sudo touch "$PGLAB/scratch/pp-mark"; }
sudo touch "$PGLAB/scratch/pp-mark"

h "A1 archive a photo (the UI's first step of deleting)"
U=$(pp uid IMG_0110.jpg); x pp call POST /api/v1/batch/photos/archive "{\"photos\":[\"$U\"]}"; upper
h "A2 delete it permanently"
x pp call POST /api/v1/batch/photos/delete "{\"photos\":[\"$U\"]}"; sleep 2; upper; st
h "A3 archive + delete a photo that has an XMP sidecar in the master (stacked files)"
U=$(pp uid IMG_0120.jpg); pp call POST /api/v1/batch/photos/archive "{\"photos\":[\"$U\"]}" >/dev/null; x pp call POST /api/v1/batch/photos/delete "{\"photos\":[\"$U\"]}"; sleep 2; upper
h "A4 archive + delete a video"
U=$(pp uid VID_0160.mp4); pp call POST /api/v1/batch/photos/archive "{\"photos\":[\"$U\"]}" >/dev/null; x pp call POST /api/v1/batch/photos/delete "{\"photos\":[\"$U\"]}"; sleep 2; upper; st

h "B1 edit title, caption, date and favourite"
U=$(pp uid IMG_0130.jpg); x pp call PUT "/api/v1/photos/$U" '{"Title":"Edited in PhotoPrism","TitleSrc":"manual","Caption":"lab caption","CaptionSrc":"manual","TakenAtLocal":"2021-06-06T10:00:00Z","TakenSrc":"manual","Favorite":true}'
sleep 2; upper; st
h "B2 add a label, create an album with three photos"
x pp call POST "/api/v1/photos/$U/label" '{"Name":"lab-label","Priority":10}'
U2=$(pp uid IMG_0131.jpg); U3=$(pp uid IMG_0132.jpg)
ALB=$(python3 -c "import pp; s,r=pp.call('POST','/api/v1/albums',{'Title':'Lab album PP'}); print(r['UID'])")
x pp call POST "/api/v1/albums/$ALB/photos" "{\"photos\":[\"$U\",\"$U2\",\"$U3\"]}"
sleep 2; upper; st
h "B3 name a face cluster (creates a person)"
python3 - <<'PY'
import pp
s, faces = pp.call("GET", "/api/v1/faces?count=100&markers=true&unknown=true")
f = faces[0]
s, r = pp.call("PUT", "/api/v1/markers/" + f["MarkerUID"], {"SubjSrc": "manual", "Name": "Lab Person One"})
print("  named marker %s of face %s: HTTP %d, subject=%s" % (f["MarkerUID"], f["ID"][:8], s, r.get("SubjUID") if isinstance(r, dict) else r))
PY
sleep 3; upper

h "C1 web upload (two photos)"
python3 -I ../../setup/30-testdata.py "$PGLAB/scratch/ppupl" --count 6 --seed 55 >/dev/null
F=($(find "$PGLAB/scratch/ppupl" -name '*.jpg' | sort)); for i in 0 1 2 3 4 5; do mv "${F[$i]}" "$PGLAB/scratch/ppupl/PPNEW_$i.jpg"; done
x pp upload "$PGLAB/scratch/ppupl/PPNEW_0.jpg" "$PGLAB/scratch/ppupl/PPNEW_1.jpg"; sleep 3; upper
h "C2 WebDAV: PUT a new file, then MOVE (rename) it, then MOVE a whole master directory"
xs "curl -sS -o /dev/null -w 'MKCOL HTTP %{http_code}\n' -u admin:\$PW -X MKCOL http://127.0.0.1:2342/originals/dav-in/" ; export PW
x dav -T "$PGLAB/scratch/ppupl/PPNEW_2.jpg" http://127.0.0.1:2342/originals/dav-in/PPNEW_2.jpg
x dav -X MOVE -H 'Destination: http://127.0.0.1:2342/originals/dav-in/PPNEW_2_renamed.jpg' http://127.0.0.1:2342/originals/dav-in/PPNEW_2.jpg
x dav -X MOVE -H 'Destination: http://127.0.0.1:2342/originals/2023/05-renamed' http://127.0.0.1:2342/originals/2023/05
xs "docker exec pg_photoprism sh -c 'ls /photoprism/originals/2023 | tr \"\\n\" \" \"'; docker logs --since 20s pg_photoprism 2>&1 | grep -iE 'webdav|cross-device|rename' | tail -3 | sed 's/time=\"[^\"]*\" //' | cut -c1-200"
x dav -X MOVE -H 'Destination: http://127.0.0.1:2342/originals/2023/IMG_0101_moved.jpg' http://127.0.0.1:2342/originals/2023/01/IMG_0101.jpg
x dav -X DELETE http://127.0.0.1:2342/originals/2023/02/IMG_0105.jpg
sleep 8; upper
h "C3 import: three files in the import folder, imported with 'move'"
xs "sudo cp $PGLAB/scratch/ppupl/PPNEW_3.jpg $PGLAB/scratch/ppupl/PPNEW_4.jpg $PGLAB/scratch/ppupl/PPNEW_5.jpg $PGLAB/apps/photoprism/import/"
xs "docker exec pg_photoprism photoprism import 2>&1 | grep -E 'level=(warn|error)|imported|import: ' | sed 's/time=\"[^\"]*\" //' | tail -5 | cut -c1-200; sudo ls $PGLAB/apps/photoprism/import | wc -l"
upper

h "after all actions"
orig_check
x pp state IMG_0110.jpg IMG_0130.jpg IMG_0101.jpg
xs "sudo python3 ../../reconciler/reconcile.py plan --repo $NAS/nfs4-ext4/master --upper photoprism=$UPPER | cut -c1-150"
