#!/bin/bash
# Fetch a few public-domain portrait photos (NASA astronaut portraits on Wikimedia Commons)
# so that face detection and clustering have real faces to work on. Nothing private.
# The images are not committed; they land in $PGLAB/testdata-src/portraits.
set -euo pipefail
cd "$(dirname "$0")"; . ./lab.env
DST=$PGLAB/testdata-src/portraits; sudo mkdir -p "$DST"; sudo chown "$(id -u)" "$DST"
UA='photogrepo-lab-testdata/0.1 (generic test client)'
TITLES='File:Buzz Aldrin.jpg|File:Mae Carol Jemison.jpg|File:Sally Ride (1984).jpg|File:Neil Armstrong pose.jpg'
curl -fsS -A "$UA" --get https://commons.wikimedia.org/w/api.php \
  --data-urlencode action=query --data-urlencode "titles=$TITLES" --data-urlencode prop=imageinfo \
  --data-urlencode 'iiprop=url|extmetadata' --data-urlencode iiurlwidth=1280 --data-urlencode format=json |
python3 -I -c '
import json, sys
for p in json.load(sys.stdin)["query"]["pages"].values():
    ii = p["imageinfo"][0]; lic = ii["extmetadata"].get("LicenseShortName", {}).get("value", "")
    if lic.lower().startswith("public domain"):
        print(p["title"].split(":",1)[1].replace(" ", "_").replace("(","").replace(")",""), ii["thumburl"], ii["descriptionurl"], sep="\t")
' | while IFS=$'\t' read -r name url page; do
  [ -s "$DST/$name" ] || { curl -fsS -A "$UA" -o "$DST/$name" "$url"; sleep 1; }
  echo "$name  <-  $page  (public domain)"
done | tee "$DST/SOURCES.txt"
