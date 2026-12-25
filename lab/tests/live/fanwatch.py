#!/usr/bin/env python3
"""fanotify on a whole overlay view with one filesystem mark (root): prints 'path EVENTS' like inotifywait."""
import ctypes, os, struct, sys
libc = ctypes.CDLL(None, use_errno=True)
EV = {0x2: "MODIFY", 0x8: "CLOSE_WRITE", 0x40: "MOVED_FROM", 0x80: "MOVED_TO", 0x100: "CREATE", 0x200: "DELETE"}
root = sys.argv[1]; mask = sum(EV) | 0x40000000                                # FAN_ONDIR
fd = libc.fanotify_init(0xC00 | 0x1, os.O_RDONLY)                              # REPORT_DFID_NAME, CLOEXEC
if fd < 0: sys.exit("fanotify_init: " + os.strerror(ctypes.get_errno()))
if libc.fanotify_mark(fd, 0x1 | 0x100, ctypes.c_uint64(mask), -100, root.encode()) < 0:    # ADD | FILESYSTEM
    sys.exit("fanotify_mark: " + os.strerror(ctypes.get_errno()))
mfd = os.open(root, os.O_RDONLY)
class FH(ctypes.Structure): _fields_ = [("b", ctypes.c_uint), ("t", ctypes.c_int), ("h", ctypes.c_ubyte * 128)]
while True:
    buf = os.read(fd, 65536); off = 0
    while off < len(buf):
        ln, ver, res, mlen, m, efd, pid = struct.unpack_from("=IBBHQii", buf, off); p = "?"
        i = off + mlen
        if i + 20 < off + ln:
            t, _, il = struct.unpack_from("=BBH", buf, i); hb, ht = struct.unpack_from("=Ii", buf, i + 12)
            fh = FH(hb, ht); ctypes.memmove(fh.h, buf[i + 20:i + 20 + hb], hb); name = buf[i + 20 + hb:i + il].split(b"\0")[0].decode()
            d = libc.open_by_handle_at(mfd, ctypes.byref(fh), os.O_PATH)
            p = (os.readlink("/proc/self/fd/%d" % d) if d >= 0 else "<%s>" % os.strerror(ctypes.get_errno())) + "/" + name
            if d >= 0: os.close(d)
        print(p, ",".join(n for b, n in EV.items() if m & b) + (",ISDIR" if m & 0x40000000 else ""), flush=True); off += ln
