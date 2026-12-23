#!/usr/bin/env python3
"""List an overlay upper layer for evidence: one line per entry.

    upper_ls.py <upper-dir> [--since <snapshot-file>] [--save <snapshot-file>]

Kinds: WHITEOUT (char device 0:0 or xattr whiteout), OPAQUE-DIR, DIR, FILE (+ "copy-up" when it
carries an overlay origin xattr), SYMLINK, OTHER. With --since only entries that are new or
changed against the saved snapshot are printed (and entries that disappeared, as GONE).
Run as root to see trusted.overlay.* xattrs.
"""
import json, os, stat, sys

NS = ("trusted.overlay.", "user.overlay.")


def scan(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for n in sorted(dirs + files):
            p = os.path.join(d, n); rel = os.path.relpath(p, root)
            st = os.lstat(p)
            try:
                xa = {x: os.getxattr(p, x, follow_symlinks=False) for x in os.listxattr(p, follow_symlinks=False)}
            except OSError:
                xa = {}
            ov = {k[len(ns):]: v for k, v in xa.items() for ns in NS if k.startswith(ns)}
            if stat.S_ISCHR(st.st_mode) and st.st_rdev == 0:
                kind = "WHITEOUT"
            elif stat.S_ISREG(st.st_mode) and st.st_size == 0 and "whiteout" in ov:
                kind = "WHITEOUT(xattr)"
            elif stat.S_ISDIR(st.st_mode):
                kind = "OPAQUE-DIR" if ov.get("opaque") == b"y" else "DIR"
            elif stat.S_ISREG(st.st_mode):
                kind = "FILE copy-up" if "origin" in ov else "FILE"
            elif stat.S_ISLNK(st.st_mode):
                kind = "SYMLINK"
            else:
                kind = "OTHER"
            size = st.st_size if stat.S_ISREG(st.st_mode) else 0
            out[rel] = [kind, size, st.st_mtime_ns if not stat.S_ISDIR(st.st_mode) else 0, "%d:%d" % (st.st_uid, st.st_gid), oct(stat.S_IMODE(st.st_mode))]
    return out


def main():
    a = sys.argv[1:]
    root = a[0]; since = save = None
    if "--since" in a: since = a[a.index("--since") + 1]
    if "--save" in a: save = a[a.index("--save") + 1]
    cur = scan(root)
    old = json.load(open(since)) if since and os.path.exists(since) else {}
    shown = 0
    for rel in sorted(set(cur) | set(old)):
        if rel in cur and cur[rel] != old.get(rel):
            k, size, _, own, mode = cur[rel]
            tag = "" if rel not in old else "  (changed)"
            print("  %-16s %10s  %-9s %-6s %s%s" % (k, size if k.startswith("FILE") else "-", own, mode, rel, tag)); shown += 1
        elif rel not in cur:
            print("  %-16s %10s  %-9s %-6s %s" % ("GONE", "-", "", "", rel)); shown += 1
    if not shown:
        print("  (no change in the write layer)")
    files = [v for v in cur.values() if v[0].startswith("FILE")]
    print("  -- write layer now: %d entries, %d files, %d whiteouts, %.1f KiB in files" % (
        len(cur), len(files), sum(1 for v in cur.values() if v[0].startswith("WHITEOUT")), sum(v[1] for v in files) / 1024))
    if save:
        json.dump(cur, open(save, "w"))


if __name__ == "__main__":
    main()
