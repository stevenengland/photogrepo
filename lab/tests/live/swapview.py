#!/usr/bin/env python3
"""Mount an overlay view, or replace a mounted one in one step without a moment in which the directory is empty.
    swapview.py TARGET LOWER UPPER WORK      (root)
The new overlay is attached BENEATH the mounted one (move_mount MOVE_MOUNT_BENEATH, kernel 6.5+), then the
top one is detached; path lookups go from the old view straight to the new one, also in containers that got
the parent directory with rslave propagation. Files the app holds open stay on the old view."""
import ctypes, os, subprocess, sys
libc = ctypes.CDLL(None, use_errno=True)
OPTS = "xino=off,index=off,metacopy=off,redirect_dir=nofollow"
def sc(n, *a):
    r = libc.syscall(n, *a)
    if r < 0: e = ctypes.get_errno(); raise OSError(e, os.strerror(e), "syscall %d" % n)
    return r
def swap(target, lower, upper, work, opts=OPTS):
    data = "lowerdir=%s,upperdir=%s,workdir=%s,%s" % (lower, upper, work, opts)
    if not os.path.ismount(target):
        subprocess.run(["mount", "-t", "overlay", "overlay", "-o", data, target], check=True); return "mounted"
    fs = sc(430, b"overlay", 1)                                   # fsopen(FSOPEN_CLOEXEC)
    for kv in data.split(","):
        k, eq, v = kv.partition("="); sc(431, fs, 1 if eq else 0, k.encode(), v.encode() if eq else None, 0)    # fsconfig(SET_STRING or SET_FLAG)
    sc(431, fs, 6, None, None, 0); m = sc(432, fs, 1, 0)          # CMD_CREATE, fsmount
    sc(429, m, b"", -100, target.encode(), 0x4 | 0x200)           # move_mount(F_EMPTY_PATH | BENEATH)
    os.close(m); os.close(fs)
    if libc.umount2(target.encode(), 2): e = ctypes.get_errno(); raise OSError(e, os.strerror(e), "umount2")   # MNT_DETACH
    return "swapped"
if __name__ == "__main__": print(swap(*sys.argv[1:5]))
