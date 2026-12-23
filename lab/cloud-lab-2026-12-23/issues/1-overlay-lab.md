Lab run of 2026-12-23 in a throwaway cloud VM (kernel 6.18.44, root, 2 vCPU). 17 experiments on overlayfs as the per-app write layer over a read-only master repo. A re-runnable script reproduces T1-T12: 59 PASS, 0 FAIL on the lab machine (re-run twice).

**Result: the approach holds without any btrfs/ZFS feature, but the upper layer needs exact, per-path cleanup and the reconciler has to handle several non-obvious cases.**

## Kernel defaults observed

`index=N metacopy=N redirect_dir=N xino_auto=N nfs_export=N`. These defaults must stay: the kernel docs allow offline changes to the lower layer only while metacopy, index, xino and redirect_dir are unused.

## Findings

| Test | Observed | Consequence for the design |
|---|---|---|
| T1/T7 delete | Whiteout = char device 0:0. `rm -r` of a directory leaves ONE whiteout for the whole directory | Expand a directory whiteout to every lower file below it |
| T2 write/append | Whole file copied to upper, lower byte-identical | "Modified" = a full derived copy |
| T3 chmod / utimes / setxattr | Whole 50 MiB file copied up each time | Metadata-only touches cost a full read of the file (expensive on a network mount). Hash to recognise identical copies |
| T4 rename file | Full copy at the new name + whiteout at the old | Pair by sha256 to recognise renames |
| T5 rename directory | `rename(2)` returns EXDEV; `mv` falls back to copy + delete. `redirect_dir=on` makes it instant | Apps without the fallback fail. `redirect_dir` is not an option (forbids offline lower changes) |
| T6 new file/dir | Only in upper, no overlay xattrs | Easy ingest detection |
| T8 delete + recreate | File: plain file, no marker left. Directory: `opaque="y"` | Cannot be told apart from an overwrite; an opaque dir hides all lower content below it |
| T9 open `r+` without writing | Full copy-up anyway | Expect no-op copies in upper |
| T10 inode numbers | Stable on one fs. Not stable for directories across filesystems, and not for copied-up files in a user namespace or over a FUSE lower after remount | Never rely on inode numbers |
| T11 refresh cycle | umount, change lower, clean upper, mount: consistent view, no dmesg output | The offline refresh works |
| T12 leftovers | A leftover copy-up keeps a deleted file visible or hides a newer lower version. A stale whiteout hides a later file re-using the name. An opaque dir hides files added to lower. The kernel reports nothing | Clean the upper per path in the same window as each lower change, and self-check the merged view afterwards |
| T13 online lower change | Stale content, deleted file still readable, nothing in dmesg | Always umount, apply, mount |
| T14 inotify | A watch on merged sees only changes made via merged. A watch on upper sees them too | The service can watch the upper layer. Apps need a rescan after a refresh |
| T15 user namespace | `unshare -Urm` + `-o userxattr` works (also as uid 65534); markers become `user.overlay.*`. Without `userxattr`, `rm -r` fails with EIO. An upperdir that is itself on overlayfs is refused | Use `userxattr` in unprivileged containers; put upper/work on a real volume |
| T16 fs matrix | 15 of 15 combinations pass: upper on ext4 (loop), tmpfs, rootfs x lower on ext4 rw, read-only mount, read-only bind mount, tmpfs, read-only FUSE passthrough. Upper on FUSE is refused | No btrfs/ZFS dependency. A read-only lower is enough |
| T17 read speed | Reading through merged is as fast as reading lower directly | No measurable overhead |

## Not run in the lab

- xfs and btrfs as upper/lower (mkfs tools not installable there).
- NFS and SMB as lower (no kernel support in the lab VM; a FUSE passthrough was used as a stand-in, which is not the same).
- Real Docker and LXC (no daemon; emulated with `unshare` and dropped capabilities; seccomp/AppArmor not covered).
- Immich and PhotoPrism themselves (container registries were blocked).

## Assumptions vs. reality

1. Delete leaves only a marker: holds. Delete + recreate leaves no marker.
2. Writing copies the whole file up and leaves lower untouched: holds. Copy-up also fires on metadata changes, renames and a bare read-write open.
3. New files live only in upper: holds.
4. Offline lower changes plus a cleaned upper give a consistent view: holds only if the upper is cleaned exactly (T12).

## Lab artifacts (not in the repo yet)

`run_tests.sh` (T1-T12, knobs `LOWER_PARENT`, `UPPER_PARENT`, `OVL_OPTS`), `classify_upper.py` (emits delete / delete_dir / modified / metadata_only / new_file / new_dir / rename as JSON, handles char-device and xattr whiteouts in `trusted.*` and `user.*`), `RESULTS.md` with raw evidence.

Classifier limits: needs root for default mounts (otherwise opaque dirs are missed; it warns). A file that was renamed and then edited shows up as delete + new_file.
