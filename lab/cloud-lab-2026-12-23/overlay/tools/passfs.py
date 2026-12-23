#!/usr/bin/env python3
"""Minimal FUSE passthrough (mfusepy/libfuse3) used as a stand-in for a 'remote' filesystem
(FUSE, like NFS/SMB, has ->d_revalidate, i.e. overlayfs treats it as a remote fs).
usage: passfs.py <source-dir> <mountpoint> [ro]"""
import os, sys, errno
from mfusepy import FUSE, FuseOSError, Operations
class Pass(Operations):
    def __init__(self, root): self.root = os.path.realpath(root)
    def _p(self, path): return os.path.join(self.root, path.lstrip("/"))
    def getattr(self, path, fh=None):
        try: st = os.lstat(self._p(path))
        except OSError as e: raise FuseOSError(e.errno)
        return {k: getattr(st, k) for k in ("st_atime", "st_ctime", "st_gid", "st_mode", "st_mtime", "st_nlink", "st_size", "st_uid", "st_ino", "st_blocks")}
    def readdir(self, path, fh): return [".", ".."] + os.listdir(self._p(path))
    def readlink(self, path): return os.readlink(self._p(path))
    def open(self, path, flags): return os.open(self._p(path), flags)
    def create(self, path, mode, fi=None): return os.open(self._p(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    def read(self, path, size, offset, fh): return os.pread(fh, size, offset)
    def write(self, path, data, offset, fh): return os.pwrite(fh, data, offset)
    def release(self, path, fh): os.close(fh); return 0
    def truncate(self, path, length, fh=None): os.truncate(self._p(path), length); return 0
    def unlink(self, path): os.unlink(self._p(path)); return 0
    def mkdir(self, path, mode): os.mkdir(self._p(path), mode); return 0
    def rmdir(self, path): os.rmdir(self._p(path)); return 0
    def rename(self, old, new): os.rename(self._p(old), self._p(new)); return 0
    def chmod(self, path, mode): os.chmod(self._p(path), mode); return 0
    def chown(self, path, uid, gid): os.chown(self._p(path), uid, gid); return 0
    def utimens(self, path, times=None): os.utime(self._p(path), times); return 0
    def statfs(self, path):
        s = os.statvfs(self._p(path)); return {k: getattr(s, k) for k in ("f_bavail", "f_bfree", "f_blocks", "f_bsize", "f_favail", "f_ffree", "f_files", "f_flag", "f_frsize", "f_namemax")}
    def getxattr(self, path, name, position=0):
        try: return os.getxattr(self._p(path), name, follow_symlinks=False)
        except OSError as e: raise FuseOSError(e.errno)
    def listxattr(self, path):
        try: return os.listxattr(self._p(path), follow_symlinks=False)
        except OSError as e: raise FuseOSError(e.errno)
    def setxattr(self, path, name, value, options, position=0):
        try: os.setxattr(self._p(path), name, value, options, follow_symlinks=False); return 0
        except OSError as e: raise FuseOSError(e.errno)
    def removexattr(self, path, name):
        try: os.removexattr(self._p(path), name, follow_symlinks=False); return 0
        except OSError as e: raise FuseOSError(e.errno)
if __name__ == "__main__":
    kw = dict(foreground=True, allow_other=True, default_permissions=True, use_ino=True)
    if len(sys.argv) > 3 and sys.argv[3] == "ro": kw["ro"] = True
    FUSE(Pass(sys.argv[1]), sys.argv[2], **kw)
