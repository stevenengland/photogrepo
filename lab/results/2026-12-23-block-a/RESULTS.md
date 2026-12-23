# Block A: overlayfs over NFS, SMB, ext4, xfs and btrfs

Host: Ubuntu 26.04, kernel 7.0.0-56, one VM. The NAS is simulated on the same VM: three disk images
(ext4, xfs, btrfs) exported by the kernel NFS server (v4.2 and v3) and by Samba (SMB 3.1.1), mounted back
through loopback. Scripts: `lab/setup/`, `lab/tests/block-a/`. Everything below was run here; raw output is
in this folder.

Limits of this setup: client and server share one kernel and one page cache budget, there is no network
latency, and the "NAS" is knfsd and Samba, not a Synology. Timing numbers do not transfer to the real NAS.

## 1. Matrix: `run_tests.sh` on every lower and upper combination

`run_matrix.sh` ran the cloud lab's `overlay/run_tests.sh` (59 checks, T1 to T12) 88 times. Each
combination ran twice: with the distribution's default overlay options and with
`xino=off,index=off,metacopy=off,redirect_dir=off`. Per-run numbers: `matrix.md` (table), `matrix.tsv`,
`logs/*.log`.

| Lower (master) | Upper (write layer) | Runs | Runs without FAIL | Failing checks |
|---|---|---|---|---|
| local ext4, xfs, btrfs | local ext4, xfs, btrfs | 18 | 18 | none |
| NFS v4.2 (rw export) | local ext4, xfs, btrfs | 18 | 0 | T10 in all 18; "lower changed" in 7 |
| NFS v3 (rw export) | local ext4, xfs, btrfs | 18 | 0 | T10 in all 18 |
| SMB 3.1.1 (rw share) | local ext4, xfs, btrfs | 18 | 0 | T10 in all 18; "lower changed" in 12 |
| NFS v4.2 read-only + root_squash, master changed through a second rw mount | local | 3 | 0 | T10, T11, T12c |
| NFS v4.2 read-only + root_squash, master changed on the NAS disk | local | 3 | 0 | T10, T11, T12c |
| SMB read-only share, master changed through the rw share | local | 3 | 0 | T10, T11, T12c; "lower changed" in 2 |
| SMB read-only share, master changed on the NAS disk | local | 3 | 0 | T10, T11, T12c |
| local ext4 | NFS v4.2, NFS v3, SMB | 3 | 0 | mount refused |
| NFS v4.2 | tmpfs | 1 | 0 | T10 |

All functional checks (delete, delete of directories, rename, chmod, metadata edit, new files, the cleanup
rules for the write layer, T1 to T9) pass on every lower and every local upper. Three kinds of FAIL remain.

### 1.1 T10: inode number of a copied-up file is not stable (67 runs, every network lower)

A file that gets copied up changes its `st_ino` across a remount of the view. Kernel log on mount:

- NFS: `overlayfs: null uuid in non-single lower fs ... falling back to xino=off,index=off,nfs_export=off`
- SMB: `overlayfs: fs on '...' does not support file handles, falling back to xino=off`

Verdict: confirmed property of network lowers, not fixable by mount options. It concerns only files an app
modified in place (copy-up). Neither Immich nor PhotoPrism did that in blocks C and D for normal use.
Consequence for the design: nothing may identify files in the view by inode number.

### 1.2 "lower layer CHANGED" (55 occurrences in T3 to T6): a test artifact, not a write to the master

The test compares a listing of the lower (including mtimes) before and after each step. On NFS v4 and SMB
it reported a change in the lower directory's mtime. `nfs-mtime-artifact/repro.sh` reproduces this without
overlayfs in 40 of 40 runs: right after the test's own `mkdir` through the rw mount, the client shows a
directory mtime about 10 ms away from the server's value until its attribute cache is refreshed. Content
digests of the lower never changed in any run.

Verdict: client attribute cache. overlayfs did not write to the lower. It did not occur on NFS v3.

### 1.3 T11 and T12c on read-only mounts: the view shows stale state after the master changed (12 of 12 runs)

T11 "applied delete stays deleted" and T12c "replaced lower file shows new content" fail whenever the
lower is a read-only NFS or SMB mount and the master is changed by another path (a second mount, or
directly on the NAS disk). This is the production topology: the view reads through a read-only mount, the
reconciler writes through another one. Section 2 examines it.

### 1.4 Upper on a network filesystem

Mount refused in all three runs, as expected. Kernel log: `upper fs does not support tmpfile`,
`upper fs does not support RENAME_WHITEOUT`, `upper fs missing required features`, `failed to set xattr on upper`.
Verdict: the write layer must be on a local filesystem. tmpfs works but is lost at reboot.

### 1.5 Distribution defaults differ from the cloud lab

`/sys/module/overlay/parameters` here: `xino_auto=Y`, `index=N`, `metacopy=N`, `redirect_dir=N`,
`redirect_always_follow=Y`. The cloud lab kernel had `xino_auto=N`. With defaults the kernel log shows
`"xino" feature enabled using N upper inode bits`. Explicit options make the mount independent of that.

## 2. Stale view after the master changes

`stale_lower.sh`: the view is used (caches warm) and unmounted, the master changes on the NAS (one file
deleted, one replaced by rename, one added), the overlay is mounted again. Shown is what the merged view
reports for (deleted file, replaced file, added file). Raw: `stale-lower.txt`, first run `stale-lower-run1.txt`.

| Lower mount | Between change and mount | Right after mount | After 5 s | After 65 s |
|---|---|---|---|---|
| NFS v4.2 default | nothing | still listed, ESTALE, visible | gone, ESTALE, visible | gone, ESTALE, visible |
| NFS v4.2 default | `drop_caches=3` | fresh | fresh | fresh |
| NFS v4.2 default | remount (other mounts of the export stay) | still listed, ESTALE | gone, ESTALE | gone, ESTALE |
| NFS v4.2 `actimeo=0` | nothing | fresh | fresh | fresh |
| NFS v4.2 `lookupcache=none` | nothing | fresh | fresh | fresh |
| NFS v4.2 `noac,lookupcache=none` | nothing | fresh | fresh | fresh |
| NFS v3 default | nothing | still listed, ESTALE | gone, ESTALE | fresh |
| NFS v3 default | `drop_caches=3` | fresh | fresh | fresh |
| NFS v3 default | remount | fresh | fresh | fresh |
| SMB default | nothing | still listed, OLD content | still listed, ESTALE | still listed, ESTALE |
| SMB default | `drop_caches=3` | still listed, OLD content | gone but in listing, ESTALE | gone but in listing, ESTALE |
| SMB default | remount (other mounts of the share stay) | still listed, OLD content | gone but in listing, ESTALE | gone but in listing, fresh content |
| SMB `actimeo=0` | nothing | still listed, ESTALE | gone but in listing, ESTALE | gone but in listing, fresh content |
| SMB `cache=none,actimeo=0` | nothing | still listed, OLD content | gone but in listing, ESTALE | gone but in listing, ESTALE |
| SMB `nohandlecache` | nothing | still listed, OLD content | gone but in listing, ESTALE | gone but in listing, ESTALE |
| SMB `nohandlecache,actimeo=0` | nothing | still listed, OLD content | gone but in listing, ESTALE | gone but in listing, ESTALE |

"ESTALE" means reading the replaced file fails with `Stale file handle`. "gone but in listing" means
`stat` on the deleted file fails while `ls` of the directory still names it.

In those runs the master was changed on the NAS disk, as a process on the NAS itself would do it.

### 2.1 The production topology: one client, a rw mount for the reconciler and a ro mount for the views

`stale_same_client.sh`, raw output `stale-same-client.txt`. The change goes through the client's own rw
NFS mount; the read-only mount is a separate superblock (different `st_dev`). Checked directly on the
read-only mount, without overlayfs.

| Read-only mount | Action after the change | At once | After 40 s |
|---|---|---|---|
| second mount of the same export, v4.2 | nothing | stale listing, OLD content | stale listing, OLD content |
| same | `drop_caches=2` | fresh | fresh |
| same | `drop_caches=3` | fresh | fresh |
| same | umount and mount of this mount | fresh | fresh |
| separate ro export of the same directory (as in the lab's app setup) | nothing | stale listing, OLD content | stale listing, OLD content |
| same | `drop_caches=2` | fresh | fresh |
| second mount, `actimeo=0` | nothing | stale listing, OLD content | stale listing, OLD content |
| second mount, `noac` | nothing | stale listing, OLD content | stale listing, OLD content |
| second mount, `lookupcache=none` | nothing | fresh | fresh |
| second mount, NFS v3 | nothing | fresh | fresh |
| second mount, v4.2, server with `fs.leases-enable=0` | nothing | fresh | fresh |

Verdict:

- With NFS v4 the read-only mount does **not** notice changes the same client made through its other
  mount. It serves the deleted file, the old content and the old listing, and it did so for as long as the
  test watched (40 s and 65 s). `actimeo=0` and `noac` do not cure it.
- It does not happen with NFS v3 and it does not happen when the server hands out no leases. The server
  listed 3 to 6 delegations before the change and 0 with leases off. That points to NFS v4 delegations,
  which the server does not recall for changes coming from the same client. This cause is my inference
  from these three observations, not something I traced in the protocol.
- `echo 2 > /proc/sys/vm/drop_caches`, a remount of the read-only mount, `lookupcache=none` or NFS v3
  each give a fresh view immediately.
- SMB: no tested client option and no cache drop gave a fresh view right after the mount. See 2.2.

Consequences for the design:

1. A refresh must end with an explicit step that makes the client forget the lower, and with a check that
   the view really shows the expected state before the app starts. The prototype's `cycle.sh` does both:
   `drop_caches=2` and a comparison of the view's listing with the listing computed from the master.
   The listing check does not detect a file whose content was replaced under the same name.
2. The combination "NFS v4 + default options + no cache step" silently shows deleted files as present and
   replaced files with old content. This is the single most important trap found in block A.
3. Not measured: the cost of `lookupcache=none` for an app that walks a large library, and `drop_caches`
   on a host with a large page cache.

### 2.2 SMB

In every run of `stale-lower.txt` SMB showed old content or a stale listing right after the mount, whatever
the client option, and `drop_caches` did not help. In those runs "remount" was not a real remount: the
lab's permanent mount of the same share kept the client's superblock alive.

`stale-lower-smb-exclusive.txt` repeats the default variant with that other mount removed:

| Between change and mount | Right after mount | After 5 s | After 65 s |
|---|---|---|---|
| nothing | still listed, OLD content | still listed, ESTALE | still listed, ESTALE |
| `drop_caches=3` | still listed, OLD content | still listed, ESTALE | still listed, ESTALE |
| umount and mount of the share (no other mount of it left) | fresh | fresh | fresh |

Verdict: on SMB only a complete unmount of the share gave a fresh view. Every mount of that share on the
client has to go, otherwise the client keeps its state. A view on an SMB lower therefore needs
"unmount the share, mount it again" as part of each refresh. The prototype's `cycle.sh` does not do that
yet; it was only run on NFS. Not tested: changes made through SMB from another host.

## 3. Files added to the master while a view is mounted (`live_add.sh`, `live-add.txt`)

A probe for criterion 6, one run per variant on a three-directory tree. The view was mounted and in use;
files were added to the master through the rw mount: in a directory that exists only in the master, in a
directory that also exists in the write layer, and in a new directory.

| Lower mount | New file readable by name | New file in the directory listing |
|---|---|---|
| NFS v4.2 default | at once, all three places | not at once; present after 45 s |
| NFS v4.2 default, then `drop_caches=2` | at once | at once |
| NFS v4.2 `lookupcache=none` | at once | not at once; present after 45 s |
| NFS v3 default | at once | at once |

No overlayfs message in the kernel log. Verdict: additions became visible in the mounted view without a
refresh, with the listing delayed by the NFS client's directory cache. The kernel documentation calls any
change to the lower of a mounted overlay undefined, so this is an observation on kernel 7.0, not a
guarantee. Deletes and replacements under a mounted view were not tried and are known to be unsafe
(section 2). Not tested: an app's reaction (Immich or PhotoPrism scan) to such additions, SMB.

## 4. What block A does not cover

- A real NAS (Synology), real network latency and a NAS reboot while the view is mounted: blocks H and I.
- Lower on NFS with Kerberos, SMB with multichannel, client kernels other than 7.0.
- Copy-up cost for large files: block F.
