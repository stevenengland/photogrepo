#!/usr/bin/env python3
"""T14: watch merged/2024, upper/2024 and lower/2024 at the same time; perform actions; print which watcher saw what."""
import os, sys, time
from inotify_simple import INotify, flags
C = sys.argv[1]
mask = (flags.CREATE | flags.DELETE | flags.MODIFY | flags.MOVED_FROM | flags.MOVED_TO |
        flags.ATTRIB | flags.CLOSE_WRITE | flags.DELETE_SELF)
ino = INotify()
wd = {}
for layer in ("merged", "upper", "lower"):
    wd[ino.add_watch(os.path.join(C, layer, "2024"), mask)] = layer
def drain(label):
    time.sleep(0.3)
    evs = ino.read(timeout=300)
    print("ACTION: %s" % label)
    if not evs: print("    (no events on any watcher)")
    for e in evs:
        print("    [%-6s] %-28s %s" % (wd.get(e.wd, "?"), "|".join(f.name for f in flags.from_mask(e.mask)), e.name))
m = os.path.join(C, "merged", "2024"); u = os.path.join(C, "upper", "2024"); l = os.path.join(C, "lower", "2024")
open(os.path.join(m, "via_merged_new.jpg"), "w").write("x"); drain("create new file THROUGH MERGED")
open(os.path.join(m, "IMG_1.jpg"), "ab").write(b"edit"); drain("append to lower file THROUGH MERGED (copy-up)")
os.chmod(os.path.join(m, "IMG_2.jpg"), 0o600); drain("chmod lower file THROUGH MERGED (copy-up)")
os.rename(os.path.join(m, "IMG_3.jpg"), os.path.join(m, "IMG_3_renamed.jpg")); drain("rename lower file THROUGH MERGED")
os.unlink(os.path.join(m, "IMG_2.jpg.xmp")); drain("delete lower file THROUGH MERGED (whiteout)")
open(os.path.join(u, "direct_in_upper.jpg"), "w").write("x"); drain("create file DIRECTLY IN UPPER")
open(os.path.join(l, "direct_in_lower.jpg"), "w").write("x"); drain("create file DIRECTLY IN LOWER")
