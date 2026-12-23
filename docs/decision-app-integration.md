# Decision: how apps get the master repo

Status: **provisional recommendation after VM lab blocks A to D (23.12.2026).** Blocks E to I are open.
The owner decides. Everything cited here was run on the lab VM; the evidence is under `lab/results/`.

> **Correction, 23.12.2026, later the same day.** The reconciler version used for blocks C and D (commit
> b546818) could finally lose a file in two cases that did not occur in those runs: the same path trashed
> twice in one cycle (the second file overwrote the first), and a new photo saved under the name of a photo
> that had been moved out of a re-created directory. Both are reproduced, fixed in aa2f49a and tested
> (`lab/results/2026-12-23-conflicts/`, `lab/results/2026-12-23-reconciler/`). The view itself was not
> involved: no app could reach an original. Tests of live operation and of an rclone master are running;
> freshness, SMB and the rename rules below will be revised with their results.

## Recommendation

Give each app its own **kernel overlayfs view, mounted by Docker as a volume of type `overlay`**: the
master read-only below, a local write layer per app above, and a reconciler that applies the write layers
to the master while the apps are stopped.

```yaml
volumes:
  view:
    driver: local
    driver_opts:
      type: overlay
      device: overlay
      o: "lowerdir=<nas-mount>/master/originals,upperdir=<local>/views/<app>/upper,workdir=<local>/views/<app>/work,xino=off,index=off,metacopy=off,redirect_dir=nofollow"
```

In an unprivileged LXC container the same view works with `userxattr` added, mounted inside the container
or by Docker inside it. For an app whose view cannot be mounted at all, the fallback is a read-only mount
with an adapter; that loses functions (see the table).

Conditions that belong to the recommendation. Each one comes from a failure seen in the lab:

1. **Read-only at the source.** The view's lower is a mount the NAS exports read-only and root-squashed.
   The app host cannot write the master through it even as root.
2. **`lowerdir` is a subdirectory of the NAS mount**, never the mount point. With the NAS missing the
   container then fails to start. With the bare mount point it starts on an empty library.
3. **Write layer on a local filesystem.** NFS and SMB are refused as upper.
4. **Explicit mount options**, as above. Distribution defaults differ between kernels.
5. **A refresh ends with a cache step and a check.** After the master changed, the NFS client must be made
   to forget the lower (`drop_caches=2`, a remount, `lookupcache=none` or NFS v3), and the view's listing
   is compared with the listing computed from the master before the app starts. Without the cache step an
   NFS v4 client showed deleted files and old content for as long as the test watched.
6. **NFS for the lower.** On SMB only a complete unmount of the share gave a fresh view.
7. **Nothing identifies files by inode number.** Copied-up files change it on every network lower.

## Comparison

Criteria in the order of the brief. "yes" and "no" are what the lab showed; "not tested" is said where it applies.

| | 1. No path to change or finally delete an original | 2. Full app function | 3. No app API in the critical path | 4. Any filesystem, Docker and LXC | 5. Simple, clear failure modes | 6. New photos appear quickly |
|---|---|---|---|---|---|---|
| **A. Kernel overlay as Docker volume, explicit options** (recommended) | yes for the view: master digest unchanged through every action of both apps; lower is exported read-only. The reconciler, which any overlay option needs, had two loss bugs, now fixed (see the correction above) | Immich: all tested functions. PhotoPrism: all except renaming a master directory by WebDAV (HTTP 403) | yes: everything is read from the write layer | lower ext4, xfs, btrfs, NFS v3 and v4.2, SMB; upper ext4, xfs, btrfs; Docker without privileges | start fails when the NAS is missing; stale cache and empty-volume traps need the checks above | after a refresh: 17 to 37 s downtime in three cycles in the lab. Additions showed up in a mounted view within 45 s in a probe, which the kernel documentation does not guarantee |
| B. Kernel overlay with kernel defaults | yes | as A | yes | as A | behaviour depends on the distribution (`xino_auto` on here, off in the cloud lab); in a user namespace kernel 7.0 switches to `userxattr` by itself, 6.18 gave EIO | as A |
| C. Kernel overlay with `userxattr` in an unprivileged LXC container | yes | as A; 54 of 55 checks pass, the failing one is the inode number | yes; the reconciler must read `user.overlay.*` too | works only if the files on the NAS belong to a uid inside the container's range; NFS cannot be idmapped | permission errors when ownership does not map | as A |
| D. A service container mounts, apps receive the view by mount propagation | yes | as A | yes | Docker only | **no**: wrong start order gives an empty library, a plain bind pins the old view during a refresh, a second mount on the same upper is accepted with only a kernel log line | as A |
| E. The app container mounts the overlay itself | **no**: needs `CAP_SYS_ADMIN` without AppArmor, which lets the app mount the master read-write | as A | yes | Docker with privileges | every app image needs an entrypoint wrapper | as A |
| F. fuse-overlayfs | yes | as A, including the failing directory rename | yes; same whiteout format | needs `/dev/fuse`; unprivileged mount was denied by AppArmor here | a user-space process serves every read (245 against 971 MB/s here) | as A |
| G. Own FUSE filesystem as a live view | not built | not built | yes, by design | needs `/dev/fuse` | a filesystem to write and maintain; when the process dies the library is gone until a remount | live, by design; only the floor cost was measured (301 MB/s against 1.3 GB/s, Python) |
| H. btrfs snapshot or ZFS clone per app | yes: master and snapshot unchanged | all actions including directory rename | yes: `btrfs send --no-data` or `zfs diff` show what the app did | **no**: only where the master is on btrfs or ZFS and the apps run on that machine | simple; a second change reader per filesystem | after a new snapshot; not measured with apps |
| I. Read-only mount and an API adapter | yes | **no**: delete and upload fail; Immich accepts a metadata edit and reverts it 2 s later without telling the user; deleted photos come back at the next scan | **no**: the adapter is the critical path, per app | any | app errors are silent or misleading | at once for additions |

Evidence per row: A `lab/results/2026-12-23-block-{a,b,c,d}/RESULTS.md`; B block A 1.5 and block B B4;
C block B B4; D block B B2; E block B B1; F, G, H, I `lab/results/2026-12-23-alternatives/RESULTS.md`.

## Why A, and what speaks against it

For A:

- It is the only option that met criteria 1 to 4 together in the lab. Both apps ran a complete cycle
  (delete, edit, upload, rename, a conflict, a refused mass delete) without any change to an original and
  without losing albums, people or edits.
- The app container needs no privilege and no entrypoint change. Docker mounts and unmounts the view with
  the container, so "app stopped" means "view unmounted", which is the state the reconciler needs.
- The reconciler needs no app API. It reads whiteouts and files.

Against A, as found:

- **Freshness costs a short stop of the app.** New photos appear after a refresh (17, 21 and 37 s in the
  lab's three cycles, almost all of it app start). The probe with additions under a mounted view worked but rests on
  behaviour the kernel documentation calls undefined.
- **The NFS client cache is a trap** (condition 5). It is handled in the cycle, but it is a place where a
  mistake shows wrong data without an error.
- **One function is lost in PhotoPrism**: renaming a master directory by WebDAV.
- **A rename in one app is a new asset in the other app.** Immich shows the old path in its trash and the
  new path as a new asset, so that photo loses its album, favourite and faces in Immich.
- **A delete in one app shows up in the other as "offline, in trash"**, not as a clean removal.
- **Conflicts stay until someone decides.** One app deleted a photo, the other modified it: both write
  layers keep their entry and the apps disagree about that photo.
- H would be better than A on a host where it is possible (directory rename works, no cache trap). It
  cannot be the general answer, and it needs its own change reader.

## Provisional decisions taken in the lab

Each is implemented in the prototype and can be changed. Collected for the owner; see also #29.

| # | Decision | Reason |
|---|---|---|
| 1 | Repo layout `originals/`, `trash/`, `derived/`, `meta/`, `state/`; views use `originals/` as lower | apps must not see trash and state |
| 2 | Docker volume of type overlay; options `xino=off,index=off,metacopy=off,redirect_dir=nofollow` | block B; `redirect_dir=off` conflicts with `userxattr`, `nofollow` works in both |
| 3 | Uploads keep the path the app chose | PhotoPrism writes into the view; moving the file would make it a new asset there |
| 4 | Immich's internal upload folder is ingested to `originals/eingang/immich/`, excluded from Immich's external library | Immich keeps its own copy; without the exclusion it would hold each upload twice |
| 5 | Sidecars written by an app stay in its write layer; a copy goes to `meta/<app>/` | the app keeps working on its own sidecar; other apps do not get foreign sidecars |
| 6 | Modified media stays in the write layer; a copy goes to `derived/<hash>/`; the original is untouched. Implemented but not exercised: the one modified photo in the lab was part of the conflict | criterion 1 |
| 7 | A rename in an app is followed in the master | otherwise the app's view and the master drift apart |
| 8 | A delete in one app moves the file to `trash/<cycle>/` for all apps | rules in #27 |
| 9 | More than 50 delete requests in one cycle need confirmation | guards against an app that lost its library |
| 10 | A delete in one app against a modification or rename in another is a conflict: nothing applied, both entries kept, journal entry. `ON_CONFLICT=manual\|keep\|delete`, default `manual`, with commands to list and decide | rules in #27; **toggle and default confirmed by the owner** |
| 11 | The cycle clears the NFS client cache with `drop_caches=2` and verifies the listing | block A section 2 |
| 12 | Rescans were triggered by API (Immich) and CLI (PhotoPrism) in the lab | fastest for tests; the apps' own schedules would keep the API out of the path |
| 13 | `redirect_dir` stays off, so directory renames of master directories fail in the app | tested on both apps' side in `lab/results/2026-12-23-redirect-dir/`: it works, but switching it off again removed 124 photos from PhotoPrism's index, which later came back with new uids and without the album, favourite and edits they had, it cannot be mounted in an unprivileged container, and the reconciler does not support it (it refuses such a write layer) |

## Open risks

1. NFS v4 client cache after a refresh (handled, but a silent failure if the step is ever skipped). The
   listing check does not notice a file replaced under the same name.
2. SMB as the lower needs a full unmount of the share per refresh; the prototype does not do it.
3. Unprivileged LXC needs NAS file ownership inside the container's uid range.
4. `docker run -v <name>` on a missing volume creates an empty plain volume without a word.
5. Renames and deletes across apps lose per-photo state in the other app (see above).
6. Unresolved conflicts accumulate until someone decides them (`cycle.sh conflicts`, `cycle.sh decide`).
7. All numbers come from one VM with a loopback NAS and 280 files. Nothing is known yet about a library of
   real size, a real Synology, a NAS that disappears while apps run, or several days of operation.
8. The reconciler is a prototype. It now has tests (673 checks, 401 kill points during `apply`, all passed on
   local ext4), and they found two final-loss bugs in the version used for blocks C and D. Not covered:
   power loss, two reconcilers at once, the new version with the real apps or with a network master.

## Not tested

- Blocks E (several days), F (copy-up cost of large files), G (core on NFS and SMB), H (failure
  injection), I (real NAS and Proxmox, needs the owner).
- Podman, rootless Docker, Proxmox LXC itself, privileged LXC.
- App upgrades, mobile clients, several users per app.
- The apps' reaction to additions under a mounted view.
