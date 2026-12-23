#!/usr/bin/env python3
"""Dump a directory tree: type, mode, size, rdev, nlink, ino, xattrs (stand-in for ls -la + getfattr -d -m -)."""
import os, stat, sys
def kind(st):
    m = st.st_mode
    if stat.S_ISCHR(m): return "chr(%d,%d)" % (os.major(st.st_rdev), os.minor(st.st_rdev))
    if stat.S_ISDIR(m): return "dir"
    if stat.S_ISREG(m): return "reg"
    if stat.S_ISLNK(m): return "lnk"
    return "other"
def xattrs(p):
    out = []
    try:
        for n in sorted(os.listxattr(p, follow_symlinks=False)):
            try: v = os.getxattr(p, n, follow_symlinks=False)
            except OSError as e: v = ("<%s>" % e.strerror).encode()
            try:
                s = v.decode(); s = s if s.isprintable() else "0x" + v.hex()
            except UnicodeDecodeError: s = "0x" + v.hex()
            out.append('%s="%s"' % (n, s))
    except OSError as e:
        out.append("<listxattr: %s>" % e.strerror)
    return out
def show(p, rel):
    st = os.lstat(p)
    print("%-10s %s %9d nlink=%d ino=%d  %s  %s" % (kind(st), stat.filemode(st.st_mode), st.st_size, st.st_nlink, st.st_ino, rel, " ".join(xattrs(p)) or "-"))
root = sys.argv[1]
show(root, ".")
for d, dirs, files in os.walk(root):
    dirs.sort()
    for n in sorted(dirs + files):
        p = os.path.join(d, n); show(p, os.path.relpath(p, root))
