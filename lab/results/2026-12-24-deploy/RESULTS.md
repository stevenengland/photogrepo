# Where the service can run

24 December 2026, kernel 7.0.0-56, Docker 29.10.2 (host) and 26.1.5 (in Incus), 6 small test files, `alpine` containers as uid 1000 in place of the
apps. Scripts: `lab/tests/deploy/`. Service code: `svc.py` = `names.py` + `swapview.py` + freezing by the Docker API.

**Verdict:** the service can run as a container next to the apps, on a Docker host and inside one unprivileged LXC container. The apps need no
extra rights in any setup. The setup with the apps in a separate LXC container works too.

| Setup | Master | Result | Log |
|---|---|---|---|
| service and apps as containers on a Docker host | NFS, fresh mount made inside the service container | all operations, renewal 0.12 to 0.15 s with the apps running | `e1-docker.log` |
| the same inside **one unprivileged LXC container** (Incus, `security.nesting=true`) | rclone mounts of the host, root:root, seen as 65534 (nobody) in the container | same, 0.11 to 0.14 s; files added and renamed on the NAS arrive after `rc vfs/refresh` through a passed-in socket | `e2-lxc.log` |
| apps in an unprivileged LXC container, service on the host | NFS | works, the view reaches the container by mount propagation, also after its restart. Without freezing | `e3-split.log` |

## Findings

1. **Rights of the service container:** `SYS_ADMIN` and no AppArmor profile, plus the Docker socket. With the capability alone the mount is refused.
   This amounts to root on that VM or LXC container. The app containers ran with all capabilities dropped and `no-new-privileges`.
2. **Ownership is solved by the names layer.** Block B needed the files on the NAS to belong to a uid inside the container's range. Here they were
   root:root on the host and nobody in the container, and uid 1000 could read, delete, rename, edit and `chmod`: the owner comes from the names layer.
   For writing, the service used an rclone mount **without** `--default-permissions`; with it the container's root may not write
   (`../2026-12-23-rclone/RESULTS.md` section 2), unless the mount has `--uid 1000000 --gid 1000000`.
3. **Views survive the service.** Service killed: the apps go on, a delete made meanwhile is carried out by the next service container.
4. **After a boot an app that starts first sees an empty library** (`e2-lxc.log`, end). `on-failure`, `unless-stopped` and `always` all start the app
   by themselves after a daemon restart and after a restart of the LXC container; only `restart: "no"` keeps it down (`e4-boot.log`). So the apps
   get `"no"` and the service starts them after it has checked the view.
5. **`redirect_dir=nofollow` must go.** Kernels with commit
   [cbf4ccabcbfd](https://github.com/torvalds/linux/commit/cbf4ccabcbfdda3da70c10b37e21e99cd2ee0946) (November 2026, marked for stable) refuse it together with
   a data-only layer. `e1` and `e2` ran with `redirect_dir=off` (trusted) and with no such option (`userxattr`). By the current source (7.4.0) both
   are accepted there; not run on such a kernel.

6. **The open-file check of `live.py` does not work as root in a container** (`e5-lease.log`): the kernel refuses the lease on another user's file, which looks like
   "open for writing" and would put off every renewal. Done as the file's owner it works, on a Docker host and in the LXC container. `CAP_LEASE` helps only
   on the Docker host.
7. `redirect_dir=off` works with both values of the kernel setting `redirect_always_follow` (`e5-lease.log`).

## Kernel versions (from documentation and source, only 7.0 was run)

| Needed for | Since |
|---|---|
| sliding a new view under the old one | 6.5 |
| data-only layer `names::master` | [6.5](https://kernelnewbies.org/Linux_6.5) |
| the same with `userxattr`, needed in an unprivileged container, and without `metacopy=on` | [6.16](https://kernelnewbies.org/Linux_6.16) ([commit](https://github.com/torvalds/linux/commit/5ef7bcdeecc982ae17d13b682a85123c7d74b200)) |

[Another commit](https://github.com/torvalds/linux/commit/06790364d4632548c8394b2c2e2327e8b292e762) (November 2026) declares changes to a lower layer while it is not mounted undefined
when a data-only layer is used. The design gives every renewal a new names layer and a new write layer, but the master below is the same changed directory.
Pseudo file systems are refused as layers; in the current source of FUSE, NFS and SMB the mark for them does not appear.

## Not run

- The real apps with the service in a container. They ran on names layers with the service on the host (`../2026-12-24-names/`).
- Proxmox itself, a kernel other than 7.0, power loss, a service killed in the middle of a pass.
- Freezing apps that live in another LXC container.
- Uploads in progress during a renewal; `svc.py` has no check for open files, `live.py` has.
