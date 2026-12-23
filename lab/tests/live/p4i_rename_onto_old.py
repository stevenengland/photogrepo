#!/usr/bin/env python3
"""The master renames B to a name that is free, or to one that a deleted photo A had before. Does PhotoPrism keep B's uid and state?   (daemon.py stopped)"""
from p3_live import *
def scan(cl=False): im_scan(); im_wait(); pp_index(cleanup=cl)
for lab, a, b, cl in (("name of a deleted photo, index without cleanup", "2025/06/WW_5.jpg", "2025/06/WW_6.jpg", False), ("name of a deleted photo, index with cleanup", "2025/06/WW_7.jpg", "2025/06/WW_8.jpg", True)):
    u = re.search(r"uid=(\S+)", pp_state(b)).group(1); pp.call("PUT", "/api/v1/photos/" + u, dict(Caption="state of B", CaptionSrc="manual")); pp.call("POST", "/api/v1/photos/%s/like" % u)
    print("## %s\n  A %s\n  B %s" % (lab, pp_state(a), pp_state(b))); os.unlink(O + a); refresh(L()); scan(cl); os.rename(O + b, O + a); refresh(L()); scan(cl); print("  B at A's name: %s" % pp_state(a), flush=True)
