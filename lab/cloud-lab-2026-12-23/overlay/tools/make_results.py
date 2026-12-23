#!/usr/bin/env python3
"""Assemble RESULTS.md from the raw logs in ../logs (evidence is included verbatim, only shortened)."""
import os, re, subprocess
LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(LAB, "logs")

def log(name, drop=(), maxlen=250, keep=None, head=None):
    out = []
    for line in open(os.path.join(LOGS, name), errors="replace").read().splitlines():
        line = line.replace(LAB + "/lab/", "lab/").replace(LAB + "/tools/", "tools/").replace(LAB + "/", "")
        line = re.sub(r'(overlay\.(?:origin|uuid))="0x([0-9a-f]{10})[0-9a-f]+"', r'\1="0x\2..."', line)
        line = re.sub(r'^\[\s*\d+\.\d+\] ', '[dmesg] ', line)
        if any(re.search(d, line) for d in drop): continue
        if keep and not any(re.search(k, line) for k in keep): continue
        if len(line) > maxlen: line = line[:maxlen] + " ...[cut]"
        out.append(line)
    if head: out = out[:head]
    return "```\n" + "\n".join(out) + "\n```\n"

params = " ".join("%s=%s" % (f, open("/sys/module/overlay/parameters/" + f).read().strip()) for f in sorted(os.listdir("/sys/module/overlay/parameters")))
kernel = os.uname().release
LS = (r"^total ", r"^[d-][rwx-]{9} ", r"^merged/2024(/trip)?:$", r"^$")

S = []
A = S.append
A(f"""# overlayfs as "writable view" of the master repo - lab results

Everything below was observed on this machine; nothing is taken from documentation unless marked *(docs)*.

| | |
|---|---|
| Kernel | `{kernel}` (Ubuntu 24.04 userland, root, 2 cores) |
| Backing fs of the lab | ext4 (root disk), plus loop-mounted ext4 images, tmpfs and a FUSE passthrough where stated |
| overlay module defaults | `{params}` |
| Effective default mount options | `rw,relatime,lowerdir=...,upperdir=...,workdir=...,uuid=on` (i.e. redirect_dir, metacopy, index, xino, nfs_export all off) |
| Tools | `getfattr`/`inotifywait`/`mkfs.xfs`/`mkfs.btrfs` could **not** be installed (`apt-get install` -> "Unable to locate package"). xattrs are shown with `tools/dumpupper.py` (python `os.listxattr`), inotify via `pip install inotify_simple`, FUSE via `pip install mfusepy` + system libfuse3 |

Layout of every case: `lab/<case>/{{lower,upper,work,merged}}`; synthetic lower = `2024/IMG_[1-3].jpg`, `2024/IMG_2.jpg.xmp`,
`2024/trip/{{a,b}}.jpg`, `2023/old.jpg` (4 KiB random each) and, where stated, `big.bin` (50 MiB).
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
| T16 fs matrix | all 15 combinations of upper {{ext4 loop, tmpfs, ext4 rootfs}} x lower {{ext4 rw, ext4 `-o ro`, ro bind mount, tmpfs, FUSE ro passthrough}} pass. upper on FUSE passthrough: mount refused. xfs/btrfs/NFS/SMB not testable here | no dependency on btrfs/ZFS features; read-only lower mounts are fine; upper needs a local fs with d_type, O_TMPFILE, RENAME_WHITEOUT, xattrs |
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
""")

def sec(title, what, body, verdict):
    A(f"\n## {title}\n\n{what}\n\n{body}\n**Verdict:** {verdict}\n")

sec("T1 - delete a lower file via merged", "`rm merged/2024/IMG_1.jpg`", log("t1.log"),
    "delete = one whiteout (character device 0:0, mode 000, size 0) at the same path in upper; the parent dir is created in upper with `trusted.overlay.origin`. The whiteout has nlink=2, and `work/work/` holds a char device `#c` with nlink=2 as well (a shared whiteout that is hardlinked; in T7 two whiteouts show the same inode number). Lower untouched.")
sec("T2 - overwrite (truncate+write) and append in place", "`echo NEWCONTENT > ...IMG_1.jpg` and `echo APPEND >> ...IMG_2.jpg`", log("t2.log"),
    "both produce a full regular file in upper carrying `trusted.overlay.origin`; the append case shows the copy-up (4096 lower bytes + 7 appended). Lower untouched.")
sec("T3 - metadata-only changes on a 50 MiB lower file", "Fresh case for each of `chmod 600`, `touch -d 2020-01-01`, `setxattr user.rating=5`; then once with `-o metacopy=on` for comparison.", log("t3.log"),
    "every metadata-only change copies the **whole** file to upper (52428800 bytes, 51200 KiB allocated, content identical to lower) - 0.06-0.11 s here on a fast local disk; on a network lower the cost is a full read of the file. With `metacopy=on` (which implicitly switched `redirect_dir=on`, see the two option lines) only 4 KiB + a `trusted.overlay.metacopy` xattr are written - but that mode is outside the 'offline changes allowed' configuration *(docs)*.")
sec("T4 - rename a lower file within a dir and across dirs", "`os.rename()` (plain rename(2)) for a 4 KiB file within `2024/`, another one `2024/ -> 2023/`, and the 50 MiB file.", log("t4.log"),
    "file renames work without EXDEV. Representation: full copy at the new name (with `overlay.origin` pointing to the lower inode) + whiteout at the old name. Cost = full copy-up (0.05 s for 50 MiB locally).")
sec("T5 - rename a lower DIRECTORY", "`os.rename('2024/trip','2024/trip_renamed')`, then `mv` under strace; repeated on a fresh case mounted with `-o redirect_dir=on`.", log("t5.log", drop=LS[:2]),
    "default: rename(2)/renameat2 fails with **EXDEV**; `mv` falls back to recursive copy + delete, which leaves a whiteout on the old directory and a brand-new directory whose files are plain copies **without** origin xattr (a rename is then only recognisable by content hash). With `redirect_dir=on` the rename succeeds instantly; upper gets an empty directory with `trusted.overlay.redirect=\"trip\"` plus a whiteout at the old name, no data copied.")
sec("T6 - new file, new sidecar next to a lower file, new directory", "", log("t6.log"),
    "new objects exist only in upper and carry no overlay xattr (no `origin`), so they are distinguishable from copy-ups. Creating `IMG_1.jpg.xmp` does not copy up `IMG_1.jpg`. Existing parent dirs appear in upper as dirs with `origin`.")
sec("T7 - delete a directory containing lower files", "`rm -r merged/2024/trip`; variant: remove the two files first, look at upper, then `rmdir`.", log("t7.log", drop=LS[:2]),
    "the end state is ONE whiteout named like the directory. Intermediate state (files removed, dir still there) is an upper dir with one whiteout per file - these whiteouts share one inode (nlink=3). A directory whiteout therefore means 'everything below this lower dir'.")
sec("T8 - delete a lower file, then recreate the same name", "Also for a directory: `rm -r trip && mkdir trip && echo n > trip/new.jpg`.", log("t8.log", drop=LS[:2]),
    "file: the whiteout is replaced by a plain regular file with **no** origin xattr (reads as 'modified'). Directory: upper dir with `trusted.overlay.opaque=\"y\"`; the lower files a.jpg/b.jpg are hidden.")
sec("T9 - open a lower file read-write without writing", "`open(path,'rb').read()` then `open(path,'r+b').close()`", log("t9.log"),
    "read-only open: nothing in upper. `O_RDWR` open without a single write: **full copy-up** (identical content, mtime preserved). Applications that open files r+ 'just in case' will fill upper with identical copies.")
sec("T10 - st_ino / st_dev stability", "(A) all layers on one fs; (B) lower on a loop-mounted ext4, upper on the root fs, default options and `xino=on`; (C) `userxattr` inside a user namespace and as real root. The FUSE-lower variant is in T16.", log("t10.log") + log("t10c.log"),
    "(A) same fs: merged shows the lower inode number, unchanged by copy-up and remount. (B) different fs, default: files keep st_ino (= lower ino) across copy-up and remount, but files report a different st_dev (2d) than directories (2b), and directory inode numbers are assigned per mount (`2024` was 3, then 4 after a remount with a different lookup order). (B) with `xino=on`: one st_dev, st_ino = lower ino + 2^33, stable for files and dirs (dmesg: `\"xino\" feature enabled using 32 upper inode bits`). (C1) userxattr inside a userns stores an **empty** origin (`user.overlay.origin=\"\"`): the copied-up file keeps its number until umount but shows the upper inode after remount. (C2) userxattr as real root stores a full origin and stays stable. Note: the kernel docs list xino among the features that make offline lower changes unsupported, so xino=on and the refresh cycle of T11 exclude each other *(docs, not tested)*.")
sec("T11 - refresh cycle (offline change of lower)", "App activity (delete IMG_1, new NEW_1, append to IMG_3) -> umount -> service adds files to lower, applies the delete (removes lower file + whiteout), ingests NEW_1 (copy to lower, remove from upper) -> remount with the same upper/work.", log("t11.log", drop=(r"^total ", r"^d[rwx-]{9} .* \.\.?$", r"^$")),
    "merged view is exactly lower + remaining upper: offline-added files visible with correct hashes, ingested file now served from lower, the still-pending modification of IMG_3 still served from upper, deleted file gone, view writable, all files readable, **no overlayfs line in dmesg**. The ingested file gets a new inode number (it is a different file now). Leftover empty upper dirs with stale `origin`/`impure` xattrs caused no problem.")
sec("T12 - edge cases of the refresh", "(a) lower file deleted offline, copy-up left in upper; (b) whiteout left for a vanished lower name, then a new lower file re-uses the name; (c) lower file replaced, upper has nothing; (c2) lower file replaced, upper holds a chmod copy-up; (d) opaque upper dir + files added to lower dir; (e) lower dir removed while upper has a whiteout and a copy-up inside.", log("t12.log", drop=(r"^total ", r"^d[rwx-]{9} .* \.\.?$")),
    "upper always wins and nothing is reported: (a) the file stays visible (served from upper, dangling origin); (b) a stale whiteout is invisible, but **hides** a later lower file with the same name; (c) new lower content is shown; (c2) the stale upper copy hides the new master version; (d) offline-added files are hidden by the opaque dir; (e) the directory survives with the upper content only. No dmesg output in any case.")
sec("T13 - forbidden online change of lower (information only)", "While mounted: add / modify / remove files directly in lower. Second run with warmed dentry cache and replace-by-rename.", log("t13.log") + log("t13b.log"),
    "first run (nothing cached for the changed names): additions, in-place modification and removal were visible immediately. Second run (names looked up before): a file replaced by rename in lower still returned the **old** content, a file removed from lower was still readable (4096 bytes) although `ls` of its directory no longer listed it; after `echo 2 > /proc/sys/vm/drop_caches` the new state appeared. No dmesg output either way. Result depends on cache state = undefined, as the docs say.")
sec("T14 - inotify", "One process (`tools/inotify_probe.py`, inotify_simple) watches `merged/2024`, `upper/2024` and `lower/2024` simultaneously and performs the actions.", log("t14.log"),
    "a watch on the merged dir fires for all changes made through merged (CREATE, MODIFY, CLOSE_WRITE, ATTRIB, MOVED_FROM/TO, DELETE) and for **none** made directly in upper or lower. A watch on the upper dir sees every merged-side change as it materialises in upper: copy-up = CREATE (+ATTRIB), delete = `MOVED_TO <name>` (the whiteout is moved in from the workdir).")
sec("T15 - unprivileged / container-like mounts", "(A) root in `unshare -Urm` without userxattr, (B) with `-o userxattr`, (C) uid 65534 in `unshare -Urm` with userxattr, (D) uid 65534 plain mount, (E) root without CAP_SYS_ADMIN, (F) upperdir on an overlay mount, (G) xattr-whiteout format in a lower layer.", log("t15.log", maxlen=330),
    "(A) mount succeeds but falls back (`failed to set xattr on upper`, `uuid=null`, 'try mounting with userxattr'): deletes/appends/renames work, no xattrs at all are written and `rm -r` of a lower directory fails with **EIO** (`rm: cannot remove 'merged/2024/trip': Input/output error`), so the following `mkdir` fails too - not usable for the design. (B)/(C) with `userxattr` everything works, also for a genuinely unprivileged uid: whiteouts are still char devices 0:0 (creating them is permitted for overlayfs), all markers are `user.overlay.*`, `origin` is empty. (D) plain unprivileged mount: refused. (E) root without CAP_SYS_ADMIN: `permission denied`; via a new user namespace it works (no seccomp filter active here). (F) `overlay: filesystem on ... not supported as upperdir` - upper/work cannot be on overlayfs; overlay as **lower** is accepted. (G) the kernel honours the alternative whiteout format (0-byte regular file with `overlay.whiteout` inside a dir marked `overlay.opaque=\"x\"`) when it finds it in a lower layer; it never wrote that format itself in any test.")
sec("T16 - filesystem matrix", "Loop devices work. Smoke test per combination: mount, delete lower file (check char dev in upper), overwrite, new file, rename file across dirs, `rm -r` + `mkdir` of a lower dir, lower unchanged.", log("t16.log", maxlen=330),
    "all 15 runnable combinations pass with identical upper representation; no dmesg output. A read-only lower (ro mount, ro bind mount, ro FUSE) was sufficient for every operation - nothing needed write access to lower. Upper on the FUSE passthrough is rejected (`upper fs needs to support d_type`, `does not support tmpfile`, `does not support RENAME_WHITEOUT`, `missing required features`). With the FUSE lower the origin xattr is written but cannot be resolved after remount: the copied-up file changes st_dev/st_ino (851990 -> 15). xfs, btrfs, NFS, SMB: not run (see top).")
sec("T17 - read performance sanity", "50 MiB file, 1 MiB reads, `drop_caches` before each cold run; then copy-up cost.", log("t17.log"),
    "no measurable difference between reading through merged and directly from lower (differences are within run-to-run noise). Copy-up of 50 MiB cold: 0.05 s vs 0.03 s for a plain `cp` on this (very fast, virtual) disk - on a NAS the copy-up time is the network read time of the file.")

A("\n## classify_upper.py\n\n`python3 classify_upper.py --lower <master> --upper <app-upper> [--pretty] [--short-hashes]` - stdlib only, read-only. Output: JSON with `summary`, `warnings`, `changes[]`. "
  "Types: `delete`, `delete_dir`, `opaque_dir`, `modified`, `metadata_only`, `new_file`, `new_dir`, `rename`, `rename_dir`, `stale_whiteout`, `other`. "
  "Handles char-device whiteouts and xattr whiteouts, `trusted.overlay.*` and `user.overlay.*`, `opaque`, `redirect`, `metacopy`. "
  "Rename detection: whiteout + new file with the sha256 of the lower file at the whited-out path; whole-dir rename when a new dir has the identical file tree as a whited-out lower dir; files moved out of a deleted dir are reported as `rename` with `source_in_deleted_dir`. "
  "`copied_up` = file carries an origin xattr (false on `modified` means delete + recreate).\n\n"
  "Limits seen: a file that is renamed **and** edited shows up as `delete` + `new_file`; as non-root the `trusted.*` markers are unreadable (scenario 8: the opaque dir is missed, a warning is emitted) - run the classifier as root or use `userxattr` mounts.\n\n"
  "Scenario 1 actions (through merged): `rm 2024/IMG_1.jpg`; `echo EDIT >> 2024/IMG_2.jpg`; `chmod 600 2024/IMG_3.jpg`; setxattr `user.rating` on `2023/old.jpg`; open `2024/IMG_2.jpg.xmp` r+ without writing; new `2024/IMG_3.jpg.xmp`; `mkdir 2025` + `2025/upload.jpg`; `mv 2024/trip/a.jpg 2023/a_moved.jpg`; `mv 2022/album/p1.jpg 2023/p1_rescued.jpg; rm -r 2022/album`; `mv 2024/trip 2024/trip_2024`.\n\n"
  + log("classify.log", maxlen=600))
A("\n## run_tests.sh\n\nRe-runnable version of T1-T12 (`PASS`/`FAIL`/`INFO` lines, exit 1 on FAIL, cleans up after itself). Knobs: `BASE`, `LOWER_PARENT` (point it at the NFS mount), `UPPER_PARENT`, `OVL_OPTS`, `BIG_MB`, `KEEP`.\n\nDefault run on this machine:\n\n"
  + log("run_tests_default.log") +
  "\nVariants (PASS lines removed): inside `unshare -Urm` with `OVL_OPTS=userxattr`; lower on the FUSE passthrough; upper on tmpfs; different filesystems with `xino=on`:\n\n"
  + log("run_tests_variants.log", drop=(r"overlay module defaults", r"lower parent fs")) +
  "\nThe only FAIL lines are the inode-stability checks of T10 in the userns and FUSE-lower runs - all T11/T12 refresh checks pass in all four variants.\n")
A("""
## Open points for the VM / production setup
* Run `LOWER_PARENT=<dir on the NFS/SMB mount> UPPER_PARENT=<local dir> ./run_tests.sh` on the real mount: mount acceptance, T10 (file handles over NFS), copy-up throughput (T3/T4 timings), T11/T12.
* Repeat inside the real container type (Docker with/without `--cap-add SYS_ADMIN`, unprivileged LXC): only namespaces/capabilities were emulated here.
* xfs and btrfs as upper fs were not tested.
* Refresh needs umount/mount of the overlay: how the app containers survive that (bind-mount propagation, restart) was not part of this lab.
* Decide how to treat no-op copy-ups (T3/T9): they occupy upper space until the service removes them, and removing them is itself an upper change that needs the umount window.
""")
open(os.path.join(LAB, "RESULTS.md"), "w").write("".join(S))
print("written", os.path.join(LAB, "RESULTS.md"))
