#!/bin/bash
# rclone 4d: two assumptions of the safe write path. rw mount with --vfs-cache-mode off, no overlay on it.
#   sudo ./rclone_4d_checks.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"; D=$TREE/chk; rm -rf "$D"; mkdir -p "$D/a"; chown -R $SMB_USER: "$D"
h "1 does reading a file back through the mount really read the NAS? (written and closed through the mount, then changed on the NAS disk, same size and time)"
rcmount t-chk --allow-other --vfs-cache-mode off >/dev/null
python3 - "$MNT/t-chk/chk/a/f" "$D/a/f" <<'PY'
import os, sys
m, nas = sys.argv[1:]; good = os.urandom(3000000)
with open(m, "wb") as f: f.write(good); f.flush(); os.fsync(f.fileno())
print("  read back, untouched:            ", "equal" if open(m, "rb").read() == good else "DIFFERENT")
st = os.stat(nas)
with open(nas, "r+b") as f: f.seek(1500000); f.write(b"damaged")
os.utime(nas, ns=(st.st_atime_ns, st.st_mtime_ns))
print("  read back after damage on the NAS:", "NOT NOTICED" if open(m, "rb").read() == good else "difference noticed")
PY
rcumount t-chk
h "2 somebody else puts a file under the name the reconciler is about to use (rw mount listed the directory before)"
for o in "" "--dir-cache-time 0s" "--dir-cache-time 0s --attr-timeout 0s"; do
  rm -f "$D"/a/*; rcmount t-chk --allow-other --vfs-cache-mode off $o >/dev/null; ls "$MNT/t-chk/chk/a" >/dev/null; echo "  - ${o:-default --dir-cache-time 5m}"
  python3 - "$MNT/t-chk/chk/a" "$D/a" <<'PY'
import os, sys, time
m, nas = sys.argv[1:]
os.path.lexists(m + "/P.jpg"); open(nas + "/P.jpg", "w").write("photo of somebody else"); os.system("chown pglab: " + nas + "/P.jpg")
for wait in (0, 1.5):
    time.sleep(wait); print("      name taken? checked through the mount after %.1f s: %s" % (wait, "yes" if os.path.lexists(m + "/P.jpg") else "NO"))
open(m + "/tmp", "w").write("photo from the app")
try: os.rename(m + "/tmp", m + "/P.jpg"); r = "ok"
except OSError as e: r = e.strerror
print("      rename onto that name (what a missed check leads to): %s; on the NAS now: %r" % (r, open(nas + "/P.jpg").read()))
PY
  rcumount t-chk
done
rm -rf "$D"
