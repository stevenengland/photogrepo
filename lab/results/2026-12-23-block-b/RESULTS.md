# Block B: who mounts the overlay?

Host: Ubuntu 26.04, kernel 7.0.0-56, Docker 29.10.2 (AppArmor and seccomp defaults), Incus with an
unprivileged Debian 13 container (`security.nesting=true`, uid 0 mapped to host uid 1000000).
Scripts: `lab/tests/block-b/`. Raw output: the `.log` files in this folder.

## B1 An app container mounts the overlay itself (`b1-docker-caps.log`)

| Container | Result |
|---|---|
| Docker defaults | `mount: permission denied` |
| `--cap-add SYS_ADMIN` | denied (AppArmor profile `docker-default`) |
| `--cap-add SYS_ADMIN --security-opt apparmor=unconfined` | works, default seccomp is enough |
| `--privileged` | works |
| `unshare -Urm` inside the container (own user namespace) | fails in every combination tried |

Verdict: self-mounting needs `CAP_SYS_ADMIN` and no AppArmor confinement in the app container. That hands
the app the right to mount anything, including the master read-write. Rejected for criterion 1.

## B2 A service container mounts, apps get the view by mount propagation (`b2-propagation.log`)

- Works when the app's bind mount has `:rslave` and the service's has `:rshared`.
- An app started with a plain bind **before** the mount sees an empty directory, permanently.
- After the service unmounts, an `:rslave` app sees an **empty directory**. An app with a plain bind keeps
  the **old overlay pinned**, so the refresh happens under a view that is still in use.
- A second mount on the same upper while the first is pinned succeeds. The only signal is a kernel log
  line: `upperdir is in-use as upperdir/workdir of another mount, accessing files from both mounts will
  result in undefined behavior`.
- The view survives the death of the service container. An app restarted while the view is unmounted
  sees an empty directory.

Verdict: works, but three silent failure modes (empty library, pinned old view, double mount) depend on
start order and on a propagation flag in every app's Compose file. Not recommended.

## B3 Docker mounts it: volume of type `overlay` (`b3-docker-volume.log`)

```yaml
volumes:
  view:
    driver: local
    driver_opts:
      type: overlay
      device: overlay
      o: "lowerdir=<nas>/master/originals,upperdir=<local>/upper,workdir=<local>/work,xino=off,index=off,metacopy=off,redirect_dir=nofollow"
```

- The app container needs no capability, no AppArmor exception and can run as uid 1000. Delete, create
  and chmod work.
- The daemon mounts the overlay when the first container using the volume starts and unmounts it when the
  last one stops. A stopped app therefore means an unmounted view, which is what the reconciler needs.
- Lower changed and upper cleaned while the app is stopped: the next start shows the correct view.
- `lowerdir` missing: `docker run` fails with a clear error. Upper missing: start fails.
- **`lowerdir` is the bare, empty mount point of an unmounted NAS: the container starts on an empty view.**
  With `lowerdir` set to a subdirectory of the NAS mount, a missing NAS makes the path missing and the
  start fails instead (confirmed with Immich in block C, `c4-guard.log`).
- Found in block C: `docker run -v <name>:/x` with a volume name that does not exist creates an empty
  plain volume silently. Tools must check `docker volume inspect` for `type=overlay`.

Verdict: recommended for Docker. No privilege in the app, no start order problem, no service in the data path.

## B4 Unprivileged LXC (`b4-lxc.log`, `b4-lxc-default-xattr-check.log`)

- An NFS mount cannot be idmapped into the container (`shift=true`: "Required idmapping abilities not
  available"). Files of the master appear with the owner the uid map gives them.
- Lower owned by a host uid that is **not** in the container's map (shows as 65534): the overlay mounts,
  but root in the container gets `Permission denied` on delete and create. With and without `userxattr`.
- Lower owned by a host uid that **is** in the map (here host 1001000 = container 1000): everything works
  with `userxattr,xino=off,index=off,metacopy=off,redirect_dir=nofollow`. Whiteouts are character devices
  0:0, opaque directories carry `user.overlay.opaque`.
- `redirect_dir=off` together with `userxattr` is refused (`conflicting options: userxattr,redirect_dir=follow`).
  `redirect_dir=nofollow` works privileged and unprivileged, so the recommended option string uses it.
- On kernel 7.0 a default-option overlay mount inside a user namespace becomes `userxattr` by itself. The
  EIO the cloud lab saw on 6.18 did not occur.
- `run_tests.sh` inside the container: 54 PASS, 1 FAIL (T10, inode number, as on every network lower).
- Docker inside the container (26.1.5): the volume of type overlay works, also for uid 1000.
- An overlay mounted by the host and passed into the container works when ownership maps.
- No AppArmor denials in the kernel log.

Verdict: works in an unprivileged container. Precondition outside photogrepo's control: the files on the
NAS must be owned by a uid inside the container's uid range, or the host mounts the view and passes it in.
A reconciler has to read both `trusted.overlay.*` and `user.overlay.*` (the classifier does).

## Not covered

- Podman, rootless Docker, Docker with user namespace remapping.
- Proxmox LXC specifically (Incus stands in for it). Block I.
- A privileged LXC container.
