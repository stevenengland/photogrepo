#!/bin/bash
# Block D, step 1: PhotoPrism indexes the view (incl. face detection). Does the write layer grow?
. "$(dirname "$0")/common.sh"
h "state before"
orig_sum > "$PGLAB/scratch/originals.sum"; echo "  master originals digest: $(cat "$PGLAB/scratch/originals.sum")  files: $(sudo find "$MASTER_DISK/originals" -type f | wc -l)"
rm -f "$SNAP"; upper
xs "docker exec pg_photoprism sh -c 'id -u; grep \" /photoprism/originals \" /proc/mounts | cut -c1-110; photoprism show config 2>/dev/null | grep -E \"^\\| *(read-only|sidecar-path|sidecar-yaml|backup-albums|disable-webdav|auto-index|auto-import|disable-exiftool|disable-backups) \" | tr -s \" \"'"
xs "docker inspect pg_photoprism --format 'privileged={{.HostConfig.Privileged}} capadd={{.HostConfig.CapAdd}} securityopt={{.HostConfig.SecurityOpt}}'"
h "index everything (CLI, same as Library > Index in the UI), then faces"
t0=$(date +%s)
xs "docker exec pg_photoprism photoprism index 2>&1 | grep -E 'level=(warn|error)|indexed|index: ' | sed 's/time=\"[^\"]*\" //' | sort | uniq -c | sort -rn | head -8"
xs "docker exec pg_photoprism photoprism faces index 2>&1 | tail -3 | sed 's/time=\"[^\"]*\" //'"
echo "  index + faces took $(( $(date +%s) - t0 )) s"
x pp state
h "write layer and master after indexing, thumbnails, face detection"
upper
orig_check
xs "sudo find $STORAGE -type f | sed 's#$STORAGE/##; s#/.*##' | sort | uniq -c; sudo du -sh $STORAGE | cut -f1"
xs "sudo find $STORAGE/sidecar -type f | sed 's/.*\.//' | sort | uniq -c"
