# Architecture

Status: **the design for now** (owner, 24.12.2026). How it gets built: [implementation-plan.md](implementation-plan.md). Software structure and defaults marked "provisional" may still change.
Why this way: [decision-app-integration.md](decision-app-integration.md). Evidence: `lab/results/` on the lab branch.

See the [PR #31 review and staged rollout](lab-review.md) for proposed safety gates and additional experiments.

## 1 What it does

![Repository design](repo-design.svg)

- The master holds the originals, each under its own name. Only photogrepo should write there: what others change or delete directly on the NAS, only a backup brings back.
- Every photo has a permanent ID. Every app has its own table of names for these IDs.
- An app sees a view of three layers: its **write layer** (what it changed), its **names layer** (its names, no data), and the master as a data-only layer.
- The **reconciler** reads the write layers, applies uploads and deletes to the master, and gives every app a fresh view.

| Event | Result |
|---|---|
| upload in an app, or new file in the landing directory | goes into the master and appears in all apps |
| delete in an app | the original moves to `trash/`, disappears everywhere. Exception: a photo uploaded in Immich and deleted elsewhere stays in Immich, which keeps its own copy |
| edit in an app | the original stays, the edited version goes to `derived/`, only that app shows it |
| rename in an app | stays in that app; `adopt` takes the name into the master on request |
| rename in the master | app policy `stable` (Immich): nothing changes. `follow` (PhotoPrism): the app gets the new name, unless it chose its own |
| one app deletes, another edited it | nothing until somebody decides (`ON_CONFLICT=manual`) |

## 2 Where everything runs

![Deployment](deployment.svg)

Everything that belongs to a view must be on **one kernel**: photogrepo, the write layers and the apps. So they share one VM or one LXC container.

| Component | Runs | Notes |
|---|---|---|
| Media Source, Media Collector | outside, e.g. Syncthing, as today | writes only to the landing directory |
| Media Consumption Area | directory `landing/` on the NAS | unchecked files, no app sees it |
| Media Repository | plain files on the NAS: `originals/`, `trash/`, `derived/`, `meta/` | readable without photogrepo |
| Media Consumer, Reconciler, Media Housekeeper | **modules of one process in the `photogrepo` container** | |
| Photo index, name tables, journal | SQLite on the local disk, regularly dumped to the NAS | SQLite does not belong on a network mount |
| Write layers, names layers | local disk (ext4, xfs or btrfs) | NFS and SMB are refused for the write layer |
| Derived Virtual Media Repository | kernel mounts, made by photogrepo, passed on to the apps | no program in the data path: views survive a dead photogrepo |
| Media Presenters | the apps' own, unchanged containers | no extra rights |
| Media Analyzer, web page | later, in separate containers without rights | they talk to photogrepo through a local socket |
| Backup | outside photogrepo | NAS backup, and a backup of the VM for the local disk and the app databases |

### VM or LXC?

| | One VM with Docker (recommended) | One unprivileged LXC container with Docker | Apps in separate LXC containers |
|---|---|---|---|
| Kernel, **6.16 or newer** | its own, chosen for this purpose. The lab ran Ubuntu 26.04 with 7.0 | the Proxmox node's | the node's |
| Master | mounts it itself (rclone, NFS, SMB) | the node mounts it with rclone and passes it in, with the rclone control socket | the node mounts it |
| photogrepo runs | as a container beside the apps | as a container beside the apps | on the Proxmox node itself, as root |
| Tested | both real apps, service on the host; service in a container with stand-in apps | service in a container with stand-in apps | stand-in apps, no freezing |

The VM is recommended because the design depends on young kernel features and because Proxmox
[recommends a VM for application containers](https://pve.proxmox.com/pve-docs/chapter-pve-faq.html). The Compose file is the same in both cases, except for mount options.
The third column is possible but puts photogrepo on the hypervisor; not planned.

### The photogrepo container

```yaml
services:
  photogrepo:
    image: photogrepo
    restart: always
    cap_add: [SYS_ADMIN]                       # mounts the views
    security_opt: [apparmor=unconfined]        # Docker's profile forbids every mount
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock   # freeze and start the apps
      - /srv/photogrepo/local:/local                # database, names layers, write layers
      - {type: bind, source: /srv/photogrepo/views, target: /views, bind: {propagation: rshared}}
      # the directory above the two rclone mounts (rw/, ro/), so that a new mount after an rclone restart arrives too.
      # With NFS photogrepo makes the read-only mount itself and needs the server's address instead.
      - {type: bind, source: /mnt/photos, target: /master, bind: {propagation: rslave}}
  immich-server:                               # every app the same way
    restart: "no"                              # photogrepo starts it, after checking the view
    volumes:
      - {type: bind, source: /srv/photogrepo/views/immich, target: /mnt, bind: {propagation: rslave}}
```

`/srv/photogrepo/views` must be a shared mount on the machine (`mount --bind` onto itself, then `mount --make-shared`, at every boot).
The example was not run in exactly this form; the tested one is in `lab/tests/deploy/`.

These rights make photogrepo equal to root on its VM. Therefore: **no network port**, operated by command line (`docker exec`), and nothing else on that VM.

## 3 Software structure (provisional)

One process, separated inside so that the rules can be tested without mounts, root or Docker:

| Part | Task | Lab source |
|---|---|---|
| `core` | rules only: photo index, names, reconcile decisions, conflicts. No file access | `lab/names/names.py`, `lab/reconciler/reconcile.py` |
| `store` | master access: copy in, trash, derived, hash cache, plain/NFS/rclone differences | `lab/cloud-lab-2026-12-23/core/`, `lab/names/names.py` |
| `views` | read write layers, build names layers, mount, swap, check | `lab/names/names.py`, `lab/tests/live/swapview.py`, `lab/tests/deploy/svc.py` |
| `apps` | profile per app: containers, mount path, upload folder, scan call | `lab/tests/live/` |
| `service` | watch, freeze, run a pass, recover after a crash, start the apps | `lab/tests/live/live.py`, `daemon.py` |
| `cli` | status, conflicts, decide, differences, adopt, trash | `lab/reconciler/cycle.sh` |

Python, SQLite, as few dependencies as possible. The Django pilot of 2023 is replaced (#30). The lab code is a source of rules and tests, not a code base: it is
rewritten with tests, and the lab's soaks run against the new code.

A pass has two phases, so that apps are frozen only briefly: **prepare** (list the master, hash, build layers) while the apps run, **commit** (freeze, read what
changed since, swap, unfreeze). Every step is written to the database before it is carried out, so an interrupted pass can be finished.

## 4 Rules that must hold

1. No app container gets a path to the master, only its view.
2. The service starts the apps, and only after the view was checked: its listing matches the photo index, **and** the master can be listed and some files read
   through the view. The listing alone proves nothing, it comes from the names layer. Never a scan on a view that is empty or unreadable.
3. The view source in the apps is the directory **above** the mount, with `rslave`. The service checks that before it swaps.
4. No renewal while a file in a write layer is open for writing. The check (a file lease) has to be made as the file's owner; as root in a container it always fails.
   If photogrepo dies while the apps are frozen, its next start unfreezes them.
5. Mount options: `xino=off,index=off,metacopy=off` and `redirect_dir=off`, or `userxattr` instead of the last one in an unprivileged container.
   Not `redirect_dir=nofollow`: new kernels refuse it with this design.
6. Every renewal gets a fresh view of the master: new mount for NFS and SMB, `rc vfs/refresh` for rclone. rclone options: `decision-app-integration.md`, condition 9.
7. `trash/` keeps files longer than Immich's 30 days.
8. The service refuses to start if the kernel cannot do what the design needs; it tries it with two test files instead of comparing version numbers.

## 5 What is still unknown

None of this blocks building. All of it has to be settled before real photos.

| Unknown | Settled by |
|---|---|
| known defects of the prototype `names.py` (`implementation-plan.md` section 7, no. 6, 8, 9, 10) | the new code, steps 4, 9 and 15 of the plan |
| a pass killed or a power cut in the middle, with names layers | tests of the new code (kill points as in `lab/tests/reconciler/test_interrupt.py`) |
| the merged service with both real apps | the lab VM |
| 100,000 files with a short freeze (today 8 to 11 s) | the lab VM |
| newest kernels, and the kernel actually used | the self-test in rule 8 |
| Live Photos, RAW+JPEG, large videos (copy on write), SMB | the lab VM |
| real NAS, real network, a copy of the real library | the owner's environment (block I) |
