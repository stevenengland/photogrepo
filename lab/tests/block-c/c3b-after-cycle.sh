#!/bin/bash
# Block C, step 3b: after the cycle - exclusion pattern for ingested app uploads, rescan, state diff.
. "$(dirname "$0")/common.sh"
LIB=$(cat "$PGLAB/scratch/immich-lib.id")
WATCH="IMG_0010.jpg IMG_0020.jpg IMG_0030.jpg IMG_0031.jpg IMG_0040.jpg IMG_0050.jpg IMG_0080.jpg PORTRAIT_01_1.jpg IMG_0001.jpg IMG_0002.jpg NEW_0001.jpg"
h "5 exclude the ingested app uploads from the external library, then rescan"
xs "python3 ./immich.py call PATCH /libraries/$LIB '{\"exclusionPatterns\":[\"**/eingang/immich/**\"]}' | grep -A2 -E 'HTTP|exclusionPatterns' | grep -v ownerId"
x im call POST "/libraries/$LIB/scan"
x im wait 1800
h "6 Immich state after the cycle and rescan, compared with before (< before, > after)"
grep -v -e '^\$' -e 'rc=' "$PGLAB/scratch/immich-state.before" | sed 's/^  //' > "$PGLAB/scratch/immich-state.b"
python3 state.py $WATCH > "$PGLAB/scratch/immich-state.after"
xs "diff $PGLAB/scratch/immich-state.b $PGLAB/scratch/immich-state.after"
xs "python3 ./immich.py call GET /libraries/$LIB/statistics | grep -E 'photos|videos|total'"
xs "docker exec pg_immich_server sh -c 'ls /mnt/view | tr \"\\n\" \" \"; ls /mnt/view/2026/01 | wc -l; ls /mnt/view/eingang/immich/*/*/* | wc -l'"
h "7 write layer after the rescan"
rm -f "$SNAP"; upper
