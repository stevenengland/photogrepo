#!/bin/bash
# rclone 3d: an existing file is replaced on the NAS (temp name + rename) and nobody has told rclone yet.
# What does a reader get: the old file, the new file, an error, or a piece? No overlay, no refresh.
#   sudo ./rclone_3d_cutoff.sh
set -u; . "$(dirname "$0")/rclone_lib.sh"; D=$TREE/cut; rm -rf "$D" "$W"; mkdir -p "$D" "$W"
python3 -u - "$D" "$MNT" "$TREE" "$CONF" "$W" <<'PY'
import hashlib, os, subprocess, sys, time
D, MNT, TREE, CONF, W = sys.argv[1:]
K = 1000; SIZES = {"small": 5 * K, "photo": 3000 * K}
NEWSZ = {"grows": lambda n: n * 2 + 7, "one byte more": lambda n: n + 1, "same size": lambda n: n, "shrinks": lambda n: n // 2}
MODES = {"cache mode off": [], "cache mode full, file read before": ["--vfs-cache-mode", "full"], "cache mode full, file not read before": ["--vfs-cache-mode", "full"], "cache mode off, --direct-io": ["--direct-io"]}
def body(tag, n): return ((tag + ".") * (n // len(tag) + 1)).encode()[:n - 4] + b"END\n"
def classify(p, old, new):
    t = W + "/out"; pr = subprocess.Popen(["cat", p], stdout=open(t, "wb"), stderr=open(t + "e", "wb"))
    try: pr.wait(6)
    except subprocess.TimeoutExpired: return "HANGS (no answer within 6 s; reader state %s)" % open("/proc/%d/stat" % pr.pid).read().split(") ")[1][0]
    b = open(t, "rb").read()
    if pr.returncode: return "error: " + open(t + "e").read().strip().split(": ")[-1] + (" after %d bytes" % len(b) if b else "")
    if b == old: return "old file, complete"
    if b == new: return "NEW file, complete"
    if new.startswith(b): return "PIECE of the new file (%d of %d bytes), no error" % (len(b), len(new))
    return "MIX, %d bytes, no error" % len(b)
for i, (mode, o) in enumerate(MODES.items()):
    m = "%s/t-cut%d" % (MNT, i); os.makedirs(m, exist_ok=True); cases = [(s, k) for s in SIZES for k in NEWSZ]; old = {}; new = {}; path = {}
    for s, k in cases:
        n = "%d-%s-%s" % (i, s, k.replace(" ", "_")); old[s, k] = body("old", SIZES[s]); new[s, k] = body("new", NEWSZ[k](SIZES[s])); open(D + "/" + n, "wb").write(old[s, k]); path[s, k] = n; os.utime(D + "/" + n, (1.7e9, 1.7e9))
    subprocess.run(["rclone", "mount", "pgnas:" + TREE, m, "--config", CONF, "--allow-other", "--read-only", "--dir-cache-time", "87600h", "--cache-dir", W + "/c%d" % i, *o, "--daemon"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    os.listdir(m + "/cut")
    for c in cases:
        os.stat(m + "/cut/" + path[c])
        if "not read" not in mode: assert classify(m + "/cut/" + path[c], old[c], new[c]) == "old file, complete"
    for c in cases: p = D + "/" + path[c]; open(p + ".tmp", "wb").write(new[c]); os.rename(p + ".tmp", p)
    time.sleep(2); print("\n--- " + mode)
    for c in cases: print("  %-6s %-14s %s" % (*c, classify(m + "/cut/" + path[c], old[c], new[c])))
    subprocess.run(["pkill", "-9", "-f", "rclone mount pgnas:%s %s " % (TREE, m)]); time.sleep(.5); subprocess.run(["umount", "-l", m]); os.rmdir(m)
PY
rm -rf "$D" "$W"
