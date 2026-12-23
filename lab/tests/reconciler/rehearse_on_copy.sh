#!/bin/bash
# Rehearsal: settle the open conflicts of the lab on COPIES of the master and the write layers, once with
# keep, once with delete. The originals are only read. PATHX: the conflict to settle.
set -u
cd "$(dirname "$0")"; . ../../setup/lab.env; . ../lib/evidence.sh
PATHX=${PATHX:-2023/07/IMG_0140.jpg}
SRC_M=$NASDISK/ext4/master; SRC_V=$LOCAL/ext4/views; SRC_L=$PGLAB/apps/immich/library/upload
T=$(sudo mktemp -d -p /var/tmp pg-rehearsal-XXXX); sudo chmod 755 "$T"; trap 'sudo umount "$T/view" 2>/dev/null; sudo rm -rf "$T"' EXIT
sudo mkdir "$T/view"
digest() { sudo python3 - "$@" <<'PY'
import hashlib, os, sys
h = hashlib.sha256()
for root in sys.argv[1:]:
    for d, dirs, files in sorted(os.walk(root)):
        for p in [d] + [os.path.join(d, f) for f in sorted(files)]:
            st = os.lstat(p); xa = {n: os.getxattr(p, n) for n in sorted(os.listxattr(p, follow_symlinks=False)) if ".overlay." in n and not n.endswith(("origin", "impure"))}
            h.update(repr((os.path.relpath(p, root), st.st_mode, st.st_rdev, xa)).encode())
            if os.path.isfile(p): h.update(open(p, "rb").read())
print(h.hexdigest()[:16])
PY
}
rec() { local c=$1; shift; sudo python3 -B ../../reconciler/reconcile.py "$c" --repo "$T/$W/master" --upper immich="$T/$W/immich/upper" --upper photoprism="$T/$W/photoprism/upper" --landing immich="$T/$W/landing" "$@" 2>&1 | sed "s#$T#<copy>#g; s/^/  /"; }
view() { sudo mount -t overlay overlay -o "lowerdir=$T/$W/master/originals,upperdir=$T/$W/$1/upper,workdir=$T/$W/$1/work,xino=off,index=off,metacopy=off,redirect_dir=nofollow" "$T/view"; (cd "$T/view"; sudo find . -type f | sed 's#^\./##' | sort) > "/tmp/pg-got.$$"; [ -e "$T/view/$PATHX" ] && s="$(sudo sha256sum "$T/view/$PATHX" | cut -c1-16)" || s=absent; sudo umount "$T/view"
  sudo python3 -B ../../reconciler/reconcile.py expect --repo "$T/$W/master" --upper "$1=$T/$W/$1/upper" | sort > "/tmp/pg-want.$$"
  sort -c "/tmp/pg-got.$$" 2>/dev/null; cmp -s <(sort "/tmp/pg-got.$$") "/tmp/pg-want.$$" && r="as expected" || r="DIFFERS"; echo "  view of $1: $(wc -l < "/tmp/pg-got.$$") files, $r; $PATHX: $s"; rm -f "/tmp/pg-got.$$" "/tmp/pg-want.$$"; }
content() { sudo find "$T/$W/master" "$T/$W/immich/upper" "$T/$W/photoprism/upper" -path '*/state' -prune -o -type f -print0 | sudo xargs -0 sha256sum | cut -d' ' -f1 | sort -u; }

echo "source digest before: $(digest "$SRC_M" "$SRC_V/immich/upper" "$SRC_V/photoprism/upper")"
for take in keep delete; do
  W=$take; sudo mkdir -p "$T/$W"/{immich,photoprism}/work
  sudo cp -a "$SRC_M" "$T/$W/master"; sudo cp -a "$SRC_L" "$T/$W/landing"
  for a in immich photoprism; do sudo cp -a "$SRC_V/$a/upper" "$T/$W/$a/upper"; done
  h "$take: the copy (same digest as the source: whiteouts and markers came along)"
  echo "  copy digest: $(digest "$T/$W/master" "$T/$W/immich/upper" "$T/$W/photoprism/upper")"
  sudo find "$T/$W/immich/upper" "$T/$W/photoprism/upper" ! -type d -printf '  %y %P\n'
  before=$(content)
  h "$take: list"; rec conflicts
  h "$take: a cycle without a decision"; rec apply | grep -E '"(applied|blocked)"|conflict'; view immich; view photoprism
  S=$(rec conflicts | sed -n "s#^  $PATHX .*\[state \(.*\)\]#\1#p")
  h "$take: decide and apply"; rec decide --path "$PATHX" --state "$S" --take "$take"
  N=$(sudo wc -l < "$T/$W/master/state/journal.jsonl")
  rec apply | sed -n '/"result"/,$p'; view immich; view photoprism
  sudo tail -n +$((N+1)) "$T/$W/master/state/journal.jsonl" | sed 's/^/  journal: /'
  sudo find "$T/$W/master" -name 'IMG_0140*' -printf '  %P  %s bytes\n' -o -path "*derived*" -type f -printf '  %P  %s bytes\n'
  lost=$(comm -23 <(echo "$before") <(content) | wc -l); echo "  contents (sha256) that no longer exist anywhere: $lost"
  h "$take: list afterwards"; rec conflicts
done
echo; echo "source digest after:  $(digest "$SRC_M" "$SRC_V/immich/upper" "$SRC_V/photoprism/upper")"
