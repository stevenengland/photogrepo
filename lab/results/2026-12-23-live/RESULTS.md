# Live changes in both directions, with the real apps

23 December 2026, kernel 7.0.0-56, Immich v4.0.1, PhotoPrism (image `latest` of that day), everything on loopback, test photos only,
on a copy of the lab master. Scripts: `lab/tests/live/`. Logs: this directory.

**Verdict:** changes reach the other side in 1 to 5 seconds, in both directions, without restarting an app. No photo was lost
in the final version of the test service, but five limits are worth knowing:

1. **A rename or move costs Immich the favourite and the albums.** They can be carried over by one API call, within 30 days.
2. **Immich's trash expiry can delete a photo the user never put in the trash**, if another picture has taken that path meanwhile.
   It ends up in photogrepo's `trash/`.
3. **The view may only be renewed while no app is writing a file.** Otherwise uploads end up cut off.
4. **A scan on a dead mount marks the whole library as missing.** Immich recovers. PhotoPrism recovers only if it was not called with
   `cleanup`, which `cycle.sh` does today. The view must be checked before every scan.
5. With rclone, two options decide: `--dir-cache-time 87600h` for reading, and **never `--dir-cache-time 0s` for writing** (it hangs).

## 1 What arrives where

Test service running, NFS v4.2. Time from the end of the user's action. rclone (SFTP) in brackets where measured.
Logs: `p3-1-operations.log`, `p3-2-operations.log`, `p6-rclone-table.log`.

### From the master to the apps

| Operation | Immich | PhotoPrism | State lost |
|---|---|---|---|
| add | 1.8 s (2.1) | 7.0 s (3.7) | – |
| delete | 1.6 s (2.2), goes to its trash as "offline" | 1.8 s (2.9), hidden | none, if the same file comes back in time (section 4) |
| rename a file | 1.5 s (3.0) | 3.0 s (4.6) | **Immich: favourite, albums.** PhotoPrism: nothing |
| move a file | 2.4 s (2.9) | 4.8 s (4.3) | same |
| rename a directory | 5.1 s (2.4) | 4.8 s (3.9) | same, for every photo in it |
| replace the picture | 2.2 s (3.0) | 3.5 s (4.6) | none |
| metadata inside the file | 1.9 s | 4.0 s | none. If the user has edited the photo in the app, the app's values win |
| new XMP sidecar | **not by a scan**; 10.9 s after starting its "sidecar" job | 2.3 s | – |
| changed XMP sidecar | only by the sidecar job for all photos | not run | – |

### From an app to the master and on to the other app

| Operation | In the master | In the other app |
|---|---|---|
| Immich: delete for good | 1.2 s (2.4), original in `trash/` | 2.1 s (7.1) |
| Immich: move to its own trash | nothing, no file changes | nothing |
| Immich: upload | 1.0 s (1.0), in `eingang/immich/` | 2.2 s (4.7) |
| Immich: description, rating | sidecar in `meta/immich/` after 1.0 s (1.0) | does not arrive |
| Immich: rename, move | the app has no such function for these photos | – |
| PhotoPrism: delete for good | 0.6 s (0.8), original in `trash/` | 1.3 s (2.5) |
| PhotoPrism: upload by WebDAV | 0.6 s (1.1) | 1.2 s (4.0) |
| PhotoPrism: upload in the web page | 0.3 s after the upload | 1.6 s |
| PhotoPrism: move or rename a file | 0.8 s (1.0) | 1.3 s (2.9), **favourite and albums lost in Immich**, kept in PhotoPrism |
| PhotoPrism: rename a directory | refused, HTTP 403 (block D). `mv` inside the container works, by copy and delete (section 6) | – |
| PhotoPrism: caption, favourite, albums | stays in its database | does not arrive |
| Edit the picture in an app | Immich's crop is database only (block C). For any program that writes the file: the changed version stays in that app's write layer and in `derived/`, the master keeps the original | keeps the original |

Persons were recognised again by themselves after a rename in Immich, description and rating came back through its sidecar.

### Who starts it

| Change | Trigger |
|---|---|
| in an app | inotify on the write layer; it sees every action, no app-specific code |
| in the master, by photogrepo | the service itself knows |
| in the master, by somebody else | **nothing on a network mount.** The tests called the service. At home: a timer that compares listings, or a watcher on the NAS |

Neither app notices by itself that its view was renewed, with one exception: **Immich's built-in library watcher**
(`library.watch`, off by default) survives the renewal and then finds added, deleted, renamed and moved files without any scan, in
0.3 to 5.6 s. It misses replaced pictures, and files in a directory that is new in the master until the next renewal. Untouched
photos were never marked offline (5 renewals in 5 s, 306 photos). `p4a-immich.log`

## 2 Getting a change into a mounted view

48 cases (operation x what the app had looked at before) on 14 variants of the lower. `p1-*.log`, `p1-summary.txt`

| Method | Right at the first look |
|---|---|
| nothing | 16 to 24 of 48; the rest **never**, within 100 s, on every file system and mount option |
| `drop_caches` | 43 on NFS (not for files held open), 38 to 44 on SMB, 40 local |
| new overlay over the same master mount | 18 to 48 |
| drop + new overlay | 48 on NFS if nobody reads meanwhile, 39 to 44 on SMB |
| **fresh master mount + new overlay slid under the old one** | **48 on every NFS variant**, 46 to 48 on SMB, 45 local |

- The last one is used everywhere below. It needs kernel 6.5 or newer and no cache drop, takes 0.12 to 0.15 s, and a running container
  sees no gap. Unmounting first and mounting again gave 771 "no such file" errors in the same test. `p1b-*.log` (the heading in
  `p1b-swap-gen.log` mentions a cache drop; in that mode nothing was dropped)
- What the stale view shows is not only old: after a file was replaced, readers got "Stale file handle".
- Local ext4 as the master is the worst case: if an app changed a file and the master then renames it, the new name shows **the app's
  version** (`p1c-origin.log`). The test service avoids that because its new write layers carry no overlay attributes.
- fanotify does not work on an overlay view; inotify does, on the view and on the write layer. `p2a-signals.log`

## 3 The write layer, without stopping the apps

`live.py` only reads the write layer and never changes a mounted one. Each renewal builds a new, clean write layer that holds only
what has to stay: sidecars, changed pictures, undecided conflicts. A pass takes 0.01 to 0.13 s. It needs a memory of what it
has already handled and of what each view showed; without it, a new master file under a name that an app once deleted would
be deleted again. `p2b-livepass.log`

**Race test** (`p4e-race.log`): two containers keep writing (uploads, slow uploads, `.part` + rename, edits, deletes) while views are
renewed. "Wrong" means the program was told it worked, but the view or the master says otherwise (the two are counted separately, so
70 are 35 uploads).

| | Renewals | Confirmed operations | Wrong |
|---|---|---|---|
| apps not frozen | 18 | 727 | **159**: deletes undone, uploads missing or cut off |
| frozen (`docker pause`), open files ignored | 36 | 392 | **70**: slow uploads cut off |
| **frozen, and put off while a file is open for writing**, writers without a break | 5 | 2332 | 0 |
| same, writers with breaks up to 1.2 s | 197 | 505 | 0 |

My first version was the second row; the race test found it. Price of the third: without a break in writing, renewal waited 27 to 40 s.
The real apps were frozen 0.12 to 0.57 s per renewal; about 0.9 s in the race test, with eight containers at once.

**A second defect found by the real apps:** if somebody renames a directory while the service lists the master, the list
can be incomplete without an error (1 of 7,118 lists). Now a list counts only if nothing changed while it was read: 0 wrong of
1,430. `p4g-listing-race.log`

**Soaks with a model that shares no code with the service**

| What | Rounds | Operations | Failures |
|---|---|---|---|
| `live.py`, final version, seeds 201 to 205, NFS v4, v3, SMB, local (`p4-soak-live.log`) | 870 | 4,560 | 0 |
| both real apps, NFS, seeds 9 to 11 (`p4c-apps.log`) | 105 | 396 | 0; all three sides right after 2.9 to 3.6 s (median), 18.5 s at most |
| both real apps, rclone, seed 21 (`p6-rclone-soak.log`) | 131 | 522 | 0; median 5.4 s, 18.5 s at most |
| `reconcile.py` of aa2f49a, seeds 301 to 305 (`p4-soak-recon.log`) | 240 | 1,254 | 0, with two cases left out, see below |

**Fixed afterwards:** the defect below, the overwritten sidecar in `meta/`, the lost sidecar after a rename in the master (section 6) and
the `--cleanup` call in `cycle.sh`. See `../2026-12-23-reconciler/RESULTS.md`, last section.

**`reconcile.py`, one defect:** an open conflict (one app deleted p, another changed it) disappears when the app that deleted p gets any
other file with the same content, for example a copy that was in the library all along. The reconciler takes that for a rename: p leaves
the master under its name, although nobody decided. No content is lost. Smallest case: `p4d-conflict-copy.log`. The other
case left out is documented behaviour (deletes wait in a directory with a conflict). Also: `meta/<app>/<path>` keeps only the latest
sidecar, so a new photo under a deleted photo's name overwrites the old one's.

## 4 Immich's trash after 30 days

Only the stored date `deletedAt` was moved back by 31 days in the test database; the expiry was Immich's own nightly job. That
is the same as waiting, because the job compares nothing but this date. No clock was changed. `p4b-trash.log`

| Photo | What the expiry does |
|---|---|
| deleted, renamed or moved in the master ("offline") | removes the database entry, **touches no file** |
| deleted, back at the same path, scanned | nothing: Immich took it back before, with all state |
| deleted, back at the same path, **not scanned yet** | file untouched; the next scan adds it as a new photo, favourite and albums lost |
| user trash, file untouched | deletes it, as the user wanted; original in `trash/` |
| user trash, renamed in the master | nothing deleted; **the photo is visible again** under the new name |
| **user trash, then another picture at that path** (replaced, or deleted and added) | **deletes the new picture.** The service moves it to `trash/` |
| same, replaced in the master, view not renewed yet | the service sees that Immich deleted an older version, keeps the new one and reports a conflict |
| user trash, less than 30 days | nothing |

So: photos that went offline are safe, no matter what comes back. The danger is a path that gets another picture while the old one is
in the user's trash. Immich checks only the path. New pictures should get new names in the master, and
photogrepo's `trash/` must live longer than Immich's 30 days.

**PhotoPrism** has no expiry. `index` keeps the entry of a missing photo, and it comes back with all state. `index --cleanup` removes it,
and a photo that was only away for a while comes back as a new one, without favourite, albums and caption. `p4f-pp-cleanup.log`

**Names that are used again** confuse both apps:

- Immich: another picture at the path of an offline photo gets that photo's entry. After the first scan it shows **the old
  thumbnail and date**, after the second the right ones; the old favourite and albums stay on it. The service scans twice. `p4h-back-other.log`
- PhotoPrism: a photo renamed to a name that a deleted photo had takes over that photo's entry and **loses its own state**, unless a
  `cleanup` ran in between. `p4i-rename-onto-old.log`

## 5 Does it need code per app?

The way of the files needs none: write layer, conflicts, trash and renewal are the same for both apps. What is specific fits a small profile:

| Setting | Immich | PhotoPrism |
|---|---|---|
| where the view is mounted in the container | `/mnt/view` | its originals folder |
| containers to freeze | `pg_immich_server` | `pg_photoprism` |
| separate upload folder | `library/upload`, goes to `eingang/immich/`, which Immich itself excludes | none |
| how to start a scan | POST `/api/libraries/<id>/scan`, **twice** | POST `/api/v1/index`, without cleanup |
| which files are sidecars | one list for both: `.xmp`, `.yml`, `.yaml`, `.json` | |

Real code per app is needed only for what is not in files:

- **Immich, favourite and albums after a rename or move:** `PUT /api/assets/copy` with the old and the new id carried both over in 3 of 3
  cases (`sidecar: false`, otherwise it replaces the new sidecar file). It works while the old entry exists, so within the 30 days. The
  service knows old and new path; finding the old id took a database query here. Not built into the test service. `p4a-immich.log`
- Immich, new or changed sidecars: start its sidecar job.
- PhotoPrism's captions, albums and favourites for the other app: no way through files.

A new app that finds its photos by path and can be told to scan should work with a profile alone. Whether it keeps its state
after a rename depends on the app: PhotoPrism recognises the content, Immich only the path.

## 6 First run of `cycle.sh` with both apps

Version aa2f49a, unchanged, run from a scratch copy of the lab on copies of the master and the write layers. `p5-cycle.log`

| Run | Reconcile | Apps away | Expected listing = real view |
|---|---|---|---|
| nothing changed by the user | 2.7 s | 16.3 s | yes, both apps (635 and 611 files), also seen from inside the running containers |
| 5 changes in the master, 3 in Immich, 3 in PhotoPrism | 0.4 s | 15.7 s | yes |
| nothing changed | 0.3 s | 15.6 s | yes |
| directory renamed by `mv` in PhotoPrism's container (8 files), photo renamed in the master | 0.5 s | 15.6 s | yes |

- Everything arrived in the other app. The undecided conflict on IMG_0140 stayed open and untouched in every run.
- Same losses as in section 1, and one more: **after a rename in the master, Immich also loses description and rating**, because the
  reconciler does not take Immich's sidecar along (the copy in `meta/` stays). The live service does. After a rename in an app the
  reconciler takes it along too.
- `mv` of a directory works although the kernel refuses the rename. `mv` prints "preserving permissions: Operation not supported" for
  each file; the files are complete.
- The first run put Immich's earlier uploads into the master a second time, because the live service had already taken them over
  and the two do not share a memory. Switching between the two needs a shared one.
- `cycle.sh` calls PhotoPrism with `index --cleanup`. By its code, its check of the views before the start covers a dead mount at that moment; not tested.

## 7 rclone as the master, with both apps

Loopback SFTP, `--read-only --allow-other --default-permissions --uid 0 --gid 0 --umask 022 --dir-cache-time 87600h --attr-timeout 0s
--contimeout 5s --timeout 10s --low-level-retries 2 --rc` in one mount for reading; separate mount with `--vfs-cache-mode off` for the service,
`state/` on local disk. Refresh: `rc vfs/refresh`, then the new overlay slides in. The apps were moved from NFS to rclone while running.

**`--dir-cache-time 0s` on the write mount hangs.** `lab/results/2026-12-23-rclone` recommends it, tested with one program at a time. With
two at a time the mount stopped answering for good after 9 and 13 s (rclone's cleanup timer runs in an endless loop, 280 to 320 % CPU),
and before that in the real setup. With 1 ms, 10 ms and 100 ms it did not in 130 s. Used from then on: `100ms`. `p6b-rw-hang.log`

**Full scan** (497 files, 82 MB, cold caches, `p6-rclone-scan.log`)

| | NFS | rclone |
|---|---|---|
| Immich library scan | 2.1 s | 1.1 s, but **69 s the first time after the switch** |
| Immich metadata of all photos | 5.6 s | 9.8 s |
| Immich thumbnails of all photos | 20.6 s | 33.4 s |
| PhotoPrism index, nothing changed | 0.4 s | 1.5 s |
| PhotoPrism complete rescan | 60.5 s | 92.2 s |

The 69 s: SFTP has whole seconds only, so Immich took 161 photos for changed and read them again. That happens once after such a switch.

**Operations:** all arrive, same state kept and lost as with NFS (section 1, numbers in brackets).

**Soak:** 1,002 s without a break, so past the ten minutes after which rclone's default options break a view; 131 rounds, 0 failures. The read
process had been running for 32 minutes at the end and used 102 MB.

**Read rclone killed while the apps run** (`p6-rclone-kill.log`): 

| Step | Immich | PhotoPrism |
|---|---|---|
| view after the kill | "Transport endpoint is not connected", "Stale file handle" | same |
| one scan | answers "OK", **all 325 photos offline**, timeline empty | answers "OK", **all 494 files missing**, 0 photos visible |
| second scan | no change | plain `index`: no change. **With `cleanup`: all 489 photos removed from the database** |
| files | the apps deleted none: nothing in the write layers, master unchanged | same |
| rclone started again | view still dead | same |
| view renewed (swap), containers **not** restarted | view works again | same |
| next scan | all 325 back, same ids, favourites, albums | after plain `index`: all back with all state. **After `cleanup`: all photos new, favourites, albums and captions gone** |

- Immich's 30 days start when a photo goes offline. If the mount stays dead for longer, its entries expire. The files stay (section 4).
- The apps also scan on their own: Immich at midnight, PhotoPrism 300 s after an upload. So a dead view has to be noticed and renewed at
  once, not only before the service's own scans.
- The service now refuses to start a scan if it cannot list the view or the view is empty. That check recognised the dead view in both
  apps.

## 8 The setup I would trust, and its limit

1. Fresh master mount per renewal (NFS, SMB), or one rclone mount with `rc vfs/refresh`; new overlay slid under the old one; kernel 6.5+.
2. inotify on the write layers, 0.4 s of quiet, then one pass.
3. Freeze the apps for the last pass and the swap, and only if no file is open for writing.
4. Then tell the apps to scan, Immich twice.

Limit: about 1 to 3 s until the other app shows it, most of that is the app's own scan. Faster is not useful: the apps are frozen for a
moment each time. Changes by others in the master are only as fast as the timer or the watcher on the NAS.

## Not run

- PhotoPrism editing a picture file; PhotoPrism with a changed XMP sidecar.
- NFS or SMB server gone while the apps scan; only rclone was killed.
- Real network latency, real library size: 276 to 500 files. The pass lists the whole master every time, so it grows with the library.
- Immich's phone app, and its uploads that are larger than a few hundred KB.
- Freezing in an LXC container without Docker inside.
- Cache timeouts were waited for, up to 100 s, not shortened.
- `PUT /assets/copy` with shared links and stacks.

## Restored

Both apps are back on the lab's own views, from the backup taken before the test (`p3-save.log`, `p7-restore.log`): state of both apps,
PhotoPrism uids, write layers and the lab master are identical to the start (master digest `dfb2cfb3ac777dbc 9375b72f48c800f5`). The conflict
on IMG_0140 is still undecided. Test copies, processes, mounts and the backup are removed.

In the test copy, 8 of the 273 original pictures did not exist any more at the end, in no folder. All 8 were deleted, replaced or edited
directly in the master by a test step, where photogrepo cannot keep a copy.
