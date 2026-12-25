# Alternatives to the kernel overlay, as far as tested

Scripts: `lab/tests/alternatives/`. Raw output: the `.log` files in this folder. These are short probes to
fill the comparison table in `docs/decision-app-integration.md`, not full test blocks.

## fuse-overlayfs 1.13 (`alt1-fuse-overlayfs.log`)

- As root over the read-only NFS lower: delete, directory delete, chmod and new files work. The write
  layer uses the same whiteout format (character device 0:0); the classifier reads it unchanged.
  Copy-ups carry `user.fuseoverlayfs.origin`.
- `rename(2)` of a lower directory fails with EXDEV, the same as the kernel overlay with `redirect_dir` off.
- The mounted view works in an unprivileged Docker container through a bind mount.
- As an ordinary user the mount is refused here: AppArmor profile `fusermount3` denies it for this mount
  point (kernel log in the file). Not pursued further.
- Read of a 300 MiB file, cold cache: NFS mount 884 MB/s, kernel overlay 971 MB/s, fuse-overlayfs 245 MB/s.
  `find` over the library: 0.12 s, 0.12 s, 0.72 s. Loopback NFS on one VM; the ratio matters, not the numbers.

Verdict: a working substitute where the kernel overlay cannot be mounted. It adds a user-space process to
every read (about a quarter of the throughput here) and gives no function the kernel overlay lacks.

## btrfs snapshot and ZFS clone as the app's view (`alt2-clones.log`)

- A writable btrfs snapshot or a ZFS clone of the master gives the app a complete, writable view. All
  actions work, **including the rename of a directory**. The master and its read-only snapshot stay
  unchanged. The clone uses space only for changes (ZFS: 102K used for an 18.4M view).
- What the app did can be read back without an app API: `btrfs send --no-data -p <snapshot>` piped to
  `btrfs receive --dump`, or `zfs diff`. Both report deletes, renames, new and modified files. They do not
  use the whiteout format, so the reconciler would need a second reader per filesystem.
- A snapshot can only be made where the master lives, by that filesystem. Through NFS the app host sees
  the snapshot as a directory but cannot create one.
- An overlay with a ZFS lower and a ZFS upper mounts and works (ZFS 2.4.1).

Verdict: confirmed as an optional accelerator for the case "apps run on the machine that holds the master,
and the master is on btrfs or ZFS". It cannot be the general solution (criterion 4).

## Own FUSE filesystem in the data path (`alt3-own-fuse.log`)

Not built. Measured only the floor cost with the cloud lab's read-only passthrough (Python, mfusepy):
301 MB/s against 1.3 GB/s for the kernel overlay on the same file, `find` 0.19 s against 0.07 s. When the
FUSE process is killed, every access to the view fails with `Transport endpoint is not connected` until
someone remounts.

Verdict: a live view (new photos appear without a refresh) would have to be written and maintained as a
filesystem, sits in the path of every read, and its crash takes the library away from the apps. The
numbers are for an unoptimised Python passthrough; a native implementation with kernel passthrough would
be faster. Not measured.

## Read-only mount without overlay (`alt4-readonly.log`, `alt4b-immich-ro-edit.log`)

Immich, external library on a read-only bind mount:

| Action | Result |
|---|---|
| Trash and empty trash | API answers 204 and 200, the asset is gone from Immich. The file stays. Log: `EROFS: read-only file system, unlink`. |
| Next library scan | The photo comes back as a new asset with a new id. |
| Description and rating | PUT answers 200 with the new values. 2 s later the asset shows the old values again. Log: one WARN, `Error writing exif data (...xmp)`. No error reaches the user. |

PhotoPrism with originals mounted read-only:

| Mode | Delete | Metadata edit | Upload |
|---|---|---|---|
| `PHOTOPRISM_READONLY=false` | API says "Permanently deleted", log `failed to delete`, photo back after the next index | works (YAML in storage) | upload accepted, import fails with HTTP 500 |
| `PHOTOPRISM_READONLY=true` | HTTP 403 "Feature disabled" | works | HTTP 403; features `upload` and `import` off |

Verdict: without a write layer both apps lose delete and upload, and Immich loses metadata edits
**silently**. An adapter would have to poll each app's API or database for intended deletes and edits
(for Immich there is nothing to poll after a permanent delete: the asset is gone from the database and
reappears on the next scan). This is the fallback only for an app whose view cannot be mounted at all.

## Not tested

- Docker volume plugins other than the built-in `local` driver.
- mergerfs, unionfs-fuse, bcachefs snapshots.
- A native (C or Rust) FUSE live view.
