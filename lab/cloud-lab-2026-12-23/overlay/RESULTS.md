# overlayfs as "writable view" of the master repo - lab results

Everything below was observed on this machine; nothing is taken from documentation unless marked *(docs)*.

| | |
|---|---|
| Kernel | `6.18.44-fc-v5705` (Ubuntu 24.04 userland, root, 2 cores) |
| Backing fs of the lab | ext4 (root disk), plus loop-mounted ext4 images, tmpfs and a FUSE passthrough where stated |
| overlay module defaults | `attrcopy=Y check_copy_up=N erofs_attrs=Y fast=Y fsync_ordered=Y index=N metacopy=N nfs_export=N redirect_always_follow=N redirect_dir=N redirect_max=256 shortcuts=Y xino_auto=N` |
| Effective default mount options | `rw,relatime,lowerdir=...,upperdir=...,workdir=...,uuid=on` (i.e. redirect_dir, metacopy, index, xino, nfs_export all off) |
| Tools | `getfattr`/`inotifywait`/`mkfs.xfs`/`mkfs.btrfs` could **not** be installed (`apt-get install` -> "Unable to locate package"). xattrs are shown with `tools/dumpupper.py` (python `os.listxattr`), inotify via `pip install inotify_simple`, FUSE via `pip install mfusepy` + system libfuse3 |

Layout of every case: `lab/<case>/{lower,upper,work,merged}`; synthetic lower = `2024/IMG_[1-3].jpg`, `2024/IMG_2.jpg.xmp`,
`2024/trip/{a,b}.jpg`, `2023/old.jpg` (4 KiB random each) and, where stated, `big.bin` (50 MiB).
"LOWER: byte-identical" = sha256 of every file plus mode/size/mtime/inode of every entry of the lower tree are unchanged after the test.

Files: `run_tests.sh` (re-runnable PASS/FAIL version of T1-T12), `classify_upper.py`, `tools/evidence_[a-e].sh` (verbose scripts that produced the logs in `logs/`), `tools/run_all_evidence.sh`.

## Summary

| Test | Observed | Consequence for the design |
|---|---|---|
| T1 delete | only a `c--------- 0,0` char device (whiteout) at the same relative path in upper; lower untouched | delete = marker. Service maps whiteout -> trash request |
| T2 overwrite/append | whole file is copied to upper first (append: 4096 -> 4103 bytes in upper); lower untouched | "modified" = full derived copy in upper; original stays in lower |
| T3 chmod/utimes/setxattr | **whole 50 MiB file copied up** for each metadata-only change (0.06-0.11 s on local disk) | metadata changes cost a full read from the (network) lower and produce byte-identical duplicates -> classifier must hash; `metacopy=on` avoids it but is not refresh-safe *(docs)* |
| T4 rename file | works; = full copy-up at new name (with `overlay.origin`) + whiteout at old name | rename costs a full copy; detectable as whiteout + same-hash file |
| T5 rename dir | `rename(2)` -> `EXDEV`; `mv` silently falls back to copy + delete -> whiteout on old dir + plain new files (no origin xattr). With `redirect_dir=on`: instant, empty upper dir with `overlay.redirect` | apps that do not implement the EXDEV fallback will fail on directory renames; with fallback a dir rename re-copies every file. redirect_dir=on fixes it but forbids offline lower changes *(docs)* |
| T6 new file/sidecar/dir | only in upper, no overlay xattrs; photo next to a new sidecar is not copied up | new files -> ingest candidates; trivially detectable |
| T7 rm -r dir | ONE whiteout at the directory name (per-file whiteouts are collapsed) | service must expand a dir whiteout to all lower files below it |
| T8 delete + recreate | file: plain regular file, **no** origin xattr; dir: `overlay.opaque="y"` | "recreated" is indistinguishable from "modified" except for the missing origin xattr; opaque dir = everything below it in lower is deleted |
| T9 open r+ w/o write | **full copy-up** although nothing was written (content identical, mtime preserved) | upper will contain no-op copy-ups -> classifier must compare hashes (`metadata_only` with empty `changed`) |
| T10 inode numbers | same fs: stable. Different fs (prod case), xino off: file st_ino stable, st_dev differs between files and dirs, dir st_ino not persistent. `xino=on`: all stable. userxattr-in-userns and FUSE lower: copied-up file **changes st_ino after remount** | do not let anything depend on inode numbers of the view. `xino=on` would stabilise them, but xino is on the docs' list of features that forbid offline lower changes (T11). Verify the real NFS mount with `run_tests.sh` |
| T11 refresh cycle | remount after offline lower changes + matching upper cleanup: consistent view, writable, no dmesg output | assumption (iv) holds with default options |
| T12 refresh edge cases | (a) leftover copy-up keeps a file visible that was deleted in lower; (b) stale whiteout later **hides a new lower file with the same name**; (c) replaced lower file shows new content; (c2) leftover copy-up **hides the new lower version**; (d) opaque dir hides files added to lower | the service must clean upper entries in the same step as it changes lower (per path: whiteout, copy-up, opaque marker). No kernel error helps you here |
| T13 online lower change | sometimes visible immediately, but with cached dentries: old content of a replaced file, deleted file still readable while missing in `ls`; no dmesg warning | never touch lower while mounted; umount -> apply -> mount |
| T14 inotify | watch on merged: events for changes through merged only. Watch on **upper**: events for everything done through merged (copy-up = CREATE, whiteout = MOVED_TO) | apps' own watchers work; the service can watch the upper dir instead of polling. Changes applied to lower are invisible to app watchers -> apps need a rescan after refresh |
| T15 userns / container | `unshare -Urm` + `userxattr`: works incl. as uid 65534; whiteouts are still char dev 0:0, markers move to `user.overlay.*`, `origin` is empty. Without `userxattr` in a userns: mounts, but `rm -r` of a lower dir fails with **EIO**. No CAP_SYS_ADMIN and no userns: mount denied. upperdir on overlayfs: refused | inside an unprivileged LXC/rootless container use `userxattr`; upper/work must be on a volume (not the container's overlay2 rootfs); classifier must read both xattr namespaces |
| T16 fs matrix | all 15 combinations of upper {ext4 loop, tmpfs, ext4 rootfs} x lower {ext4 rw, ext4 `-o ro`, ro bind mount, tmpfs, FUSE ro passthrough} pass. upper on FUSE passthrough: mount refused. xfs/btrfs/NFS/SMB not testable here | no dependency on btrfs/ZFS features; read-only lower mounts are fine; upper needs a local fs with d_type, O_TMPFILE, RENAME_WHITEOUT, xattrs |
| T17 read speed | 50 MiB cold: lower 1.9-2.4 GB/s vs merged 1.8-2.2 GB/s; warm ~7 GB/s both | no measurable read overhead |

### Tests that could not be run (and why)
* **T16 xfs and btrfs as upper, btrfs as lower**: the kernel has both filesystems, but `mkfs.xfs`/`mkfs.btrfs` are not installed and the one allowed `apt-get install` failed ("Unable to locate package xfsprogs/btrfs-progs/attr/inotify-tools").
* **T16 NFS / SMB lower**: no `nfs`, `nfsd` or `cifs` in `/proc/filesystems`, no `exportfs`/NFS server packages. Substitute that *was* run: a FUSE passthrough (`tools/passfs.py`, mfusepy + libfuse3) as lowerdir; it is a non-local, non-block filesystem like NFS, but it is not NFS: file-handle behaviour, root_squash, attribute caching and throughput must be re-tested on the real mount (`LOWER_PARENT=/mnt/nas/... ./run_tests.sh`).
* **T15 real Docker / LXC**: `docker` CLI exists but no daemon is running and starting one would touch paths outside the lab dir; no images available offline. Substitutes that were run: `unshare -Urm` as root and as uid 65534, root without CAP_SYS_ADMIN (`capsh --drop`), upperdir on an overlay mount. Not covered: Docker's seccomp/AppArmor profiles, LXC idmapped mounts.
* **T14 `inotifywait`**: not installable; the same test was done with `inotify_simple` (pip).
* `getfattr -d -m -`: not installable; replaced by `tools/dumpupper.py`.

### Check of the assumption list
* (i) *delete leaves only a marker* - **holds** (T1, T7). Caveats: a directory delete is one marker for the whole subtree; delete + recreate leaves no marker at all (T8) but a plain file / an opaque dir.
* (ii) *writing copies the whole file up, lower untouched* - **holds** (T2); lower was byte-identical after every test that did not change lower on purpose (T1-T10, T15, T16 and all classifier scenarios). **Surprise:** the copy-up also happens for chmod/utimes/setxattr (T3), for rename (T4) and for a mere `open(O_RDWR)` without any write (T9).
* (iii) *new files live only in upper* - **holds** (T6).
* (iv) *offline lower changes + cleaned upper give a consistent view* - **holds** (T11) with default options, also with tmpfs upper, with a FUSE lower and inside a userns (see `logs/run_tests_variants.log`). **But** "cleaned" is load-bearing: every leftover in upper silently wins over lower (T12 a, b, c2, d) and the kernel reports nothing.
* Further surprises: directory rename returns EXDEV (T5); in a user namespace without `userxattr` directory deletion fails with EIO (T15 A); inode numbers of copied-up files are not stable across remount when the origin file handle cannot be stored/decoded (userns, FUSE lower) (T10); upperdir cannot live on a container's overlay rootfs (T15 F).

## T1 - delete a lower file via merged

`rm merged/2024/IMG_1.jpg`

```
$ rm merged/2024/IMG_1.jpg
$ ls -la merged/2024
total 24
drwxr-xr-x 1 root root 4096 Dec 23 08:18 .
drwxr-xr-x 1 root root 4096 Dec 23 08:18 ..
-rw-r--r-- 1 root root 4096 Dec 23 08:18 IMG_2.jpg
-rw-r--r-- 1 root root    8 Dec 23 08:18 IMG_2.jpg.xmp
-rw-r--r-- 1 root root 4096 Dec 23 08:18 IMG_3.jpg
drwxr-xr-x 2 root root 4096 Dec 23 08:18 trip
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=851971  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x1e0500143f..."
dir        drwxr-xr-x      4096 nlink=2 ino=852257  2024  trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=2 ino=852273  2024/IMG_1.jpg  -
$ ls -la work work/work
work:
total 12
drwxr-xr-x 3 root root 4096 Dec 23 08:18 .
drwxr-xr-x 6 root root 4096 Dec 23 08:18 ..
d--------- 2 root root 4096 Dec 23 08:18 work

work/work:
total 8
c--------- 2 root root 0, 0 Dec 23 08:18 #417
d--------- 2 root root 4096 Dec 23 08:18 .
drwxr-xr-x 3 root root 4096 Dec 23 08:18 ..
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** delete = one whiteout (character device 0:0, mode 000, size 0) at the same path in upper; the parent dir is created in upper with `trusted.overlay.origin`. The whiteout has nlink=2, and `work/work/` holds a char device `#c` with nlink=2 as well (a shared whiteout that is hardlinked; in T7 two whiteouts show the same inode number). Lower untouched.

## T2 - overwrite (truncate+write) and append in place

`echo NEWCONTENT > ...IMG_1.jpg` and `echo APPEND >> ...IMG_2.jpg`

```
$ echo NEWCONTENT > merged/2024/IMG_1.jpg   # truncate+write
$ echo APPEND >> merged/2024/IMG_2.jpg       # append in place
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852146  .  trusted.overlay.impure="y" trusted.overlay.uuid="0xc8b52c53fe..."
dir        drwxr-xr-x      4096 nlink=2 ino=852401  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--        11 nlink=1 ino=852417  2024/IMG_1.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--      4103 nlink=1 ino=852433  2024/IMG_2.jpg  trusted.overlay.origin="0x00fb1d0001..."
$ cmp <(head -c 4096 upper/2024/IMG_2.jpg) lower/2024/IMG_2.jpg && echo 'upper copy = lower bytes + appended tail'; tail -c 7 upper/2024/IMG_2.jpg
upper copy = lower bytes + appended tail
APPEND
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** both produce a full regular file in upper carrying `trusted.overlay.origin`; the append case shows the copy-up (4096 lower bytes + 7 appended). Lower untouched.

## T3 - metadata-only changes on a 50 MiB lower file

Fresh case for each of `chmod 600`, `touch -d 2020-01-01`, `setxattr user.rating=5`; then once with `-o metacopy=on` for comparison.

```
--- metadata op on 50 MB lower file: chmod 600
$ time chmod 600 merged/big.bin

real	0m0.059s
user	0m0.000s
sys	0m0.026s
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=2 ino=852163  .  trusted.overlay.impure="y" trusted.overlay.uuid="0xdeb7471987..."
reg        -rw-------  52428800 nlink=1 ino=852119  big.bin  trusted.overlay.origin="0x00fb1d0001..."
$ du -k upper/big.bin
51200	upper/big.bin
$ cmp upper/big.bin lower/big.bin && echo 'upper copy content == lower content'
upper copy content == lower content
LOWER: byte-identical + same mode/mtime/ino
--- metadata op on 50 MB lower file: touch -d 2020-01-01
$ time touch -d 2020-01-01 merged/big.bin

real	0m0.062s
user	0m0.000s
sys	0m0.026s
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=2 ino=852120  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x59b5bef4b7..."
reg        -rw-r--r--  52428800 nlink=1 ino=852133  big.bin  trusted.overlay.origin="0x00fb1d0001..."
$ du -k upper/big.bin
51200	upper/big.bin
$ cmp upper/big.bin lower/big.bin && echo 'upper copy content == lower content'
upper copy content == lower content
LOWER: byte-identical + same mode/mtime/ino
--- metadata op on 50 MB lower file: setfattr
$ time python3 -c "import os; os.setxattr('merged/big.bin','user.rating',b'5')"

real	0m0.114s
user	0m0.009s
sys	0m0.039s
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=2 ino=852120  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x548296634e..."
reg        -rw-r--r--  52428800 nlink=1 ino=852134  big.bin  trusted.overlay.origin="0x00fb1d0001..." user.rating="5"
$ du -k upper/big.bin
51204	upper/big.bin
$ cmp upper/big.bin lower/big.bin && echo 'upper copy content == lower content'
upper copy content == lower content
LOWER: byte-identical + same mode/mtime/ino
--- same with -o metacopy=on (information only; NOT refresh-safe per kernel docs)
redirect_dir=on
metacopy=on
$ time chmod 600 merged/big.bin

real	0m0.001s
user	0m0.001s
sys	0m0.000s
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=2 ino=852120  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x96dd3a4e8e..."
reg        -rw-------  52428800 nlink=1 ino=852308  big.bin  trusted.overlay.metacopy="" trusted.overlay.origin="0x00fb1d0001..."
$ du -k upper/big.bin
4	upper/big.bin
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** every metadata-only change copies the **whole** file to upper (52428800 bytes, 51200 KiB allocated, content identical to lower) - 0.06-0.11 s here on a fast local disk; on a network lower the cost is a full read of the file. With `metacopy=on` (which implicitly switched `redirect_dir=on`, see the two option lines) only 4 KiB + a `trusted.overlay.metacopy` xattr are written - but that mode is outside the 'offline changes allowed' configuration *(docs)*.

## T4 - rename a lower file within a dir and across dirs

`os.rename()` (plain rename(2)) for a 4 KiB file within `2024/`, another one `2024/ -> 2023/`, and the 50 MiB file.

```
$ python3 -c "import os; os.rename('merged/2024/IMG_1.jpg','merged/2024/IMG_1_renamed.jpg'); print('rename(2) within dir OK')"
rename(2) within dir OK
$ python3 -c "import os; os.rename('merged/2024/IMG_2.jpg','merged/2023/IMG_2.jpg'); print('rename(2) across dirs OK')"
rename(2) across dirs OK
$ time python3 -c "import os; os.rename('merged/big.bin','merged/2023/big.bin'); print('rename(2) of 50 MB file OK')"
rename(2) of 50 MB file OK

real	0m0.046s
user	0m0.007s
sys	0m0.024s
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=4 ino=852165  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x34963e63a3..."
dir        drwxr-xr-x      4096 nlink=2 ino=852497  2023  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852435  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=1 ino=852500  big.bin  -
reg        -rw-r--r--      4096 nlink=1 ino=852481  2023/IMG_2.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--  52428800 nlink=1 ino=852499  2023/big.bin  trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=1 ino=852465  2024/IMG_1.jpg  -
reg        -rw-r--r--      4096 nlink=1 ino=852450  2024/IMG_1_renamed.jpg  trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=1 ino=852498  2024/IMG_2.jpg  -
$ cmp upper/2024/IMG_1_renamed.jpg lower/2024/IMG_1.jpg && echo 'renamed upper file is a full byte copy of the lower file'
renamed upper file is a full byte copy of the lower file
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** file renames work without EXDEV. Representation: full copy at the new name (with `overlay.origin` pointing to the lower inode) + whiteout at the old name. Cost = full copy-up (0.05 s for 50 MiB locally).

## T5 - rename a lower DIRECTORY

`os.rename('2024/trip','2024/trip_renamed')`, then `mv` under strace; repeated on a fresh case mounted with `-o redirect_dir=on`.

```
--- default (redirect_dir=N)
$ python3 -c "import os; os.rename('merged/2024/trip','merged/2024/trip_renamed')"
Traceback (most recent call last):
  File "<string>", line 1, in <module>
    import os; os.rename('merged/2024/trip','merged/2024/trip_renamed')
               ~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
OSError: [Errno 18] Invalid cross-device link: 'merged/2024/trip' -> 'merged/2024/trip_renamed'
$ strace -f -e trace=rename,renameat,renameat2 mv merged/2024/trip merged/2024/trip_renamed 2>&1 | tail -5 || mv -v merged/2024/trip merged/2024/trip_renamed
renameat2(AT_FDCWD, "merged/2024/trip", AT_FDCWD, "merged/2024/trip_renamed", RENAME_NOREPLACE) = -1 EXDEV (Invalid cross-device link)
+++ exited with 0 +++
$ ls -la merged/2024 merged/2024/trip_renamed
merged/2024:

merged/2024/trip_renamed:
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852181  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x5ea3cdbda0..."
dir        drwxr-xr-x      4096 nlink=3 ino=852436  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=2 ino=852502  2024/trip  -
dir        drwxr-xr-x      4096 nlink=2 ino=852451  2024/trip_renamed  -
reg        -rw-r--r--      4096 nlink=1 ino=852466  2024/trip_renamed/a.jpg  -
reg        -rw-r--r--      4096 nlink=1 ino=852482  2024/trip_renamed/b.jpg  -
LOWER: byte-identical + same mode/mtime/ino
--- with -o redirect_dir=on
redirect_dir=on
$ python3 -c "import os; os.rename('merged/2024/trip','merged/2024/trip_renamed'); print('rename(2) of directory OK')"
rename(2) of directory OK
$ ls -la merged/2024/trip_renamed
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852182  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x51b19f2537..."
dir        drwxr-xr-x      4096 nlink=3 ino=852437  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=1 ino=852467  2024/trip  -
dir        drwxr-xr-x      4096 nlink=2 ino=852452  2024/trip_renamed  trusted.overlay.origin="0x00fb1d0001..." trusted.overlay.redirect="trip"
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** default: rename(2)/renameat2 fails with **EXDEV**; `mv` falls back to recursive copy + delete, which leaves a whiteout on the old directory and a brand-new directory whose files are plain copies **without** origin xattr (a rename is then only recognisable by content hash). With `redirect_dir=on` the rename succeeds instantly; upper gets an empty directory with `trusted.overlay.redirect="trip"` plus a whiteout at the old name, no data copied.

## T6 - new file, new sidecar next to a lower file, new directory



```
$ head -c 3000 /dev/urandom > merged/2024/NEW_1.jpg
$ echo '<xmp/>' > merged/2024/IMG_1.jpg.xmp      # sidecar next to a lower file
$ mkdir merged/2025 && echo x > merged/2025/first.jpg
$ mkdir -p merged/2024/trip/sub
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=4 ino=852183  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x632c0eb947..."
dir        drwxr-xr-x      4096 nlink=3 ino=852438  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852501  2025  -
reg        -rw-r--r--         7 nlink=1 ino=852468  2024/IMG_1.jpg.xmp  -
reg        -rw-r--r--      3000 nlink=1 ino=852453  2024/NEW_1.jpg  -
dir        drwxr-xr-x      4096 nlink=3 ino=852504  2024/trip  trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852505  2024/trip/sub  -
reg        -rw-r--r--         2 nlink=1 ino=852503  2025/first.jpg  -
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** new objects exist only in upper and carry no overlay xattr (no `origin`), so they are distinguishable from copy-ups. Creating `IMG_1.jpg.xmp` does not copy up `IMG_1.jpg`. Existing parent dirs appear in upper as dirs with `origin`.

## T7 - delete a directory containing lower files

`rm -r merged/2024/trip`; variant: remove the two files first, look at upper, then `rmdir`.

```
$ rm -r merged/2024/trip
$ ls -la merged/2024
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852184  .  trusted.overlay.impure="y" trusted.overlay.uuid="0xc291a571fe..."
dir        drwxr-xr-x      4096 nlink=2 ino=852439  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=2 ino=852469  2024/trip  -
LOWER: byte-identical + same mode/mtime/ino
--- variant: delete only SOME files then rmdir fails / delete all children but keep dir
$ rm merged/2024/trip/a.jpg merged/2024/trip/b.jpg
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852185  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x87cfca2a3b..."
dir        drwxr-xr-x      4096 nlink=3 ino=852440  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852455  2024/trip  trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=3 ino=852470  2024/trip/a.jpg  -
chr(0,0)   c---------         0 nlink=3 ino=852470  2024/trip/b.jpg  -
$ rmdir merged/2024/trip
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852185  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x87cfca2a3b..."
dir        drwxr-xr-x      4096 nlink=2 ino=852440  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=2 ino=852470  2024/trip  -
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** the end state is ONE whiteout named like the directory. Intermediate state (files removed, dir still there) is an upper dir with one whiteout per file - these whiteouts share one inode (nlink=3). A directory whiteout therefore means 'everything below this lower dir'.

## T8 - delete a lower file, then recreate the same name

Also for a directory: `rm -r trip && mkdir trip && echo n > trip/new.jpg`.

```
$ rm merged/2024/IMG_1.jpg && echo RECREATED > merged/2024/IMG_1.jpg
$ rm -r merged/2024/trip && mkdir merged/2024/trip && echo n > merged/2024/trip/new.jpg
$ ls -la merged/2024/trip
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852203  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x3293f074f8..."
dir        drwxr-xr-x      4096 nlink=3 ino=852455  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--        10 nlink=1 ino=852507  2024/IMG_1.jpg  -
dir        drwxr-xr-x      4096 nlink=2 ino=852508  2024/trip  trusted.overlay.opaque="y"
reg        -rw-r--r--         2 nlink=1 ino=852509  2024/trip/new.jpg  -
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** file: the whiteout is replaced by a plain regular file with **no** origin xattr (reads as 'modified'). Directory: upper dir with `trusted.overlay.opaque="y"`; the lower files a.jpg/b.jpg are hidden.

## T9 - open a lower file read-write without writing

`open(path,'rb').read()` then `open(path,'r+b').close()`

```
$ python3 -c "open('merged/2024/IMG_1.jpg','rb').read()"   # read-only open
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=2 ino=852204  .  trusted.overlay.uuid="0x5d0a12a0fb..."
$ python3 -c "open('merged/2024/IMG_1.jpg','r+b').close()"  # O_RDWR, no write
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852204  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x5d0a12a0fb..."
dir        drwxr-xr-x      4096 nlink=2 ino=852456  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--      4096 nlink=1 ino=852472  2024/IMG_1.jpg  trusted.overlay.origin="0x00fb1d0001..."
$ cmp upper/2024/IMG_1.jpg lower/2024/IMG_1.jpg && echo 'copy-up content identical to lower'
copy-up content identical to lower
$ stat -c 'lower mtime=%y' lower/2024/IMG_1.jpg; stat -c 'upper mtime=%y' upper/2024/IMG_1.jpg
lower mtime=2026-12-23 08:18:32.154794538 +0100
upper mtime=2026-12-23 08:18:32.154794538 +0100
LOWER: byte-identical + same mode/mtime/ino
```

**Verdict:** read-only open: nothing in upper. `O_RDWR` open without a single write: **full copy-up** (identical content, mtime preserved). Applications that open files r+ 'just in case' will fill upper with identical copies.

## T10 - st_ino / st_dev stability

(A) all layers on one fs; (B) lower on a loop-mounted ext4, upper on the root fs, default options and `xino=on`; (C) `userxattr` inside a user namespace and as real root. The FUSE-lower variant is in T16.

```
--- (A) lower+upper on the SAME filesystem (xino default: N)
$ ino lower/2024/IMG_1.jpg lower/2024
lower/2024/IMG_1.jpg         st_dev=fe00 st_ino=852300
lower/2024                   st_dev=fe00 st_ino=852252
$ ino merged/2024/IMG_1.jpg merged/2024   # before copy-up
merged/2024/IMG_1.jpg        st_dev=2b st_ino=852300
merged/2024                  st_dev=2b st_ino=852252
$ chmod 600 merged/2024/IMG_1.jpg  # forces copy-up
$ ino upper/2024/IMG_1.jpg
upper/2024/IMG_1.jpg         st_dev=fe00 st_ino=852473
$ ino merged/2024/IMG_1.jpg merged/2024   # after copy-up
merged/2024/IMG_1.jpg        st_dev=2b st_ino=852300
merged/2024                  st_dev=2b st_ino=852252
$ ino merged/2024/IMG_1.jpg merged/2024   # after umount+remount
merged/2024/IMG_1.jpg        st_dev=2b st_ino=852300
merged/2024                  st_dev=2b st_ino=852252
$ ls -i merged/2024 | head -3   # d_ino from readdir
852300 IMG_1.jpg
852317 IMG_2.jpg
852392 IMG_2.jpg.xmp
--- (B) lower on a DIFFERENT filesystem (loop ext4), upper on root fs, options: 'default'
$ ino lower/2024/IMG_1.jpg lower/2024
lower/2024/IMG_1.jpg         st_dev=700 st_ino=14
lower/2024                   st_dev=700 st_ino=12
$ ino merged/2024/IMG_1.jpg merged/2024 merged  # before copy-up
merged/2024/IMG_1.jpg        st_dev=2d st_ino=14
merged/2024                  st_dev=2b st_ino=3
merged                       st_dev=2b st_ino=2
$ chmod 600 merged/2024/IMG_1.jpg
$ ino upper/2024/IMG_1.jpg
upper/2024/IMG_1.jpg         st_dev=fe00 st_ino=852253
$ ino merged/2024/IMG_1.jpg merged/2024  # after copy-up
merged/2024/IMG_1.jpg        st_dev=2d st_ino=14
merged/2024                  st_dev=2b st_ino=3
$ ino merged/2024/IMG_1.jpg merged/2024  # after umount+remount
merged/2024/IMG_1.jpg        st_dev=2d st_ino=14
merged/2024                  st_dev=2b st_ino=3
$ ino merged/2023/old.jpg merged/2023 merged/2024/trip merged/2024 merged/2024/IMG_1.jpg # 2nd remount, different lookup order
merged/2023/old.jpg          st_dev=2d st_ino=19
merged/2023                  st_dev=2b st_ino=3
merged/2024/trip             st_dev=2b st_ino=5
merged/2024                  st_dev=2b st_ino=4
merged/2024/IMG_1.jpg        st_dev=2d st_ino=14
--- (B) lower on a DIFFERENT filesystem (loop ext4), upper on root fs, options: 'xino=on'
xino=on
$ ino lower/2024/IMG_1.jpg lower/2024
lower/2024/IMG_1.jpg         st_dev=700 st_ino=14
lower/2024                   st_dev=700 st_ino=12
$ ino merged/2024/IMG_1.jpg merged/2024 merged  # before copy-up
merged/2024/IMG_1.jpg        st_dev=2b st_ino=8589934606
merged/2024                  st_dev=2b st_ino=8589934604
merged                       st_dev=2b st_ino=852153
$ chmod 600 merged/2024/IMG_1.jpg
$ ino upper/2024/IMG_1.jpg
upper/2024/IMG_1.jpg         st_dev=fe00 st_ino=852206
$ ino merged/2024/IMG_1.jpg merged/2024  # after copy-up
merged/2024/IMG_1.jpg        st_dev=2b st_ino=8589934606
merged/2024                  st_dev=2b st_ino=8589934604
$ ino merged/2024/IMG_1.jpg merged/2024  # after umount+remount
merged/2024/IMG_1.jpg        st_dev=2b st_ino=8589934606
merged/2024                  st_dev=2b st_ino=8589934604
$ ino merged/2023/old.jpg merged/2023 merged/2024/trip merged/2024 merged/2024/IMG_1.jpg # 2nd remount, different lookup order
merged/2023/old.jpg          st_dev=2b st_ino=8589934611
merged/2023                  st_dev=2b st_ino=8589960193
merged/2024/trip             st_dev=2b st_ino=8589934605
merged/2024                  st_dev=2b st_ino=8589934604
merged/2024/IMG_1.jpg        st_dev=2b st_ino=8589934606
[dmesg] overlayfs: "xino" feature enabled using 32 upper inode bits.
[dmesg] overlayfs: "xino" feature enabled using 32 upper inode bits.
[dmesg] overlayfs: "xino" feature enabled using 32 upper inode bits.
[dmesg] overlayfs: "xino" feature enabled using 32 upper inode bits.
[dmesg] overlayfs: "xino" feature enabled using 32 upper inode bits.
```
```
--- (C1) -o userxattr inside unshare -Urm (lower+upper on the same fs)
lower:          lower/2024/IMG_1.jpg:st_dev=fe00:st_ino=852285
before copy-up: merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852285
upper:          upper/2024/IMG_1.jpg:st_dev=fe00:st_ino=852443
after copy-up:  merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852285
after remount:  merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852443
reg        -rw-------      4096 nlink=1 ino=852443  2024/IMG_1.jpg  user.overlay.origin=""
--- (C2) -o userxattr as real root (initial user namespace)
lower:          lower/2024/IMG_1.jpg:st_dev=fe00:st_ino=852286
before copy-up: merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852286
upper:          upper/2024/IMG_1.jpg:st_dev=fe00:st_ino=852458
after copy-up:  merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852286
after remount:  merged/2024/IMG_1.jpg:st_dev=2b:st_ino=852286
reg        -rw-------      4096 nlink=1 ino=852458  2024/IMG_1.jpg  user.overlay.origin="0x00fb1d0001..."
```

**Verdict:** (A) same fs: merged shows the lower inode number, unchanged by copy-up and remount. (B) different fs, default: files keep st_ino (= lower ino) across copy-up and remount, but files report a different st_dev (2d) than directories (2b), and directory inode numbers are assigned per mount (`2024` was 3, then 4 after a remount with a different lookup order). (B) with `xino=on`: one st_dev, st_ino = lower ino + 2^33, stable for files and dirs (dmesg: `"xino" feature enabled using 32 upper inode bits`). (C1) userxattr inside a userns stores an **empty** origin (`user.overlay.origin=""`): the copied-up file keeps its number until umount but shows the upper inode after remount. (C2) userxattr as real root stores a full origin and stays stable. Note: the kernel docs list xino among the features that make offline lower changes unsupported, so xino=on and the refresh cycle of T11 exclude each other *(docs, not tested)*.

## T11 - refresh cycle (offline change of lower)

App activity (delete IMG_1, new NEW_1, append to IMG_3) -> umount -> service adds files to lower, applies the delete (removes lower file + whiteout), ingests NEW_1 (copy to lower, remove from upper) -> remount with the same upper/work.

```
--- phase 1: app activity through merged
$ rm merged/2024/IMG_1.jpg
$ head -c 3000 /dev/urandom > merged/2024/NEW_1.jpg
$ echo EDIT >> merged/2024/IMG_3.jpg
$ ino merged/2024/NEW_1.jpg   # inode of the new file while it lives in upper
merged/2024/NEW_1.jpg        st_dev=2b st_ino=852510
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852192  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x7f8e3ed87f..."
dir        drwxr-xr-x      4096 nlink=2 ino=852459  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=2 ino=852474  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=852511  2024/IMG_3.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--      3000 nlink=1 ino=852510  2024/NEW_1.jpg  -
$ umount lab/t11/merged
--- phase 2: offline 'apply' by the service (overlay NOT mounted)
$ head -c 2000 /dev/urandom > lower/2024/ADDED_OFFLINE.jpg; mkdir lower/2026; echo y > lower/2026/x.jpg   # new files in lower
$ rm lower/2024/IMG_1.jpg && rm upper/2024/IMG_1.jpg       # apply delete: remove lower file + its whiteout
$ cp -p upper/2024/NEW_1.jpg lower/2024/NEW_1.jpg && rm upper/2024/NEW_1.jpg   # ingest new file into lower, drop from upper
$ sha256sum lower/2024/NEW_1.jpg lower/2024/ADDED_OFFLINE.jpg | cut -c1-16,65-
ff134df3d71c82c1  lower/2024/NEW_1.jpg
69d11bfcd79f363e  lower/2024/ADDED_OFFLINE.jpg
$ python3 tools/dumpupper.py upper
dir        drwxr-xr-x      4096 nlink=3 ino=852192  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x7f8e3ed87f..."
dir        drwxr-xr-x      4096 nlink=2 ino=852459  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--      4101 nlink=1 ino=852511  2024/IMG_3.jpg  trusted.overlay.origin="0x00fb1d0001..."
--- phase 3: remount with the same upper/work
$ mount -t overlay overlay -o lowerdir=lab/t11/lower,upperdir=lab/t11/upper,workdir=lab/t11/work lab/t11/merged; echo mount rc=$?
mount rc=0
$ ls -la merged merged/2024 merged/2026
merged:
drwxr-xr-x 2 root root 4096 Dec 23 08:18 2023
drwxr-xr-x 1 root root 4096 Dec 23 08:18 2024
drwxr-xr-x 2 root root 4096 Dec 23 08:18 2026
merged/2024:
-rw-r--r-- 1 root root 2000 Dec 23 08:18 ADDED_OFFLINE.jpg
-rw-r--r-- 1 root root 4096 Dec 23 08:18 IMG_2.jpg
-rw-r--r-- 1 root root    8 Dec 23 08:18 IMG_2.jpg.xmp
-rw-r--r-- 1 root root 4101 Dec 23 08:18 IMG_3.jpg
-rw-r--r-- 1 root root 3000 Dec 23 08:18 NEW_1.jpg
drwxr-xr-x 2 root root 4096 Dec 23 08:18 trip
merged/2026:
-rw-r--r-- 1 root root    2 Dec 23 08:18 x.jpg
$ sha256sum merged/2024/NEW_1.jpg merged/2024/ADDED_OFFLINE.jpg | cut -c1-16,65-
ff134df3d71c82c1  merged/2024/NEW_1.jpg
69d11bfcd79f363e  merged/2024/ADDED_OFFLINE.jpg
$ ino merged/2024/NEW_1.jpg   # inode after it was moved from upper into lower
merged/2024/NEW_1.jpg        st_dev=2b st_ino=852272
$ tail -c 5 merged/2024/IMG_3.jpg   # pending modification still served from upper
EDIT
$ test -e merged/2024/IMG_1.jpg; echo 'IMG_1 exists rc='$?
IMG_1 exists rc=1
$ echo more >> merged/2024/ADDED_OFFLINE.jpg && rm merged/2026/x.jpg && ls merged/2026 | wc -l   # view still writable
0
$ find merged -type f | sort | xargs cat > /dev/null; echo read-all rc=$?
read-all rc=0
$ dmesg | grep -v 'EXT4-fs\|loop'
--- variant: fully cleaned upper (rm -rf upper/* work/*) then remount
$ ls lab/t11/merged/2024; dmesg | grep -ci overlay
ADDED_OFFLINE.jpg
IMG_2.jpg
IMG_2.jpg.xmp
IMG_3.jpg
NEW_1.jpg
trip
0
```

**Verdict:** merged view is exactly lower + remaining upper: offline-added files visible with correct hashes, ingested file now served from lower, the still-pending modification of IMG_3 still served from upper, deleted file gone, view writable, all files readable, **no overlayfs line in dmesg**. The ingested file gets a new inode number (it is a different file now). Leftover empty upper dirs with stale `origin`/`impure` xattrs caused no problem.

## T12 - edge cases of the refresh

(a) lower file deleted offline, copy-up left in upper; (b) whiteout left for a vanished lower name, then a new lower file re-uses the name; (c) lower file replaced, upper has nothing; (c2) lower file replaced, upper holds a chmod copy-up; (d) opaque upper dir + files added to lower dir; (e) lower dir removed while upper has a whiteout and a copy-up inside.

```
--- (a) lower file deleted offline while upper still holds a copy-up of it
$ echo EDIT >> merged/2024/IMG_1.jpg
$ rm lower/2024/IMG_1.jpg
$ ls -la merged/2024/IMG_1.jpg; tail -c 5 merged/2024/IMG_1.jpg
-rw-r--r-- 1 root root 4101 Dec 23 08:18 merged/2024/IMG_1.jpg
EDIT
$ python3 tools/dumpupper.py upper | grep IMG_1
reg        -rw-r--r--      4101 nlink=1 ino=852514  2024/IMG_1.jpg  trusted.overlay.origin="0x00fb1d0001..."
--- (b) stale whiteout: name no longer in lower; then a NEW lower file re-uses the name
$ rm merged/2024/IMG_1.jpg
$ rm lower/2024/IMG_1.jpg   # whiteout intentionally left in upper
$ ls merged/2024
IMG_2.jpg
IMG_2.jpg.xmp
IMG_3.jpg
trip
$ ls -la upper/2024
c--------- 1 root root 0, 0 Dec 23 08:18 IMG_1.jpg
$ echo BRAND_NEW_PHOTO > lower/2024/IMG_1.jpg   # later a different photo gets this name in lower
$ ls merged/2024; cat merged/2024/IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
IMG_3.jpg
trip
cat: merged/2024/IMG_1.jpg: No such file or directory
--- (c) lower file replaced offline (new inode, different content), upper holds nothing for it
$ sha256sum merged/2024/IMG_2.jpg | cut -c1-16
e4624661d4cdd5e7
$ touch merged/2024/OTHER.jpg  # upper/2024 exists, but nothing for IMG_2
$ head -c 5000 /dev/urandom > lower/2024/IMG_2.tmp && mv lower/2024/IMG_2.tmp lower/2024/IMG_2.jpg; sha256sum lower/2024/IMG_2.jpg | cut -c1-16
34485538a767a2a2
$ sha256sum merged/2024/IMG_2.jpg | cut -c1-16; stat -c %s merged/2024/IMG_2.jpg
34485538a767a2a2
5000
--- (c2) lower file replaced offline while upper DOES hold a copy-up (metadata-only change) of the old version
$ chmod 600 merged/2024/IMG_2.jpg
$ echo NEW_MASTER_VERSION > lower/2024/IMG_2.jpg
$ stat -c '%s bytes' merged/2024/IMG_2.jpg; cmp merged/2024/IMG_2.jpg upper/2024/IMG_2.jpg && echo 'merged serves the STALE upper copy; new lower version is hidden'
4096 bytes
merged serves the STALE upper copy; new lower version is hidden
--- (d) opaque dir in upper (delete+recreate dir), then files added to that lower dir offline
$ rm -r merged/2024/trip && mkdir merged/2024/trip
$ echo z > lower/2024/trip/c_added_offline.jpg
$ ls -la merged/2024/trip
$ python3 tools/dumpupper.py upper | grep trip
dir        drwxr-xr-x      4096 nlink=2 ino=852560  2024/trip  trusted.overlay.opaque="y"
--- (e) lower directory removed offline while upper has whiteouts/copy-ups inside it
$ rm merged/2024/trip/a.jpg; echo E >> merged/2024/trip/b.jpg
$ rm -r lower/2024/trip
$ ls -la merged/2024/trip
-rw-r--r-- 1 root root 4098 Dec 23 08:18 b.jpg
$ dmesg | grep -v 'EXT4-fs\|loop'
```

**Verdict:** upper always wins and nothing is reported: (a) the file stays visible (served from upper, dangling origin); (b) a stale whiteout is invisible, but **hides** a later lower file with the same name; (c) new lower content is shown; (c2) the stale upper copy hides the new master version; (d) offline-added files are hidden by the opaque dir; (e) the directory survives with the upper content only. No dmesg output in any case.

## T13 - forbidden online change of lower (information only)

While mounted: add / modify / remove files directly in lower. Second run with warmed dentry cache and replace-by-rename.

```
$ ls merged/2024; cat merged/2024/IMG_2.jpg.xmp   # populate dcache/readdir cache
IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
IMG_3.jpg
trip
sidecar
$ echo ONLINE > lower/2024/ONLINE_ADDED.jpg        # add directly to lower while mounted
$ echo sidecar-CHANGED-ONLINE > lower/2024/IMG_2.jpg.xmp   # modify in place
$ rm lower/2024/IMG_3.jpg                           # remove directly from lower
$ ls merged/2024
IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
ONLINE_ADDED.jpg
trip
$ cat merged/2024/ONLINE_ADDED.jpg
ONLINE
$ cat merged/2024/IMG_2.jpg.xmp
sidecar-CHANGED-ONLINE
$ cat merged/2024/IMG_3.jpg | wc -c
cat: merged/2024/IMG_3.jpg: No such file or directory
0
$ echo ONLINE2 > lower/2023/ONLINE_ADDED2.jpg; ls merged/2023   # dir never listed before
ONLINE_ADDED2.jpg
old.jpg
$ echo 2 > /proc/sys/vm/drop_caches; ls merged/2024
IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
ONLINE_ADDED.jpg
trip
$ touch merged/2024/x && ls merged/2024   # after a change through merged (dir cache invalidated)
IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
ONLINE_ADDED.jpg
trip
x
$ dmesg | grep -v 'EXT4-fs\|loop'
[dmesg] evidence_b.sh (7769): drop_caches: 2
```
```
--- variant: cached dentries / merged directory / replace-by-rename in lower while mounted
$ touch merged/2024/y; ls merged/2024 | tr '\n' ' '   # 2024 is now a MERGED dir (exists in upper and lower)
IMG_1.jpg IMG_2.jpg IMG_2.jpg.xmp IMG_3.jpg trip y $ cat merged/2024/IMG_2.jpg.xmp; cat merged/2023/old.jpg | wc -c   # dentries now cached
sidecar
4096
$ echo REPLACED-BY-RENAME > lower/2024/tmpx && mv lower/2024/tmpx lower/2024/IMG_2.jpg.xmp   # atomic replace (new inode) directly in lower
$ rm lower/2023/old.jpg; echo ONLINE > lower/2024/ONLINE_ADDED.jpg
$ cat merged/2024/IMG_2.jpg.xmp   # by path, right after the replace
sidecar
$ cat merged/2023/old.jpg | wc -c   # file removed from lower, dentry was cached
4096
$ ls merged/2024 | tr '\n' ' '; ls merged/2023 | tr '\n' ' '
IMG_1.jpg IMG_2.jpg IMG_2.jpg.xmp IMG_3.jpg ONLINE_ADDED.jpg trip y $ stat -c '%n %s' merged/2024/ONLINE_ADDED.jpg
merged/2024/ONLINE_ADDED.jpg 7
$ echo 2 > /proc/sys/vm/drop_caches; cat merged/2024/IMG_2.jpg.xmp; cat merged/2023/old.jpg | wc -c; ls merged/2024 | tr '\n' ' '
REPLACED-BY-RENAME
cat: merged/2023/old.jpg: No such file or directory
0
IMG_1.jpg IMG_2.jpg IMG_2.jpg.xmp IMG_3.jpg ONLINE_ADDED.jpg trip y $ dmesg | grep -v 'EXT4-fs\|loop\|drop_caches'
```

**Verdict:** first run (nothing cached for the changed names): additions, in-place modification and removal were visible immediately. Second run (names looked up before): a file replaced by rename in lower still returned the **old** content, a file removed from lower was still readable (4096 bytes) although `ls` of its directory no longer listed it; after `echo 2 > /proc/sys/vm/drop_caches` the new state appeared. No dmesg output either way. Result depends on cache state = undefined, as the docs say.

## T14 - inotify

One process (`tools/inotify_probe.py`, inotify_simple) watches `merged/2024`, `upper/2024` and `lower/2024` simultaneously and performs the actions.

```
$ python3 tools/inotify_probe.py lab/t14
ACTION: create new file THROUGH MERGED
    [upper ] CREATE                       via_merged_new.jpg
    [merged] CREATE                       via_merged_new.jpg
    [upper ] MODIFY                       via_merged_new.jpg
    [merged] MODIFY                       via_merged_new.jpg
    [merged] CLOSE_WRITE                  via_merged_new.jpg
    [upper ] CLOSE_WRITE                  via_merged_new.jpg
ACTION: append to lower file THROUGH MERGED (copy-up)
    [upper ] ATTRIB|ISDIR                 
    [upper ] CREATE                       IMG_1.jpg
    [upper ] ATTRIB|ISDIR                 
    [upper ] MODIFY                       IMG_1.jpg
    [merged] MODIFY                       IMG_1.jpg
    [merged] CLOSE_WRITE                  IMG_1.jpg
    [upper ] CLOSE_WRITE                  IMG_1.jpg
ACTION: chmod lower file THROUGH MERGED (copy-up)
    [upper ] CREATE                       IMG_2.jpg
    [upper ] ATTRIB|ISDIR                 
    [upper ] ATTRIB                       IMG_2.jpg
    [merged] ATTRIB                       IMG_2.jpg
ACTION: rename lower file THROUGH MERGED
    [upper ] CREATE                       IMG_3.jpg
    [upper ] ATTRIB|ISDIR                 
    [upper ] MOVED_FROM                   IMG_3.jpg
    [upper ] MOVED_TO                     IMG_3_renamed.jpg
    [merged] MOVED_FROM                   IMG_3.jpg
    [merged] MOVED_TO                     IMG_3_renamed.jpg
ACTION: delete lower file THROUGH MERGED (whiteout)
    [upper ] MOVED_TO                     IMG_2.jpg.xmp
    [merged] DELETE                       IMG_2.jpg.xmp
ACTION: create file DIRECTLY IN UPPER
    [upper ] CREATE                       direct_in_upper.jpg
    [upper ] MODIFY                       direct_in_upper.jpg
    [upper ] CLOSE_WRITE                  direct_in_upper.jpg
ACTION: create file DIRECTLY IN LOWER
    [lower ] CREATE                       direct_in_lower.jpg
    [lower ] MODIFY                       direct_in_lower.jpg
    [lower ] CLOSE_WRITE                  direct_in_lower.jpg
```

**Verdict:** a watch on the merged dir fires for all changes made through merged (CREATE, MODIFY, CLOSE_WRITE, ATTRIB, MOVED_FROM/TO, DELETE) and for **none** made directly in upper or lower. A watch on the upper dir sees every merged-side change as it materialises in upper: copy-up = CREATE (+ATTRIB), delete = `MOVED_TO <name>` (the whiteout is moved in from the workdir).

## T15 - unprivileged / container-like mounts

(A) root in `unshare -Urm` without userxattr, (B) with `-o userxattr`, (C) uid 65534 in `unshare -Urm` with userxattr, (D) uid 65534 plain mount, (E) root without CAP_SYS_ADMIN, (F) upperdir on an overlay mount, (G) xattr-whiteout format in a lower layer.

```
ACTIONS run inside each namespace = cd $C; rm merged/2024/IMG_1.jpg; echo rc_delete=$?; rm -r merged/2024/trip; mkdir merged/2024/trip; echo rc_recreate_dir=$?; echo EDIT >> merged/2024/IMG_2.jpg; echo rc_append=$?; python3 -c "import os; os.rename(\"merged/2024/IMG_3.jpg\",\"merged/2024/IMG_3_ren.jpg\")"; echo rc_rename=$?; ech ...[cut]
=== (A) root -> unshare -Urm (new user+mount namespace, uid 0 mapped to 0), WITHOUT userxattr
$ unshare -Urm bash -c 'cat /proc/self/uid_map; mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work $C/merged; echo mount_rc=$?; grep " $C/merged " /proc/mounts | grep -o "uuid=[a-z]*"; cd $C; rm merged/2024/IMG_1.jpg; echo rc_delete=$?; rm -r merged/2024/trip; mkdir merged/2024/trip; echo rc_recreate ...[cut]
         0          0          1
mount_rc=0
uuid=null
rc_delete=0
rm: cannot remove 'merged/2024/trip': Input/output error
mkdir: cannot create directory 'merged/2024/trip': File exists
rc_recreate_dir=1
rc_append=0
rc_rename=0
rc_new=0
merged/2024: IMG_2.jpg IMG_2.jpg.xmp IMG_3_ren.jpg NEW.jpg trip   merged/2024/trip: 
--- upper as seen from the host afterwards:
dir        drwxr-xr-x      4096 nlink=3 ino=852642  .  -
dir        drwxr-xr-x      4096 nlink=3 ino=852657  2024  -
chr(0,0)   c---------         0 nlink=4 ino=852658  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=852660  2024/IMG_2.jpg  -
chr(0,0)   c---------         0 nlink=1 ino=852662  2024/IMG_3.jpg  -
reg        -rw-r--r--      4096 nlink=1 ino=852661  2024/IMG_3_ren.jpg  -
reg        -rw-r--r--         2 nlink=1 ino=852663  2024/NEW.jpg  -
dir        drwxr-xr-x      4096 nlink=2 ino=852659  2024/trip  -
chr(0,0)   c---------         0 nlink=4 ino=852658  2024/trip/a.jpg  -
chr(0,0)   c---------         0 nlink=4 ino=852658  2024/trip/b.jpg  -
LOWER: byte-identical + same mode/mtime/ino
$ dmesg | grep -i overlay
[dmesg] overlayfs: failed to set xattr on upper
[dmesg] overlayfs: ...falling back to uuid=null.
[dmesg] overlayfs: try mounting with 'userxattr' option
=== (B) root -> unshare -Urm, WITH -o userxattr
$ unshare -Urm bash -c 'mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work,userxattr $C/merged; echo mount_rc=$?; grep " $C/merged " /proc/mounts | grep -o userxattr; cd $C; rm merged/2024/IMG_1.jpg; echo rc_delete=$?; rm -r merged/2024/trip; mkdir merged/2024/trip; echo rc_recreate_dir=$?; echo EDIT ...[cut]
mount_rc=0
userxattr
rc_delete=0
rc_recreate_dir=0
rc_append=0
rc_rename=0
rc_new=0
merged/2024: IMG_2.jpg IMG_2.jpg.xmp IMG_3_ren.jpg NEW.jpg trip   merged/2024/trip: 
--- upper as seen from the host afterwards:
dir        drwxr-xr-x      4096 nlink=3 ino=852665  .  user.overlay.impure="y" user.overlay.uuid="0x60678cbc29..."
dir        drwxr-xr-x      4096 nlink=3 ino=852680  2024  user.overlay.impure="y" user.overlay.origin=""
chr(0,0)   c---------         0 nlink=2 ino=852681  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=852683  2024/IMG_2.jpg  user.overlay.origin=""
chr(0,0)   c---------         0 nlink=1 ino=852685  2024/IMG_3.jpg  -
reg        -rw-r--r--      4096 nlink=1 ino=852684  2024/IMG_3_ren.jpg  user.overlay.origin=""
reg        -rw-r--r--         2 nlink=1 ino=852686  2024/NEW.jpg  -
dir        drwxr-xr-x      4096 nlink=2 ino=852682  2024/trip  user.overlay.opaque="y"
LOWER: byte-identical + same mode/mtime/ino
$ dmesg | grep -i overlay
=== (C) genuinely unprivileged user (nobody, uid 65534) -> unshare -Urm, WITH -o userxattr
$ setpriv --reuid=65534 --regid=65534 --clear-groups unshare -Urm bash -c 'id -u; cat /proc/self/uid_map; mount -t overlay overlay -o lowerdir=$C/lower,upperdir=$C/upper,workdir=$C/work,userxattr $C/merged; echo mount_rc=$?; cd $C; rm merged/2024/IMG_1.jpg; echo rc_delete=$?; rm -r merged/2024/trip; mkdir merged/2024/trip; echo  ...[cut]
0
         0      65534          1
mount_rc=0
rc_delete=0
rc_recreate_dir=0
rc_append=0
rc_rename=0
rc_new=0
merged/2024: IMG_2.jpg IMG_2.jpg.xmp IMG_3_ren.jpg NEW.jpg trip   merged/2024/trip: 
--- upper as seen from the host afterwards:
dir        drwxr-xr-x      4096 nlink=3 ino=852689  .  user.overlay.impure="y" user.overlay.uuid="0x6dd7404c0d..."
dir        drwxr-xr-x      4096 nlink=3 ino=852704  2024  user.overlay.impure="y" user.overlay.origin=""
chr(0,0)   c---------         0 nlink=2 ino=852705  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=852707  2024/IMG_2.jpg  user.overlay.origin=""
chr(0,0)   c---------         0 nlink=1 ino=852709  2024/IMG_3.jpg  -
reg        -rw-r--r--      4096 nlink=1 ino=852708  2024/IMG_3_ren.jpg  user.overlay.origin=""
reg        -rw-r--r--         2 nlink=1 ino=852710  2024/NEW.jpg  -
dir        drwxr-xr-x      4096 nlink=2 ino=852706  2024/trip  user.overlay.opaque="y"
$ dmesg | grep -i overlay
=== (D) same unprivileged user WITHOUT a user namespace (plain mount)
$ setpriv --reuid=65534 --regid=65534 --clear-groups mount -t overlay overlay -o lowerdir=lab/t15c/lower,upperdir=lab/t15c/upper,workdir=lab/t15c/work,userxattr lab/t15c/merged; echo mount_rc=$?
mount: lab/t15c/merged: must be superuser to use mount.
       dmesg(1) may have more information after failed mount system call.
mount_rc=32
=== (E) root WITHOUT CAP_SYS_ADMIN (stand-in for Docker's default capability set), no userns
$ capsh --drop=cap_sys_admin -- -c 'mount -t overlay overlay -o lowerdir=lab/t15e/lower,upperdir=lab/t15e/upper,workdir=lab/t15e/work lab/t15e/merged; echo mount_rc=$?'
mount: lab/t15e/merged: permission denied.
       dmesg(1) may have more information after failed mount system call.
mount_rc=32
$ capsh --drop=cap_sys_admin -- -c 'unshare -Urm bash -c "mount -t overlay overlay -o lowerdir=lab/t15e/lower,upperdir=lab/t15e/upper,workdir=lab/t15e/work,userxattr lab/t15e/merged; echo mount_in_userns_rc=\$?; ls lab/t15e/merged"'
mount_in_userns_rc=0
2023
2024
=== (F) upperdir located on another overlayfs (= container rootfs on overlay2 without a volume)
$ mount -t overlay overlay -o lowerdir=lab/t15f/merged/inner/l,upperdir=lab/t15f/merged/inner/u,workdir=lab/t15f/merged/inner/w lab/t15f/merged/inner/m; echo mount_rc=$?
mount: lab/t15f/merged/inner/m: wrong fs type, bad option, bad superblock on overlay, missing codepage or helper program, or other error.
       dmesg(1) may have more information after failed mount system call.
mount_rc=32
$ dmesg | grep -i overlay
[dmesg] overlay: filesystem on lab/t15f/merged/inner/u not supported as upperdir
$ mount -t overlay overlay -o lowerdir=lab/t15f/merged/2024,upperdir=lab/t15f/outer/u,workdir=lab/t15f/outer/w lab/t15f/outer/m; echo 'overlay-as-LOWER mount_rc='$?; ls lab/t15f/outer/m | head -3
overlay-as-LOWER mount_rc=0
IMG_1.jpg
IMG_2.jpg
IMG_2.jpg.xmp
=== (G) can the kernel READ the alternative xattr-whiteout format (regular 0-byte file + overlay.whiteout xattr in a dir marked overlay.opaque=x) in a lower layer?
$ python3 tools/dumpupper.py lab/t15g/mid
dir        drwxr-xr-x      4096 nlink=3 ino=852775  .  -
dir        drwxr-xr-x      4096 nlink=2 ino=852776  2024  trusted.overlay.opaque="x"
reg        -rw-r--r--         0 nlink=1 ino=852777  2024/IMG_1.jpg  trusted.overlay.whiteout=""
$ mount -t overlay overlay -o lowerdir=lab/t15g/mid:lab/t15g/lower,upperdir=lab/t15g/upper,workdir=lab/t15g/work lab/t15g/merged; echo mount_rc=$?; ls lab/t15g/merged/2024
mount_rc=0
IMG_2.jpg
IMG_2.jpg.xmp
IMG_3.jpg
trip
$ dmesg | grep -i overlay
```

**Verdict:** (A) mount succeeds but falls back (`failed to set xattr on upper`, `uuid=null`, 'try mounting with userxattr'): deletes/appends/renames work, no xattrs at all are written and `rm -r` of a lower directory fails with **EIO** (`rm: cannot remove 'merged/2024/trip': Input/output error`), so the following `mkdir` fails too - not usable for the design. (B)/(C) with `userxattr` everything works, also for a genuinely unprivileged uid: whiteouts are still char devices 0:0 (creating them is permitted for overlayfs), all markers are `user.overlay.*`, `origin` is empty. (D) plain unprivileged mount: refused. (E) root without CAP_SYS_ADMIN: `permission denied`; via a new user namespace it works (no seccomp filter active here). (F) `overlay: filesystem on ... not supported as upperdir` - upper/work cannot be on overlayfs; overlay as **lower** is accepted. (G) the kernel honours the alternative whiteout format (0-byte regular file with `overlay.whiteout` inside a dir marked `overlay.opaque="x"`) when it finds it in a lower layer; it never wrote that format itself in any test.

## T16 - filesystem matrix

Loop devices work. Smoke test per combination: mount, delete lower file (check char dev in upper), overwrite, new file, rename file across dirs, `rm -r` + `mkdir` of a lower dir, lower unchanged.

```
mkfs tools present: mkfs.bfs mkfs.cramfs mkfs.ext2 mkfs.ext3 mkfs.ext4 mkfs.minix 
kernel filesystems: nodev tmpfs nodev devtmpfs ext4 nodev fuse xfs btrfs 
--- backends:
low_ext4 ext4 rw,relatime
low_ext4ro ext4 ro,relatime
low_tmpfs tmpfs rw,relatime,size=65536k
low_robind ext4 ro,relatime,discard,nobarrier,no_prefetch_block_bitmaps,resv_strict,resuid=65534,resgid=65534
up_ext4 ext4 rw,relatime
up_tmpfs tmpfs rw,relatime,size=65536k
low_fuse fuse ro,nosuid,nodev,relatime,user_id=0,group_id=0,default_permissions,allow_other
up_fuse fuse rw,nosuid,nodev,relatime,user_id=0,group_id=0,default_permissions,allow_other
$ touch lab/t16/low_ext4ro/d/x; touch lab/t16/low_robind/d/x; touch lab/t16/low_fuse/d/x
touch: cannot touch 'lab/t16/low_ext4ro/d/x': Read-only file system
touch: cannot touch 'lab/t16/low_robind/d/x': Read-only file system
touch: cannot touch 'lab/t16/low_fuse/d/x': Read-only file system
--- matrix (smoke: mount, delete lower file, overwrite lower file, new file, rename lower file, rm -r + mkdir dir):
lower=ext4-loop-rw     upper=ext4-loop delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ext4-loop-ro-mount upper=ext4-loop delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ro-bind-mount    upper=ext4-loop delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=tmpfs            upper=ext4-loop delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=FUSE-ro-passthrough upper=ext4-loop delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=ext4-loop-rw     upper=tmpfs  delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ext4-loop-ro-mount upper=tmpfs  delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ro-bind-mount    upper=tmpfs  delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=tmpfs            upper=tmpfs  delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=FUSE-ro-passthrough upper=tmpfs  delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=ext4-loop-rw     upper=rootfs-ext4 delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ext4-loop-ro-mount upper=rootfs-ext4 delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=ro-bind-mount    upper=rootfs-ext4 delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[29] | dmesg: 
lower=tmpfs            upper=rootfs-ext4 delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=FUSE-ro-passthrough upper=rootfs-ext4 delete=ok(chr0:0) overwrite=ok new=ok rename=ok rmdir+mkdir=ok lower=unchanged | xattr on copied-up file: trusted.overlay.origin[33] | dmesg: 
lower=ext4-loop-rw     upper=FUSE   MOUNT FAILED: mount: lab/t16/merged: wrong fs ty | dmesg: overlayfs: upper fs needs to support d_type.;overlayfs: upper fs does not support tmpfile.;overlayfs: upper fs does not support RENAME_WHITEOUT.;overlayfs: upper fs missing required features.;
--- FUSE lower + userxattr inside unshare -Urm (container-like):
$ unshare -Urm bash -c 'mount -t overlay overlay -o lowerdir=$X/low_fuse/d,upperdir=$X/up_ext4/u,workdir=$X/up_ext4/w,userxattr $X/merged; echo mount_rc=$?; rm $X/merged/2024/IMG_1.jpg; echo EDIT >> $X/merged/2024/IMG_2.jpg; ls $X/merged/2024 | tr "\n" " "'
mount_rc=0
IMG_2.jpg IMG_2.jpg.xmp IMG_3.jpg trip $ python3 tools/dumpupper.py lab/t16/up_ext4/u
dir        drwxr-xr-x      4096 nlink=3 ino=12  .  user.overlay.impure="y" user.overlay.uuid="0xfe6a1f83ff..."
dir        drwxr-xr-x      4096 nlink=2 ino=14  2024  user.overlay.impure="y" user.overlay.origin=""
chr(0,0)   c---------         0 nlink=2 ino=15  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=16  2024/IMG_2.jpg  user.overlay.origin=""
--- FUSE lower: st_ino before/after copy-up/after remount (root, default options, upper=ext4-loop)
lower(fuse): low_fuse/d/2024/IMG_1.jpg:st_dev=2d:st_ino=851990
before copy-up: merged/2024/IMG_1.jpg:st_dev=31:st_ino=851990
after copy-up:  merged/2024/IMG_1.jpg:st_dev=31:st_ino=851990
after remount:  merged/2024/IMG_1.jpg:st_dev=30:st_ino=15
reg        -rw-------      4096 nlink=1 ino=15  2024/IMG_1.jpg  trusted.overlay.origin="0x00fb210081..."
--- cleanup check:
0
0
```

**Verdict:** all 15 runnable combinations pass with identical upper representation; no dmesg output. A read-only lower (ro mount, ro bind mount, ro FUSE) was sufficient for every operation - nothing needed write access to lower. Upper on the FUSE passthrough is rejected (`upper fs needs to support d_type`, `does not support tmpfile`, `does not support RENAME_WHITEOUT`, `missing required features`). With the FUSE lower the origin xattr is written but cannot be resolved after remount: the copied-up file changes st_dev/st_ino (851990 -> 15). xfs, btrfs, NFS, SMB: not run (see top).

## T17 - read performance sanity

50 MiB file, 1 MiB reads, `drop_caches` before each cold run; then copy-up cost.

```
lower/big.bin      cold(run 1)  52428800 bytes in 0.0212 s = 2356 MB/s
merged/big.bin     cold(run 1)  52428800 bytes in 0.0277 s = 1808 MB/s
lower/big.bin      cold(run 2)  52428800 bytes in 0.0255 s = 1960 MB/s
merged/big.bin     cold(run 2)  52428800 bytes in 0.0230 s = 2178 MB/s
lower/big.bin      cold(run 3)  52428800 bytes in 0.0206 s = 2425 MB/s
merged/big.bin     cold(run 3)  52428800 bytes in 0.0234 s = 2140 MB/s
lower/big.bin      warm  52428800 bytes in 0.0070 s = 7109 MB/s
merged/big.bin     warm  52428800 bytes in 0.0065 s = 7686 MB/s
lower/big.bin      warm  52428800 bytes in 0.0071 s = 7083 MB/s
merged/big.bin     warm  52428800 bytes in 0.0069 s = 7298 MB/s
--- copy-up cost of the 50 MB file (cold cache): chmod through merged
$ time chmod 600 merged/big.bin

real	0m0.053s
user	0m0.000s
sys	0m0.022s
$ sync; echo 3 > /proc/sys/vm/drop_caches; time cp lower/big.bin lab/t17/plain_copy.bin   # reference: plain cp of the same file

real	0m0.032s
user	0m0.000s
sys	0m0.019s
merged/big.bin     cold, after copy-up (served from upper)  52428800 bytes in 0.0192 s = 2600 MB/s
```

**Verdict:** no measurable difference between reading through merged and directly from lower (differences are within run-to-run noise). Copy-up of 50 MiB cold: 0.05 s vs 0.03 s for a plain `cp` on this (very fast, virtual) disk - on a NAS the copy-up time is the network read time of the file.

## classify_upper.py

`python3 classify_upper.py --lower <master> --upper <app-upper> [--pretty] [--short-hashes]` - stdlib only, read-only. Output: JSON with `summary`, `warnings`, `changes[]`. Types: `delete`, `delete_dir`, `opaque_dir`, `modified`, `metadata_only`, `new_file`, `new_dir`, `rename`, `rename_dir`, `stale_whiteout`, `other`. Handles char-device whiteouts and xattr whiteouts, `trusted.overlay.*` and `user.overlay.*`, `opaque`, `redirect`, `metacopy`. Rename detection: whiteout + new file with the sha256 of the lower file at the whited-out path; whole-dir rename when a new dir has the identical file tree as a whited-out lower dir; files moved out of a deleted dir are reported as `rename` with `source_in_deleted_dir`. `copied_up` = file carries an origin xattr (false on `modified` means delete + recreate).

Limits seen: a file that is renamed **and** edited shows up as `delete` + `new_file`; as non-root the `trusted.*` markers are unreadable (scenario 8: the opaque dir is missed, a warning is emitted) - run the classifier as root or use `userxattr` mounts.

Scenario 1 actions (through merged): `rm 2024/IMG_1.jpg`; `echo EDIT >> 2024/IMG_2.jpg`; `chmod 600 2024/IMG_3.jpg`; setxattr `user.rating` on `2023/old.jpg`; open `2024/IMG_2.jpg.xmp` r+ without writing; new `2024/IMG_3.jpg.xmp`; `mkdir 2025` + `2025/upload.jpg`; `mv 2024/trip/a.jpg 2023/a_moved.jpg`; `mv 2022/album/p1.jpg 2023/p1_rescued.jpg; rm -r 2022/album`; `mv 2024/trip 2024/trip_2024`.

```
### scenario 1: mixed app activity, default mount options
$ python3 tools/dumpupper.py lab/mixed/upper
dir        drwxr-xr-x      4096 nlink=6 ino=852034  .  trusted.overlay.impure="y" trusted.overlay.uuid="0x7ee3aef2db..."
dir        drwxr-xr-x      4096 nlink=2 ino=852068  2022  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852059  2023  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=3 ino=852055  2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..."
dir        drwxr-xr-x      4096 nlink=2 ino=852063  2025  -
chr(0,0)   c---------         0 nlink=4 ino=852056  2022/album  -
reg        -rw-r--r--      4096 nlink=1 ino=852066  2023/a_moved.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--      4096 nlink=1 ino=852060  2023/old.jpg  trusted.overlay.origin="0x00fb1d0001..." user.rating="5"
reg        -rw-r--r--      2048 nlink=1 ino=852070  2023/p1_rescued.jpg  trusted.overlay.origin="0x00fb1d0001..."
chr(0,0)   c---------         0 nlink=4 ino=852056  2024/IMG_1.jpg  -
reg        -rw-r--r--      4101 nlink=1 ino=852057  2024/IMG_2.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--         8 nlink=1 ino=852061  2024/IMG_2.jpg.xmp  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-------      4096 nlink=1 ino=852058  2024/IMG_3.jpg  trusted.overlay.origin="0x00fb1d0001..."
reg        -rw-r--r--         7 nlink=1 ino=852062  2024/IMG_3.jpg.xmp  -
chr(0,0)   c---------         0 nlink=4 ino=852056  2024/trip  -
dir        drwxr-xr-x      4096 nlink=2 ino=852069  2024/trip_2024  -
reg        -rw-r--r--      4096 nlink=1 ino=852494  2024/trip_2024/b.jpg  -
reg        -rw-r--r--      1000 nlink=1 ino=852064  2025/upload.jpg  -
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: ["chardev-0:0"]
warnings: []
summary: {"delete_dir": 2, "rename": 3, "metadata_only": 3, "delete": 1, "modified": 1, "new_file": 2, "new_dir": 2}
  {"type": "delete_dir", "path": "2022/album", "whiteout": "chardev-0:0", "lower_files": {"p1.jpg": "6bd5674f3871", "p2.jpg": "7511a366bc91", "p3.jpg": "c4fbef6097c1"}, "files_moved_elsewhere": ["2022/album/p1.jpg"], "files_really_deleted": 2}
  {"type": "rename", "path": "2023/a_moved.jpg", "from": "2024/trip/a.jpg", "sha256": "5cb5c08739bf", "size": 4096, "copied_up": true, "source_in_deleted_dir": "2024/trip"}
  {"type": "metadata_only", "path": "2023/old.jpg", "changed": ["xattr:user.rating"], "sha256": "bbb224f9d4b1", "copied_up": true}
  {"type": "rename", "path": "2023/p1_rescued.jpg", "from": "2022/album/p1.jpg", "sha256": "6bd5674f3871", "size": 2048, "copied_up": true, "source_in_deleted_dir": "2022/album"}
  {"type": "delete", "path": "2024/IMG_1.jpg", "whiteout": "chardev-0:0", "lower_sha256": "7cf1e8a7a297", "size": 4096}
  {"type": "modified", "path": "2024/IMG_2.jpg", "lower_sha256": "8ddb895c0896", "upper_sha256": "ecb898c8fa0c", "lower_size": 4096, "upper_size": 4101, "copied_up": true, "metadata_changed": ["mtime"]}
  {"type": "metadata_only", "path": "2024/IMG_2.jpg.xmp", "changed": [], "sha256": "51e4a9174e12", "copied_up": true}
  {"type": "metadata_only", "path": "2024/IMG_3.jpg", "changed": ["mode"], "sha256": "6fe73361f7ba", "copied_up": true}
  {"type": "new_file", "path": "2024/IMG_3.jpg.xmp", "sha256": "a042d3c4d947", "size": 7, "copied_up": false}
  {"type": "delete_dir", "path": "2024/trip", "whiteout": "chardev-0:0", "lower_files": {"a.jpg": "5cb5c08739bf", "b.jpg": "39db1e393476"}, "files_moved_elsewhere": ["2024/trip/a.jpg", "2024/trip/b.jpg"], "files_really_deleted": 0}
  {"type": "new_dir", "path": "2024/trip_2024"}
  {"type": "rename", "path": "2024/trip_2024/b.jpg", "from": "2024/trip/b.jpg", "sha256": "39db1e393476", "size": 4096, "copied_up": false, "source_in_deleted_dir": "2024/trip"}
  {"type": "new_dir", "path": "2025"}
  {"type": "new_file", "path": "2025/upload.jpg", "sha256": "b9f9da3cbe81", "size": 1000, "copied_up": false}
LOWER: byte-identical + same mode/mtime/ino

### scenario 2: same activity with -o redirect_dir=on
$ python3 tools/dumpupper.py lab/mixed/upper | grep -i 'trip\|redirect'
chr(0,0)   c---------         0 nlink=1 ino=852069  2024/trip  -
dir        drwxr-xr-x      4096 nlink=2 ino=852065  2024/trip_2024  trusted.overlay.impure="y" trusted.overlay.origin="0x00fb1d0001..." trusted.overlay.redirect="trip"
chr(0,0)   c---------         0 nlink=1 ino=852067  2024/trip_2024/a.jpg  -
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: ["chardev-0:0"]
warnings: []
summary: {"delete_dir": 1, "rename": 2, "metadata_only": 3, "delete": 1, "modified": 1, "new_file": 2, "rename_dir": 1, "new_dir": 1}
  {"type": "delete_dir", "path": "2022/album", "whiteout": "chardev-0:0", "lower_files": {"p1.jpg": "2667d9876cf2", "p2.jpg": "bb9e08bce580", "p3.jpg": "938423f29ef4"}, "files_moved_elsewhere": ["2022/album/p1.jpg"], "files_really_deleted": 2}
  {"type": "rename", "path": "2023/a_moved.jpg", "from": "2024/trip/a.jpg", "sha256": "62b96758ddba", "size": 4096, "copied_up": true}
  {"type": "metadata_only", "path": "2023/old.jpg", "changed": ["xattr:user.rating"], "sha256": "6fe2850cb9b2", "copied_up": true}
  {"type": "rename", "path": "2023/p1_rescued.jpg", "from": "2022/album/p1.jpg", "sha256": "2667d9876cf2", "size": 2048, "copied_up": true, "source_in_deleted_dir": "2022/album"}
  {"type": "delete", "path": "2024/IMG_1.jpg", "whiteout": "chardev-0:0", "lower_sha256": "e51fe576fd7a", "size": 4096}
  {"type": "modified", "path": "2024/IMG_2.jpg", "lower_sha256": "2ddcbf63bbe5", "upper_sha256": "bfdd3eabfc1b", "lower_size": 4096, "upper_size": 4101, "copied_up": true, "metadata_changed": ["mtime"]}
  {"type": "metadata_only", "path": "2024/IMG_2.jpg.xmp", "changed": [], "sha256": "51e4a9174e12", "copied_up": true}
  {"type": "metadata_only", "path": "2024/IMG_3.jpg", "changed": ["mode"], "sha256": "114ae6f5fc87", "copied_up": true}
  {"type": "new_file", "path": "2024/IMG_3.jpg.xmp", "sha256": "a042d3c4d947", "size": 7, "copied_up": false}
  {"type": "rename_dir", "path": "2024/trip_2024", "from": "2024/trip", "via": "redirect-xattr", "source_exists_in_lower": true}
  {"type": "new_dir", "path": "2025"}
  {"type": "new_file", "path": "2025/upload.jpg", "sha256": "e65387855ef5", "size": 1000, "copied_up": false}

### scenario 3: T15(B) upper written inside a user namespace with -o userxattr (user.overlay.* xattrs)
overlay_xattr_namespaces_seen: ["user.overlay"]
whiteout_representations_seen: ["chardev-0:0"]
warnings: []
summary: {"delete": 1, "modified": 1, "rename": 1, "new_file": 1, "opaque_dir": 1}
  {"type": "delete", "path": "2024/IMG_1.jpg", "whiteout": "chardev-0:0", "lower_sha256": "eceade5a7d49", "size": 4096}
  {"type": "modified", "path": "2024/IMG_2.jpg", "lower_sha256": "6f4d9e5a54fa", "upper_sha256": "f9c57719e5f6", "lower_size": 4096, "upper_size": 4101, "copied_up": true, "metadata_changed": ["mtime"]}
  {"type": "rename", "path": "2024/IMG_3_ren.jpg", "from": "2024/IMG_3.jpg", "sha256": "cb0b75ad06b7", "size": 4096, "copied_up": true}
  {"type": "new_file", "path": "2024/NEW.jpg", "sha256": "a4fb621495a0", "size": 2, "copied_up": false}
  {"type": "opaque_dir", "path": "2024/trip", "hidden_lower_files": {"a.jpg": "95c937471c52", "b.jpg": "6816a084e086"}, "files_moved_elsewhere": [], "files_really_deleted": 2}

### scenario 4: T15(G) layer using xattr whiteouts (regular 0-byte file + overlay.whiteout)
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: ["xattr"]
warnings: []
summary: {"delete": 1}
  {"type": "delete", "path": "2024/IMG_1.jpg", "whiteout": "xattr", "lower_sha256": "e69083499929", "size": 4096}

### scenario 5: T12(b) stale whiteout (lower file already removed)
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: ["chardev-0:0"]
warnings: []
summary: {"stale_whiteout": 1}
  {"type": "stale_whiteout", "path": "2024/IMG_1.jpg", "whiteout": "chardev-0:0"}

### scenario 6: T3 metacopy=on upper (metadata-only copy-up of the 50 MB file)
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: []
warnings: []
summary: {"metadata_only": 1}
  {"type": "metadata_only", "path": "big.bin", "changed": ["mode"], "metacopy": true, "copied_up": true}

### scenario 7: T8 delete + recreate (file and directory)
overlay_xattr_namespaces_seen: ["trusted.overlay"]
whiteout_representations_seen: []
warnings: []
summary: {"modified": 1, "opaque_dir": 1, "new_file": 1}
  {"type": "modified", "path": "2024/IMG_1.jpg", "lower_sha256": "7d19c1a014f0", "upper_sha256": "808162cc7f46", "lower_size": 4096, "upper_size": 10, "copied_up": false, "metadata_changed": ["mtime"]}
  {"type": "opaque_dir", "path": "2024/trip", "hidden_lower_files": {"a.jpg": "8cd2c064ff55", "b.jpg": "21d2ccfa349a"}, "files_moved_elsewhere": [], "files_really_deleted": 2}
  {"type": "new_file", "path": "2024/trip/new.jpg", "sha256": "a4fb621495a0", "size": 2, "copied_up": false}

### scenario 8: classifier run as unprivileged user on a default (trusted.*) upper
warnings: ['not running as root: trusted.overlay.* xattrs (opaque/redirect/metacopy) are not readable']
summary: {'modified': 1, 'new_file': 1}
```

## run_tests.sh

Re-runnable version of T1-T12 (`PASS`/`FAIL`/`INFO` lines, exit 1 on FAIL, cleans up after itself). Knobs: `BASE`, `LOWER_PARENT` (point it at the NFS mount), `UPPER_PARENT`, `OVL_OPTS`, `BIG_MB`, `KEEP`.

Default run on this machine:

```
INFO  PRE  kernel 6.18.44-fc-v5705, uid=0, OVL_OPTS=''
INFO  PRE  lower parent fs: ext2/ext3 (lab/runtests/pgo-test-3501.lower)   upper parent fs: ext2/ext3 (lab/runtests/pgo-test-3501.upper)
INFO  PRE  overlay module defaults: attrcopy=Y check_copy_up=N erofs_attrs=Y fast=Y fsync_ordered=Y index=N metacopy=N nfs_export=N redirect_always_follow=N redirect_dir=N redirect_max=256 shortcuts=Y xino_auto=N 
PASS  PRE  overlay mount works with this lower/upper combination
INFO  PRE  effective mount options: rw,relatime,lowerdir=<L>/PRE,upperdir=<U>/PRE/upper,workdir=<U>/PRE/work,uuid=on
PASS  T1  deleted file is gone from merged view
PASS  T1  upper holds only a whiteout marker for it
INFO  T1  whiteout looks like: character special file rdev=0:0 size=0
PASS  T1  lower file still present
PASS  T1  lower layer byte-identical (content, mode, size, mtime)
PASS  T2  overwrite: new content lives in upper
PASS  T2  append: upper copy = lower bytes + appended tail
PASS  T2  lower layer byte-identical (content, mode, size, mtime)
PASS  T3  chmod: metadata-only change copies the WHOLE file up (50 MiB, identical content) in 0.045 s
PASS  T3  lower layer byte-identical (content, mode, size, mtime)
PASS  T3  utimes: metadata-only change copies the WHOLE file up (50 MiB, identical content) in 0.042 s
PASS  T3  lower layer byte-identical (content, mode, size, mtime)
PASS  T3  setxattr: metadata-only change copies the WHOLE file up (50 MiB, identical content) in 0.053 s
PASS  T3  lower layer byte-identical (content, mode, size, mtime)
PASS  T4  rename(2) of a lower file within a directory succeeds
PASS  T4  rename(2) of a lower file across directories succeeds
PASS  T4  old names are whiteouts in upper
PASS  T4  new names are full copies in upper (rename = copy-up + whiteout)
INFO  T4  rename of the 50 MiB lower file took 0.053 s (cost = full copy from lower)
INFO  T4  origin xattr on renamed file: trusted.overlay.origin=0x00fb1d000192ffffe6acd0481d85a7bf417
PASS  T4  lower layer byte-identical (content, mode, size, mtime)
PASS  T5  rename(2) of a lower directory returns EXDEV (redirect_dir off)
PASS  T5  mv falls back to copy+delete and succeeds
PASS  T5  upper: whiteout at old dir name
PASS  T5  upper: new dir holds full copies of the files
INFO  T5  copied files carry origin xattr: no (plain new files -> rename only detectable by content hash)
PASS  T5  lower layer byte-identical (content, mode, size, mtime)
PASS  T5r  with redirect_dir=on rename(2) of a lower directory succeeds
PASS  T5r  upper dir carries a redirect xattr and no file copies
INFO  T5r  trusted.overlay.redirect=trip  (NOTE: redirect_dir makes offline lower changes unsupported)
PASS  T5r  lower layer byte-identical (content, mode, size, mtime)
PASS  T6  new file, new sidecar and new directory exist only in upper
PASS  T6  new files carry no origin xattr (distinguishable from copy-ups)
PASS  T6  sidecar creation did not copy up the photo next to it
PASS  T6  lower layer byte-identical (content, mode, size, mtime)
PASS  T7  rm -r of a directory with lower files succeeds
PASS  T7  upper holds ONE whiteout for the whole directory (no per-file markers)
PASS  T7  lower layer byte-identical (content, mode, size, mtime)
PASS  T8  recreated file: plain regular file in upper, whiteout replaced
PASS  T8  recreated file has no origin xattr (looks like 'modified', not like a copy-up)
PASS  T8  recreated directory is marked opaque and hides the lower files
PASS  T8  lower layer byte-identical (content, mode, size, mtime)
PASS  T9  read-only open does not copy up
PASS  T9  O_RDWR open WITHOUT a write already copies the file up (identical content -> classifier must hash)
PASS  T9  lower layer byte-identical (content, mode, size, mtime)
INFO  T10  st_dev:st_ino lower=fe00:852345 merged-before=2b:852345 after-copy-up=2b:852345 after-remount=2b:852345
PASS  T10  file st_ino/st_dev unchanged by copy-up (same mount)
PASS  T10  copied-up file keeps st_ino/st_dev across umount+remount
PASS  T10  untouched lower file keeps st_ino/st_dev across remount
INFO  T10  directory st_ino same after remount (2b:852342) - not guaranteed when layers are on different filesystems and xino is off
PASS  T11  remount after offline lower change + upper cleanup succeeds
PASS  T11  merged listing is exactly the expected set
PASS  T11  offline-added files readable with correct content
PASS  T11  ingested file now served from lower with identical content
PASS  T11  pending modification (still in upper) is still served
PASS  T11  applied delete stays deleted
PASS  T11  view is still fully writable (append to offline-added file, delete another)
PASS  T11  every file in merged is readable
PASS  T11  no overlayfs messages in dmesg during the refresh cycle
PASS  T12a  (a) lower file deleted offline, upper copy-up left behind: file STAYS VISIBLE (served from upper) -> service must purge upper entries when it deletes in lower
PASS  T12b  (b) stale whiteout (name gone from lower) is invisible and harmless by itself
PASS  T12b  (b) ...but it HIDES a new lower file that later re-uses the name -> stale whiteouts must be removed
PASS  T12c  (c) lower file replaced offline, nothing in upper: merged shows the NEW lower content
PASS  T12c2  (c2) lower file replaced offline while upper holds a (metadata-only) copy-up: merged serves the STALE upper copy, new master version is hidden
PASS  T12d  (d) opaque upper dir hides files added offline to the same lower dir
----
SUMMARY  pass=59 fail=0 info=11   (kernel 6.18.44-fc-v5705, lower fs ext2/ext3, upper fs ext2/ext3, opts '')
```

Variants (PASS lines removed): inside `unshare -Urm` with `OVL_OPTS=userxattr`; lower on the FUSE passthrough; upper on tmpfs; different filesystems with `xino=on`:

```
##### A: unshare -Urm + OVL_OPTS=userxattr
INFO  PRE  kernel 6.18.44-fc-v5705, uid=0, OVL_OPTS='userxattr'
INFO  PRE  effective mount options: rw,relatime,lowerdir=<L>/PRE,upperdir=<U>/PRE/upper,workdir=<U>/PRE/work,uuid=on,userxattr
INFO  T1  whiteout looks like: character special file rdev=0:0 size=0
INFO  T4  rename of the 50 MiB lower file took 0.065 s (cost = full copy from lower)
INFO  T4  origin xattr on renamed file: user.overlay.origin=
INFO  T5  copied files carry origin xattr: no (plain new files -> rename only detectable by content hash)
INFO  T5r  mount with redirect_dir=on not possible here (conflicts with OVL_OPTS='userxattr'?) - skipped
INFO  T10  st_dev:st_ino lower=fe00:852707 merged-before=2b:852707 after-copy-up=2b:852707 after-remount=2b:852717
FAIL  T10  copied-up file st_ino/st_dev NOT stable across remount: 2b:852707 -> 2b:852717 (origin file handle not usable: userxattr-in-userns or lower fs without file handles)
INFO  T10  directory st_ino same after remount (2b:852704) - not guaranteed when layers are on different filesystems and xino is off
INFO  T11  dmesg not readable - kernel messages not checked
----
SUMMARY  pass=54 fail=1 info=12   (kernel 6.18.44-fc-v5705, lower fs ext2/ext3, upper fs ext2/ext3, opts 'userxattr')
##### B: lower on FUSE passthrough (stand-in for a remote fs), upper on loop ext4
INFO  PRE  kernel 6.18.44-fc-v5705, uid=0, OVL_OPTS=''
INFO  PRE  effective mount options: rw,relatime,lowerdir=<L>/PRE,upperdir=<U>/PRE/upper,workdir=<U>/PRE/work,uuid=on
INFO  T1  whiteout looks like: character special file rdev=0:0 size=0
INFO  T4  rename of the 50 MiB lower file took 0.125 s (cost = full copy from lower)
INFO  T4  origin xattr on renamed file: trusted.overlay.origin=0x00fb2100810000000000000000000000000
INFO  T5  copied files carry origin xattr: no (plain new files -> rename only detectable by content hash)
INFO  T5r  trusted.overlay.redirect=trip  (NOTE: redirect_dir makes offline lower changes unsupported)
INFO  T10  st_dev:st_ino lower=2c:852971 merged-before=2f:852971 after-copy-up=2f:852971 after-remount=2e:114
FAIL  T10  copied-up file st_ino/st_dev NOT stable across remount: 2f:852971 -> 2e:114 (origin file handle not usable: userxattr-in-userns or lower fs without file handles)
INFO  T10  directory st_ino same after remount (2d:3) - not guaranteed when layers are on different filesystems and xino is off
----
SUMMARY  pass=58 fail=1 info=11   (kernel 6.18.44-fc-v5705, lower fs fuseblk, upper fs ext2/ext3, opts '')
##### C: lower on loop ext4, upper on tmpfs
INFO  PRE  kernel 6.18.44-fc-v5705, uid=0, OVL_OPTS=''
INFO  PRE  effective mount options: rw,relatime,lowerdir=<L>/PRE,upperdir=<U>/PRE/upper,workdir=<U>/PRE/work,uuid=on
INFO  T1  whiteout looks like: character special file rdev=0:0 size=0
INFO  T4  rename of the 20 MiB lower file took 0.025 s (cost = full copy from lower)
INFO  T4  origin xattr on renamed file: trusted.overlay.origin=0x00fb1d0001e3149459cb7c4117996fc7266
INFO  T5  copied files carry origin xattr: no (plain new files -> rename only detectable by content hash)
INFO  T5r  trusted.overlay.redirect=trip  (NOTE: redirect_dir makes offline lower changes unsupported)
INFO  T10  st_dev:st_ino lower=701:128 merged-before=2f:128 after-copy-up=2f:128 after-remount=2f:128
INFO  T10  directory st_ino same after remount (2d:3) - not guaranteed when layers are on different filesystems and xino is off
----
SUMMARY  pass=59 fail=0 info=11   (kernel 6.18.44-fc-v5705, lower fs ext2/ext3, upper fs tmpfs, opts '')
##### D: lower on loop ext4, upper on loop ext4 (different filesystems), xino=on
INFO  PRE  kernel 6.18.44-fc-v5705, uid=0, OVL_OPTS='xino=on'
INFO  PRE  effective mount options: rw,relatime,lowerdir=<L>/PRE,upperdir=<U>/PRE/upper,workdir=<U>/PRE/work,uuid=on,xino=on
INFO  T1  whiteout looks like: character special file rdev=0:0 size=0
INFO  T4  rename of the 50 MiB lower file took 0.077 s (cost = full copy from lower)
INFO  T4  origin xattr on renamed file: trusted.overlay.origin=0x00fb1d0001e3149459cb7c4117996fc7266
INFO  T5  copied files carry origin xattr: no (plain new files -> rename only detectable by content hash)
INFO  T5r  trusted.overlay.redirect=trip  (NOTE: redirect_dir makes offline lower changes unsupported)
INFO  T10  st_dev:st_ino lower=701:128 merged-before=2d:8589934720 after-copy-up=2d:8589934720 after-remount=2d:8589934720
INFO  T10  directory st_ino same after remount (2d:8589934717) - not guaranteed when layers are on different filesystems and xino is off
INFO  T11  dmesg: overlayfs: "xino" feature enabled using 32 upper inode bits.;overlayfs: "xino" feature enabled using 32 upper inode bits.;
----
SUMMARY  pass=58 fail=0 info=12   (kernel 6.18.44-fc-v5705, lower fs ext2/ext3, upper fs ext2/ext3, opts 'xino=on')
```

The only FAIL lines are the inode-stability checks of T10 in the userns and FUSE-lower runs - all T11/T12 refresh checks pass in all four variants.

## Open points for the VM / production setup
* Run `LOWER_PARENT=<dir on the NFS/SMB mount> UPPER_PARENT=<local dir> ./run_tests.sh` on the real mount: mount acceptance, T10 (file handles over NFS), copy-up throughput (T3/T4 timings), T11/T12.
* Repeat inside the real container type (Docker with/without `--cap-add SYS_ADMIN`, unprivileged LXC): only namespaces/capabilities were emulated here.
* xfs and btrfs as upper fs were not tested.
* Refresh needs umount/mount of the overlay: how the app containers survive that (bind-mount propagation, restart) was not part of this lab.
* Decide how to treat no-op copy-ups (T3/T9): they occupy upper space until the service removes them, and removing them is itself an upper change that needs the umount window.
