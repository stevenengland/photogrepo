#!/bin/bash
# classifier scenarios
. /home/claude/photogrepo-lab/overlay/tools/lib.sh
r() { echo "\$ $*"; eval "$*" 2>&1; }
show() { python3 $LAB/classify_upper.py --lower $1 --upper $2 --short-hashes | python3 -c "
import json,sys
d=json.load(sys.stdin)
for k in ('overlay_xattr_namespaces_seen','whiteout_representations_seen','warnings','summary'): print(k+':', json.dumps(d[k]))
for c in d['changes']: print('  '+json.dumps(c))"; }
mixed() { new_case mixed; mkdir -p $C/lower/2022/album; for f in p1 p2 p3; do head -c 2048 /dev/urandom > $C/lower/2022/album/$f.jpg; done; manifest $C/lower > $C/lower.before; ovm $1; cd $C/merged
  rm 2024/IMG_1.jpg                                   # delete
  echo EDIT >> 2024/IMG_2.jpg                          # modified
  chmod 600 2024/IMG_3.jpg                             # metadata only
  python3 -c "import os; os.setxattr('2023/old.jpg','user.rating',b'5')"   # metadata only (xattr)
  python3 -c "open('2024/IMG_2.jpg.xmp','r+b').close()"   # O_RDWR without write
  echo '<xmp/>' > 2024/IMG_3.jpg.xmp                   # new sidecar
  mkdir 2025 && head -c 1000 /dev/urandom > 2025/upload.jpg   # new dir + new file
  mv 2024/trip/a.jpg 2023/a_moved.jpg                  # file rename across dirs
  mv 2022/album/p1.jpg 2023/p1_rescued.jpg; rm -r 2022/album   # move one file out, then delete the dir
  mv 2024/trip 2024/trip_2024 2>/dev/null              # dir rename (EXDEV -> mv copies, unless redirect_dir=on)
  cd /; ovu
}
all() {
  echo "### scenario 1: mixed app activity, default mount options"; mixed; r "python3 $T/dumpupper.py $C/upper"; show $C/lower $C/upper; lower_check
  echo; echo "### scenario 2: same activity with -o redirect_dir=on"; mixed redirect_dir=on; r "python3 $T/dumpupper.py $C/upper | grep -i 'trip\|redirect'"; show $C/lower $C/upper
  echo; echo "### scenario 3: T15(B) upper written inside a user namespace with -o userxattr (user.overlay.* xattrs)"; show $LAB/lab/t15b/lower $LAB/lab/t15b/upper
  echo; echo "### scenario 4: T15(G) layer using xattr whiteouts (regular 0-byte file + overlay.whiteout)"; show $LAB/lab/t15g/lower $LAB/lab/t15g/mid
  echo; echo "### scenario 5: T12(b) stale whiteout (lower file already removed)"; C=$LAB/lab/t12s; rm -rf $C; mkdir -p $C; cp -a $LAB/lab/t12b/lower $LAB/lab/t12b/upper $C/; rm $C/lower/2024/IMG_1.jpg; show $C/lower $C/upper
  echo; echo "### scenario 6: T3 metacopy=on upper (metadata-only copy-up of the 50 MB file)"; show $LAB/lab/t3/lower $LAB/lab/t3/upper
  echo; echo "### scenario 7: T8 delete + recreate (file and directory)"; show $LAB/lab/t8/lower $LAB/lab/t8/upper
  echo; echo "### scenario 8: classifier run as unprivileged user on a default (trusted.*) upper"; chmod -R o+rX $LAB/lab/t8; setpriv --reuid=65534 --regid=65534 --clear-groups python3 $LAB/classify_upper.py --lower $LAB/lab/t8/lower --upper $LAB/lab/t8/upper --short-hashes | python3 -c "
import json,sys
d=json.load(sys.stdin); print('warnings:', d['warnings']); print('summary:', d['summary'])"
}
"$@"
