#!/bin/bash
# Remove the photos of interrupted p4c runs: in PhotoPrism (WebDAV), then what is left in the master.   sudo LOWER=... ./p4c_clean.sh
cd "$(dirname "$0")"; PW=$(python3 -B -c "import sys;sys.path.insert(0,'../block-d');import pp;print(pp.password())"); O=/srv/pglab/nas/nfs4-ext4/live-master/originals; [ "${LOWER:-}" = rclone ] && O=/srv/pglab/local/ext4/live-repo/originals
for d in $(cd $O && ls -d soak* 2>/dev/null); do curl -s -o /dev/null -u "admin:$PW" -X DELETE "http://127.0.0.1:2342/originals/$d/"; done; sleep 8; rm -rf $O/soak*; touch /srv/pglab/scratch/live-trigger.d/x; sleep 10; ls $O | tr '\n' ' '; echo
