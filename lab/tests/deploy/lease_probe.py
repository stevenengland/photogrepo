"""Does the open-file check of live.py (file lease) work for files of another user? run as: lease_probe.py FILE   (FILE owned by uid 1000)"""
import errno, fcntl, os, sys
def lease(p):
    fd = os.open(p, os.O_RDONLY)
    try: fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_RDLCK); fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK); return "free"
    except OSError as e: return errno.errorcode[e.errno]
    finally: os.close(fd)
def as_owner(p):
    s = os.stat(p); os.setegid(s.st_gid); os.seteuid(s.st_uid)
    try: return lease(p)
    finally: os.seteuid(0); os.setegid(0)
p = sys.argv[1]; print("  nobody writes:  as root %-7s as the file's owner %s" % (lease(p), as_owner(p)))
w = open(p, "a"); print("  open for write: as root %-7s as the file's owner %s" % (lease(p), as_owner(p)))
