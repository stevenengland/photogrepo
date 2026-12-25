# Own names per app: a rename in an app never reaches the master

24 December 2026, kernel 7.0.0-56, Immich v4.0.1, PhotoPrism, everything on loopback, test photos only.
Prototype: `lab/names/names.py`. Tests: `lab/tests/names/`. Diagram: `docs/repo-design.svg`.

**Verdict:** it works. Every photo gets an ID, every app its own name table. A rename in one app stays in that app. A rename in the
master costs Immich nothing any more: same asset, favourite, albums, person. The prototype is not ready for real photos, see "Open".

## How it works

The lower layer of a view is no longer the master itself but a **names layer**: one entry per photo with name, size, time and owner,
no data, and a pointer to the file in the master. The master is mounted as an overlayfs data-only layer (`lowerdir=names::master`), so the
app sees only the listed names. No change to the mount options we settled on (`metacopy=off,redirect_dir=nofollow`).

| What happens | Effect |
|---|---|
| rename in an app | that app's name table changes, nothing else |
| rename in the master, app policy `stable` (Immich) | only the pointer changes, the app sees nothing |
| rename in the master, policy `follow` (PhotoPrism) | the app gets the new name, unless it chose its own |
| delete in an app, under whatever name | the right master file goes to `trash/` |
| new picture under a name another photo had in that app | shown as `name (2).jpg` |
| deleted photo comes back, under any name | gets its old name and with it its state in Immich |
| wanted: take an app's name into the master | `adopt(app, path)`; `differences(app)` lists what differs, `align(app)` gives up own names |

## Kernel (`kernel-probe.log`)

Read, delete, file rename, edit and `touch` work with `trusted` and with `user` xattrs (unprivileged containers), the master stays
unchanged. The app can read files that are mode 600 of another owner on the master: the owner shown comes from the names layer. Renaming a
directory still gives EXDEV. The master cannot be a normal and a data-only layer at once.

## Random test against an independent model (`soak.log`)

26 seeds, 2,320 rounds, 6,530 operations, 0 failures: local, NFS v4.2, rclone; `user` xattrs on local and NFS. It found one defect, fixed: an app
that edited a photo, then renamed and edited it again, lost the ID. Pictures with identical content can swap names.

## Both real apps, on a copy of the lab master

| Test | Result | Log |
|---|---|---|
| move both apps to such views | same counts, nothing re-added | `apps-1-start.log` |
| master: rename file, move file, rename directory | Immich: all three SAME (ID, favourite, album, person, description, rating). PhotoPrism: new names, all kept, but it makes a new automatic title | `apps-2-renames.log` |
| PhotoPrism moves a photo; the master renames the same one later | master listing unchanged by the first, Immich SAME both times, PhotoPrism keeps its own name | `apps-3-apprename.log` |
| `adopt` | the master has PhotoPrism's name, Immich SAME | same |
| PhotoPrism: directory by WebDAV / by `mv` | HTTP 403 as before / works, master unchanged | same |
| delete in an app where the name differs | right file in `trash/`, gone in the other app | same |
| delete, then another picture under that name | own entry in Immich without the old favourite and album | `apps-4-reuse.log` |
| the deleted photo comes back elsewhere | Immich SAME, PhotoPrism keeps its state | same |
| read rclone killed, both apps scan, PhotoPrism also with `cleanup` | all photos stay listed; 1 photo offline in Immich, back after the renewal | `apps-5-dead.log` |

The last line is a large gain: without names layers the same scan marked all 325 and 494 files as missing. It is not complete: photos **opened
since the last renewal** give errors, the others still answer (`dead-stat.log`). So the rule "no scan on a dead mount" stays.

Afterwards both apps were restored, state identical (`apps-restore.log`).

## Size: 100,000 small files (`scale.log`)

| | Master local | Master on NFS |
|---|---|---|
| first pass (hashes everything) | 23 s | 102 s |
| pass after two renames | 8.4 s | 10.8 s |
| list the whole view | 0.5 s | 0.5 s |

396 MB for one names layer, 35 MB state file, 186 MB memory. The prototype does the whole pass while the apps are frozen, which is too long at this
size. Reading the master and building the layer can happen before the freeze; not built.

## Defects found later by a review (`defects.log`, `lab/tests/deploy/names_defects.py`)

Not fixed in the prototype; the new code has to do better (`docs/implementation-plan.md`).

- A photo is renamed in the master and another picture takes its old name before the next pass: an app with policy `stable` gets the other picture under the
  old name, so Immich would show it with the old favourite and albums. The random test accepted this.
- The app that deleted a photo in an open conflict saves a file under that name: the pass fails with `FileExistsError`.
- An upload written as `x.jpg.part`, taken in, then renamed: the master keeps `x.jpg.part`.
- If the pass counter goes back (restored state), a second file trashed under the same path overwrites the first. **That is a final loss.**

## Open

- **A pass killed in the middle.** `reconcile.py` survives that, `names.py` was not built for it and not tested.
- The state is only read back from the names layer as a check (equal in every round); a restore command does not exist.
- Joining it with `reconcile.py` / `live.py`: conflict commands, mass-delete threshold, Immich's own upload folder.
- Kernel version: tested on 7.0 only. The kernel documentation does not say since when it works with `user` xattrs. Check on the Proxmox kernel.
- A real unprivileged LXC container; only the mount option was tested. Videos with a separate picture (Live Photos), RAW+JPEG pairs.
