#!/bin/bash
# cycle.sh with a stub `docker`: checks what cycle.sh passes on (ON_CONFLICT, watch, held directories,
# conflicts/decide) without touching the real apps. Everything lives in a throwaway directory.
set -u
cd "$(dirname "$0")"; LAB=$(cd ../.. && pwd)
T=$(sudo mktemp -d -p /var/tmp pg-cycle-XXXX); sudo chown "$(id -u)" "$T"; chmod 755 "$T"
trap 'sudo umount "$T/view" 2>/dev/null; sudo rm -rf "$T"' EXIT
mkdir -p "$T"/lab/{setup,reconciler,apps} "$T"/pg/scratch "$T"/bin "$T"/view
cp "$LAB/setup/lab.env" "$T/lab/setup/"; cp "$LAB"/reconciler/*.{py,sh} "$T/lab/reconciler/"
export PGLAB=$T/pg REPO_RW=$T/pg/master CACHE_SYNC=none RESCAN=0 T
V=$PGLAB/local/ext4/views
cat > "$T/bin/docker" <<'STUB'
#!/bin/bash
V=$PGLAB/local/ext4/views
case "$1 ${2:-}" in
  "compose "*) exit 0;;
  "volume inspect") echo overlay;;
  "run --rm") a=${4#pg-}; a=${a%%_view*}
    sudo mount -t overlay overlay -o "lowerdir=$REPO_RW/originals,upperdir=$V/$a/upper,workdir=$V/$a/work,xino=off,index=off,metacopy=off,redirect_dir=nofollow" "$T/view" || exit 1
    (cd "$T/view" && find . -type f | sed 's#^\./##' | sort); sudo umount "$T/view";;
esac
STUB
chmod +x "$T/bin/docker"; export PATH=$T/bin:$PATH
act() { sudo mount -t overlay overlay -o "lowerdir=$REPO_RW/originals,upperdir=$V/$1/upper,workdir=$V/$1/work,xino=off,index=off,metacopy=off,redirect_dir=${REDIR:-nofollow}" "$T/view"; (cd "$T/view" && sudo bash -c "$2"); sudo umount "$T/view"; }
fresh() { sudo rm -rf "$PGLAB"; mkdir -p "$REPO_RW/originals/d" "$PGLAB/scratch"; for a in "$@"; do mkdir -p "$V/$a/upper" "$V/$a/work"; done; for i in 1 2; do echo $i > "$REPO_RW/originals/d/$i.jpg"; done; }
run() { echo "\$ ${ENVS:-} cycle.sh $*"; env ${ENVS:-} bash "$T/lab/reconciler/cycle.sh" "$@" 2>&1 | sed "s#$T#<tmp>#g; s/^/  /"; }

echo "### re-created directory with an open conflict: the cycle must not end in ABORT"
fresh appa appb; act appa "rm -r d; mkdir d; echo n > d/new.jpg"; act appb "echo changed > d/1.jpg"
run appa appb
echo "### ON_CONFLICT is passed through"
ENVS=ON_CONFLICT=keep run appa appb
echo "### threshold with a policy, re-created directory"
fresh appa appb; act appa "rm -r d; mkdir d; echo n > d/new.jpg"; act appb "echo changed > d/1.jpg"
ENVS="ON_CONFLICT=delete MAX_DELETES=1" run appa appb
echo "### a write layer with a redirect (made under redirect_dir=on): refused, apps stay stopped"
fresh appa appb; REDIR=on act appa "mv d d-new"; act appb "rm d/1.jpg"
run appa appb
echo "### conflicts and decide with the default app list"
fresh immich photoprism; mkdir -p "$PGLAB/apps/immich/library/upload"; for a in immich photoprism; do mkdir -p "$T/lab/apps/$a"; touch "$T/lab/apps/$a/.env"; done
act immich "rm d/1.jpg"; act photoprism "echo changed > d/1.jpg"
run conflicts
S=$(bash "$T/lab/reconciler/cycle.sh" conflicts | sed -n 's/.*\[state \(.*\)\]/\1/p')
run decide d/1.jpg "$S" keep; run conflicts; run decide d/1.jpg - clear; run decide d/1.jpg 000000000000 delete
