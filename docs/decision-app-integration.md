# Decision: how apps get the master repo

Status: **the owner chose this as the design for now (24.12.2026)**: overlay view per app, own names per app, live renewal, photogrepo mounts the views.
The design itself is in [architecture.md](architecture.md); this document holds the reasons and the comparison. Where the two differ,
architecture.md counts. Blocks F to I are open, block E ran only as compressed soaks. Everything cited here was run on the lab VM; the evidence is under `lab/results/`.

> **Correction, 23.12.2026, later the same day.** The reconciler version used for blocks C and D (commit
> b546818) could finally lose a file in two cases that did not occur in those runs: the same path trashed
> twice in one cycle (the second file overwrote the first), and a new photo saved under the name of a photo
> that had been moved out of a re-created directory. Both are reproduced, fixed in aa2f49a and tested
> (`lab/results/2026-12-23-conflicts/`, `lab/results/2026-12-23-reconciler/`). The view itself was not
> involved: no app could reach an original.

## What changed since the first recommendation

The first recommendation was option A with the view mounted **by Docker as a volume**, and apps stopped for every refresh. The design now is A with the view
mounted **by the photogrepo container** and passed on to running apps (the mechanism of option D), because only that allows a renewal in less than a
second. Block B had rejected D for three silent failures. They are answered like this:

| Failure in block B | Now | State |
|---|---|---|
| wrong start order gives an empty library | apps have `restart: "no"`, photogrepo starts them after checking the view | policy tested, starting them is to be built |
| an app with a plain bind keeps the old view | the service checks the propagation of every app's mount before a renewal | to be built |
| two mounts on one write layer | every renewal has its own, new write layer; one process mounts | tested |

The mount option `redirect_dir=nofollow` below is right for the lab's Docker volumes, but wrong for the design: new kernels refuse it together with names
layers. Evidence: `lab/results/2026-12-24-deploy/RESULTS.md`.

## Recommendation of 23.12.2026

Give each app its own **kernel overlayfs view, mounted by Docker as a volume of type `overlay`**: the
master read-only below, a local write layer per app above, and a service that carries the write layers into the master
and renews the views. The mount type of the master does not matter much: NFS and rclone (SFTP) both work, SMB with limits.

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

### Two ways to run it

| | Refresh cycle (`lab/reconciler/`) | Live (`lab/tests/live/live.py`, test code) |
|---|---|---|
| Apps | stopped for about 15 to 40 s per run | frozen for 0.12 to 0.57 s per change |
| A change reaches the other side after | the next run | 1 to 5 s in most cases, about 7 s at most in the single measurements |
| Needs | nothing special | kernel 6.5 or newer, mount propagation into the container, a memory of what was handled |
| Tested | conflict and kill tests, soaks, runs with both apps | soaks and race test, 236 rounds with both apps, no failure in the final version |

The owner wants changes to show as soon as possible, so **live is the target**; the cycle stays as the thorough repair run.
How live works: read the write layer, change only the master, then put a new overlay with a clean write layer under
the running container, on a fresh master mount (NFS, SMB) or after `rc vfs/refresh` (rclone). Evidence for this section and the next:
`lab/results/2026-12-23-live/RESULTS.md`.

### Names: the master keeps its own, every app may have its own

![Repository design](repo-design.svg)

Editable source: `docs/repo-design.drawio`. The boxes are those of the original architecture diagram.

**Decided for now by the owner, tested as a prototype (24.12.2026):** an app's rename stays in that app and never changes the master. Every photo has an ID, every
app a name table, and a layer of data-less entries between the write layer and the master shows the app its own names. This also protects Immich
from renames in the master: in the test it kept asset, favourite, albums and person in all cases. Policy per app: `stable` (Immich) or `follow`
(PhotoPrism). An app's name reaches the master only on request (`adopt`). Evidence and what is still open:
`lab/results/2026-12-24-names/RESULTS.md`.

The rest of this document describes the version without names layers, which is what the lab's reconciler and live service do today.

### One workflow for all apps

| What happens | In the master | In the other apps |
|---|---|---|
| photo added in an app or in the master | copied in | appears |
| deleted in an app | moved to `trash/` | disappears |
| edited in an app | original untouched, new version in `derived/` | keep the original |
| sidecar written by an app | copy in `meta/<app>/` | nothing |
| renamed or moved in an app | followed today; **open question**, see decision 7 | new name; Immich loses favourite and albums |
| renamed or moved in the master | – | same |
| one app deletes, another edits | nothing until somebody decides | nothing |

This needs no code per app, only a profile: where the library is mounted, which containers to freeze, a separate upload folder if
there is one, and how to start a scan. An adapter is needed only for what an app keeps in its database. The one case worth it
so far is Immich's favourite and albums after a rename (`PUT /api/assets/copy`, 3 of 3 cases, not built in).

Conditions that belong to the recommendation. Each one comes from a failure seen in the lab:

1. **Read-only at the source.** The view's lower is a mount the NAS exports read-only and root-squashed.
   The app host cannot write the master through it even as root.
2. **`lowerdir` is a subdirectory of the NAS mount**, never the mount point. With the NAS missing the
   container then fails to start. With the bare mount point it starts on an empty library.
3. **Write layer on a local filesystem.** NFS and SMB are refused as upper.
4. **Explicit mount options**, as above. Distribution defaults differ between kernels.
5. **Every renewal gets the master fresh and is checked.** NFS and SMB: a new mount of the master. rclone: `rc vfs/refresh`. Without that,
   16 to 24 of 48 test cases showed old data for good, on every file system. The view's listing is compared with the listing
   computed from the master.
6. **No scan on a view that is empty or cannot be read.** With the mount dead, one scan put all 325 photos in Immich offline and
   marked all 494 files in PhotoPrism missing. Both recovered, but PhotoPrism with `index --cleanup` had dropped its favourites,
   albums and captions. So never `--cleanup` automatically. The apps also scan on their own, so a dead view must be noticed at once.
7. **Nothing identifies files by inode number.** Copied-up files change it on every network lower.
8. **No renewal while an app is writing.** Otherwise uploads are cut off. Without a break in writing, renewal waited up to 40 s.
9. **rclone needs its own options**, its defaults break a view after about ten minutes. Read mount: `--read-only --allow-other
   --default-permissions --uid U --gid G --umask 022 --dir-cache-time 87600h --attr-timeout 0s --contimeout 5s --timeout 10s
   --low-level-retries 2 --rc`. Write mount, for the service only: `--allow-other --default-permissions --vfs-cache-mode off
   --dir-cache-time 100ms` (`0s` hangs), with photogrepo's `state/` on a local disk. No idle timeout on an automount that carries a view.
10. **A new picture gets a new name**, in the master too. Both apps confuse a reused name with the earlier photo, and Immich's trash
    expiry deletes by path: it can delete a new picture that took the place of a trashed one. photogrepo's `trash/` must
    therefore keep files longer than Immich's 30 days.

## Comparison

Criteria in the order of the brief. "yes" and "no" are what the lab showed; "not tested" is said where it applies.

| | 1. No path to change or finally delete an original | 2. Full app function | 3. No app API in the critical path | 4. Any filesystem, Docker and LXC | 5. Simple, clear failure modes | 6. New photos appear quickly |
|---|---|---|---|---|---|---|
| **A. Kernel overlay as Docker volume, explicit options** (recommended) | yes for the view: master digest unchanged through every action of both apps; lower is exported read-only. The reconciler, which any overlay option needs, had two loss bugs, now fixed (see the correction above) | Immich: all tested functions. PhotoPrism: all except renaming a master directory by WebDAV (HTTP 403) | yes: everything is read from the write layer | lower ext4, xfs, btrfs, NFS v3 and v4.2, rclone (SFTP), SMB; upper ext4, xfs, btrfs; Docker without privileges | start fails when the NAS is missing; stale cache and empty-volume traps need the checks above | live: 1 to 5 s in most cases, both directions. With the cycle: at the next run, 15 to 37 s downtime |
| B. Kernel overlay with kernel defaults | yes | as A | yes | as A | behaviour depends on the distribution (`xino_auto` on here, off in the cloud lab); in a user namespace kernel 7.0 switches to `userxattr` by itself, 6.18 gave EIO | as A |
| C. Kernel overlay with `userxattr` in an unprivileged LXC container | yes | as A; 54 of 55 checks pass, the failing one is the inode number | yes; the reconciler must read `user.overlay.*` too | NFS: only if the files on the NAS belong to a uid inside the container's range, it cannot be idmapped. rclone: works with `--uid/--gid` | permission errors when ownership does not map | as A |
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

- **Live operation is more machinery**: a service that must keep a memory, freeze the apps and renew mounts. The race test found cut-off
  uploads in my first version. The cycle is simpler but stops the apps.
- **Stale data shows no error** (condition 5). A mistake in the renewal is visible only because the listing is checked.
- **One function is lost in PhotoPrism**: renaming a master directory by WebDAV.
- **A rename is a new asset in Immich**, whether it comes from another app or from the master. Favourite and albums are lost;
  description, rating and recognised persons come back. PhotoPrism recognises the photo by content and keeps everything.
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
| 6 | Modified media stays in the write layer; a copy goes to `derived/<hash>/`; the original is untouched. Exercised in the live tests by writing files, not with an app's own editor | criterion 1 |
| 7 | A rename in an app is followed in the master. **Replaced by names per app, decided for now by the owner 24.12.2026** (see above): the new name stays in that app, `adopt` takes it into the master on request | following keeps app and master alike, but one app then reorganises the archive for all, and Immich loses favourite and albums of the photo |
| 8 | A delete in one app moves the file to `trash/<cycle>/` for all apps | rules in #27 |
| 9 | More than 50 delete requests in one cycle need confirmation | guards against an app that lost its library |
| 10 | A delete in one app against a modification or rename in another is a conflict: nothing applied, both entries kept, journal entry. `ON_CONFLICT=manual\|keep\|delete`, default `manual`, with commands to list and decide | rules in #27; **toggle and default confirmed by the owner** |
| 11 | The cycle clears the NFS client cache with `drop_caches=2` and verifies the listing; live operation uses a fresh mount instead, which also works on SMB (46 to 48 of 48) | block A section 2, live section 2 |
| 12 | Rescans were triggered by API (Immich) and CLI (PhotoPrism) in the lab | fastest for tests; the apps' own schedules would keep the API out of the path. Immich is scanned twice, PhotoPrism without `--cleanup` |
| 13 | `redirect_dir` stays off, so directory renames of master directories fail in the app | tested on both apps' side in `lab/results/2026-12-23-redirect-dir/`: it works, but switching it off again removed 124 photos from PhotoPrism's index, which later came back with new uids and without the album, favourite and edits they had, it cannot be mounted in an unprivileged container, and the reconciler does not support it (it refuses such a write layer) |

## Open risks

1. **A dead master mount** (condition 6). rclone was killed while the apps ran; NFS and SMB failing during a scan were not tested.
2. SMB as the lower: 46 to 48 of 48 cases right after a renewal, so not fully reliable.
3. Unprivileged LXC on NFS needs file ownership inside the container's uid range. Solved by names layers in the test with rclone; NFS not tested again.
4. `docker run -v <name>` on a missing volume creates an empty plain volume without a word.
5. Renames lose favourite and albums in Immich (see above).
6. Unresolved conflicts accumulate until someone decides them (`cycle.sh conflicts`, `cycle.sh decide`).
7. All numbers come from one VM with a loopback NAS and at most 500 files. Each live pass lists the whole master, so it gets slower
   with the library. Real size and real network latency are unknown.
8. Nothing reports changes that others make on the NAS. They need a timer that compares listings, or a watcher on the NAS.
9. The reconciler and the live service are prototypes with separate memories; switching between them ingested uploads twice. Reconciler tests:
   706 conflict checks, 462 kill points, 800 soak rounds, all passed. Not covered: power loss, two reconcilers at once.

## Not tested

- Blocks E over real days (only compressed soaks), F (copy-up cost of large files), G (core on NFS and SMB), H (failure
  injection, except killed processes and a killed rclone), I (real NAS and Proxmox, needs the owner).
- Podman, rootless Docker, Proxmox LXC itself, privileged LXC.
- App upgrades, mobile clients, several users per app.
- Editing a picture with PhotoPrism's own functions.
- Live operation in an LXC container without Docker inside.
