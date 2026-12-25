# rclone (SFTP) as the master mount

23 December 2026, kernel 7.0.0-56, rclone 1.76.1, own SFTP server on loopback, synthetic files.
Setup: `lab/setup/21-rclone.sh`. Scripts: `lab/tests/block-a/rclone_*`. Not run with Immich or PhotoPrism here; that
followed the same day, with the complete option set: `../2026-12-23-live/RESULTS.md` section 7.

**Verdict:** an overlay view on an rclone mount works, but not with rclone's default options: they break the view
after ten minutes. With the options below it works, and changes reach a running container in about 0.2 to 0.4 s
after photogrepo is told. Two weak points stay: files that somebody else makes larger on the NAS are served cut
off until the refresh, and the rw mount needs one specific mode.

## Recommended options

| Side | Options | Why |
|---|---|---|
| read (lower of the views) | `--read-only --allow-other --default-permissions --dir-cache-time 87600h --attr-timeout 0s --uid U --gid G --umask 022 --contimeout 5s --timeout 10s --low-level-retries 2 --rc --rc-addr unix://<socket> --rc-no-auth` | never forget the directory cache by itself; no old file sizes after a refresh; ownership the app needs; errors instead of hanging; refresh by `rc`. The socket must sit in a directory only root can enter |
| write (service only) | `--allow-other --default-permissions --vfs-cache-mode off --dir-cache-time 100ms` | errors reach the writer; name checks see the NAS. **Corrected: this said `0s`, which hangs** as soon as two programs use the mount (`../2026-12-23-live/p6b-rw-hang.log`) |

The parts were tested in different scripts, not all in one mount. U is the app's uid on the host (container uid
plus the start of the container's range in an unprivileged LXC, for example 1001000).
Without `--allow-other` Docker on the host still works, an LXC container does not.

## 1 Overlay on rclone (`1-*.log`)

| Lower | T1 to T12 |
|---|---|
| one mount, cache mode off or writes | 58 pass, 1 fail (T10, inode number after copy-up, as on every network lower) |
| separate ro mount, default options | the new directory is not visible, the script cannot start (stale listing) |
| ro mount with `--dir-cache-time 0s --attr-timeout 0s` | 23 fail, mostly "Stale file handle" |

A Docker volume of type overlay works, also when the rclone mount lacks `allow_other`. Sequential read about
165 MB/s through rclone, 1.4 GB/s on the disk itself.

## 2 Ownership (`2-ownership.log`, `2b-default-permissions.log`)

| Mount shows | App uid 0, Docker | App uid 1000, Docker | uid 0, unprivileged LXC | uid 1000, unprivileged LXC |
|---|---|---|---|---|
| root:root 0755/0644 (default) | works | every write refused | every write refused | every write refused |
| `--uid/--gid` of the app | works | works | works | works |

This answers question 4: the owner on the NAS does not matter with rclone, the mount options decide.

**The raw rw mount protects nothing by default.** rclone shows root:root 0644, but the kernel does not enforce it:
uid 1000 on the host and every user in the unprivileged container could create, overwrite and delete master files.
With `--default-permissions` all of that is refused. The option has no side effect on the overlay, with or without
`--uid/--gid`.

## 3 Freshness

**A mounted view breaks when rclone forgets its directory cache** (`3a-why.log`, `3a-dircache.log`), although
nothing changed on the NAS. The same path gets a new FUSE node number (0x3, then 0x4), the kernel drops the entry
and the overlay answers "Stale file handle" until it is mounted again. rclone forgets at twice `--dir-cache-time`.

| Variant | View |
|---|---|
| defaults (5 min) | fine after 330 s; first error after 603 s of steady use; also broken when idle or held open for 660 s |
| `--dir-cache-time 87600h`, with `--attr-timeout` 1s or 0s | fine after 660 s |
| `--dir-cache-time 10s` alone, with `mount2`, cache mode full, `--use-server-modtime`, a bind mount, or `rclone serve nfs` | broken |
| `--dir-cache-time 10s --attr-timeout 1h` | does not break, but serves cut-off files after an edit |
| fuse-overlayfs instead of the kernel overlay | does not break, but stays stale after changes |
| rclone 1.60.1 (Ubuntu package) | files cannot be read through the overlay at all (I/O error) |

rclone has no option for stable node numbers. SFTP has no change notification either ("poll-interval is not
supported by this remote").

**Refresh methods** (`3b-freshness-*.md`): 8 operations x 7 view states = 56 cells, changed while the view is mounted.

| Method | Right |
|---|---|
| nothing | only paths never read, edits of the same size, and paths where the app's own version hides the change |
| `rc vfs/refresh` of the changed directories | all but 6 cells: "Stale file handle" where a path was deleted, renamed or moved on the NAS and the app has its own changes on it or below it |
| `rc vfs/forget` or SIGHUP on a mounted view | breaks the view |
| **`vfs/refresh`, then swap the overlay** (`--attr-timeout 0s`) | 56 of 56, changed on the NAS or through a second mount, and in 5 of 5 repetitions |
| **`vfs/refresh`, then `drop_caches=2`** (`--attr-timeout 0s`) | 56 of 56, and in 5 of 5 repetitions |
| new rclone process per generation, then swap | 56 of 56, and in 5 of 5 repetitions |

**In a running container** (`3c-swap.log`, 12 changes each, app reads and uploads all the time):

| Method | Change to view | Right at the first look | rclone memory |
|---|---|---|---|
| refresh + swap, `--attr-timeout 0s` | 0.20 to 0.44 s | 12 of 12 | 92 MB, one process |
| refresh + `drop_caches=2`, `--attr-timeout 0s` | 0.12 to 0.24 s | 12 of 12 | 92 MB, one process |
| new rclone process + swap | 0.59 to 1.13 s | 12 of 12 | 177 MB, two processes while files are held open |
| refresh + swap or drop, default `--attr-timeout 1s` | 0.11 to 0.43 s | 2 and 4 of 12: the grown file was cut off | 92 MB |
| SIGHUP + swap | 0.30 to 0.53 s | 6 of 12, errors later | 93 MB |

No upload line was lost and the app's own delete and edit always won. The matrix alone did not show the cut-off
reads, because its first look came more than a second after the refresh.
A file held open across a change of that same file ended in an I/O error with every refresh method, because
rclone reads by path; with a new process it kept the old content in this run and failed in an earlier one.

**Until the refresh, a file replaced on the NAS is unsafe to read** (`3d-cutoff.log`): larger new file: a cut-off
piece of it, without an error (one byte more: I/O error); same size: the new file; smaller: I/O error. Cache mode
full serves the complete old file if it was read before; if not, a larger file is cut off and a smaller one hangs
the reader. A cut-off photo can thus end up in an app's index.

**Cost with 20000 files in 400 directories** (`3e-scale.log`): recursive refresh 1.8 s the first time, 0.5 s
afterwards, so a periodic check for foreign changes is cheap. A full `find` with sizes through the view takes
8 s, 10 s with `--attr-timeout 0s`. rclone used 118 MB.

## 4 Writing to the master

`reconcile.py` of aa2f49a on the rw mount as it is (`4-reconcile.log`, `4b-writeback.log`):

| Cache mode | Result |
|---|---|
| off | stops at the second journal line: a file cannot be appended to. Nothing leaves the write layer |
| writes (5 s write-back) | **unsafe.** Files leave the write layer before they are on the NAS. rclone killed and its cache lost: new photos and journal gone |
| writes, `--vfs-write-back 0s` | **unsafe.** A failed upload is reported as success at write, fsync, close and rename, the queue shows 0, and it is retried only after rclone starts again |

**Safe paths** (`4c-safe-write.log`). Rule: temporary name, read back and hash, rename, only then remove from the
write layer. 12 trials each with SIGKILL at a random time: of the writer, the SFTP server or the mount (4 each) for the
first two, of the writer or the server (6 each) for the last two, which use no mount:

| Writer | 7 files, 101 MB | Violations |
|---|---|---|
| **`reconcile.py` unchanged**, cache mode off, `state/` on local disk, the other directories as symlinks to the mount | 3.7 s | 0 of 12 |
| own small writer on the same mount | 3.3 s | 0 of 12 |
| `sftp` put with fsync, get, rename without overwriting | 12.9 s | 0 of 12 |
| `rclone copyto`, `cat`, `moveto` | 17.2 s | 0 of 12 |

After every fault a second run finished the work, with no temporary files left. The two last ones start a new
connection per step. Reading back through the mount does reach the NAS: damage made on the NAS disk after the
write was noticed (`4d-checks.log`).

**Name check:** with the default directory cache the rw mount did not see a file somebody else had just put under
the same name, and the rename overwrote it. With `--dir-cache-time 0s` the check sees it (use `100ms`, see the correction above). A small gap between
check and rename remains; only `sftp rename -l` refuses to overwrite by itself.

Smallest change to the reconciler: none in the logic. It needs the layout above, better as a `--state DIR` option
than as symlinks, and local backup of `state/`, since the journal is then no longer on the NAS.

## 5 Failures (`5-failure.log`)

| Event | View |
|---|---|
| rclone killed | everything "Stale file handle", also the app's own files. Starting rclone again does not help, restarting the container does |
| SFTP server away, default timeouts | access hangs (no answer in 60 s), fine 5 s after it returns |
| same, short timeouts | listing, own files and writes work, reading from the NAS gives an I/O error; heals by itself |
| container start, mount missing, `lowerdir` below the mount point | start refused |
| same, `lowerdir` is the mount point | **starts with an empty library** |
| automount point as `lowerdir`, not mounted yet | start refused |
| directory below the automount point | triggers the mount, works |
| automount idle timeout | the mount goes away, the view keeps working on the old rclone process; the next access starts a second one, so a refresh sent to the new one would not reach the view |

So: `lowerdir` always a directory below the mount point, and no idle timeout for a mount that carries a view.

## What `cycle.sh` or a live swap needs

1. Fixed read mount with the options above, checked before every start; its `rc` socket known to the service.
2. After every change to the master: `rc vfs/refresh` with the changed directories (old and new parent), then the
   swap from `lab/tests/live/swapview.py`, or `drop_caches=2`. In `cycle.sh`, with the views unmounted, the
   refresh alone replaces `CACHE_SYNC=drop`.
3. Foreign changes: `rc vfs/refresh recursive=true` on a timer, compare, then the same step.
4. Changed files should get a new name in the master instead of replacing one under the old name.
5. Containers restarted when rclone was restarted.

The two standing test mounts `/mnt/pglab/rclone-ro` and `rclone-rw` use rclone's defaults, not these options. A view
on them breaks after about ten minutes.

## Not run

- One mount with the complete recommended option set.
- The full cycle with Immich and PhotoPrism on rclone; whether their file watchers survive a swap on rclone.
- An SFTP server that hangs instead of dying; power loss of the NAS after rename (only `sftp put -f` asks for fsync).
- Other rclone versions than 1.76.1 and 1.60.1, other backends than SFTP, rclone running inside the container.
- `--dir-cache-time 87600h` for longer than 11 minutes.
- Real network latency. All times are from loopback.

One matrix log was overwritten before the pause and one repetition block was cut by a time limit; both were run again,
and the logs here are the final runs.
