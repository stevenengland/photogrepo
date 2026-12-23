Everything the cloud lab could not test, to be run on a durable VM that is fully independent of the production system. Only the last block touches real infrastructure, and only read-only.

## Environment

- VM (Debian or Ubuntu LTS), 4 vCPU, 8-16 GB RAM, 100 GB system disk, plus 3 extra virtual disks of about 20 GB for ext4, xfs and btrfs.
- Packages: docker + compose, nfs-kernel-server, samba, cifs-utils, btrfs-progs, xfsprogs, par2, exiftool, an LXC runtime (incus or lxc), tmux.
- The "NAS" is simulated inside the VM: the extra disks are exported via NFS and SMB and mounted back. The service must treat the mount as transparent.
- Test data: synthetic files and copies only. No production photos, no access to the production NAS.
- Take a hypervisor snapshot before each destructive block.

## Session handoff

Each session starts by reading the epic issue and this issue, and ends by commenting on the block it worked on: what was run, raw result, what is still open. Results that change the design go into the reconciler-rules or open-decisions issue.

## Blocks

- [ ] **A. Overlay script on real filesystems.** Run `run_tests.sh` with `LOWER_PARENT` on NFS, on SMB, on btrfs, on xfs, and `UPPER_PARENT` on ext4, xfs, btrfs. Record every FAIL.
- [ ] **B. Who mounts the overlay.** Compare: (1) a privileged service container mounts it and shares the merged dir with app containers via mount propagation; (2) a Docker local volume with `type=overlay` options; (3) an unprivileged LXC container with `userxattr`. Include seccomp/AppArmor defaults.
- [ ] **C. Immich on the merged view.** External library on the view with full write access.
  - [ ] Delete in the UI and empty the trash: only a whiteout in upper?
  - [ ] Edit description/rating/tags: does the `.xmp` sidecar land in upper?
  - [ ] Upload via app and via public link: where do the files land?
  - [ ] Full scan, thumbnails, ML: does the upper layer grow (no-op copy-ups from read-write opens or chmod)?
  - [ ] Refresh cycle: are albums, faces and edits kept when paths stay the same?
  - [ ] View not mounted: does the guard file stop the container before Immich marks assets offline?
- [ ] **D. PhotoPrism on the merged view.**
  - [ ] Archive + delete permanently: whiteout only?
  - [ ] Web upload, WebDAV, import (import moves files): what appears in upper, does a directory rename hit EXDEV?
  - [ ] Indexing: any copy-up?
- [ ] **E. Refresh cycle end to end** with the reconciler: stop, umount, apply, clean, mount, start, rescan. Measure the downtime. Run it nightly for a week.
- [ ] **F. Copy-up cost over the network.** chmod/utimes on a 2 GB video on an NFS lower: time and upper size.
- [ ] **G. Core on network filesystems.** `test_core.py` with the repo on NFS and on SMB. SQLite manifest on the network mount vs. on local disk. Hardlink availability, rename atomicity, case-insensitive SMB shares. exiftool and par2 code paths.
- [ ] **H. Failure injection.** Kill during refresh; the NAS mount disappears while apps run (stale handle); upper disk full; files larger than 4 GB.
- [ ] **I. Acceptance on the real setup.** A read-only test share on the real NAS, mounted the way production mounts it: re-run block A and measure read throughput.

## Exit criteria

Variant B (overlay view) is adopted if blocks A-E pass without data loss in the master and without the apps losing their own state across a refresh. Otherwise evaluate ZFS/btrfs clones as an optional accelerator or fall back to variant A (read-only mount + API adapters).
