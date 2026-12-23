Decisions that came up in the concept and in the lab and need an owner decision before the real implementation starts.

## Repo and manifest

- [ ] Where does the manifest live: on the repo mount (portable, but SQLite locking on NFS/SMB is risky) or on local disk with a regular dump into the repo?
- [ ] Can groups, lineage and trash deadlines be rebuilt from disk if the manifest is lost (e.g. small per-file sidecar records)?
- [ ] Primary hash: sha256 (fast enough with SHA-NI, universal) or blake3 (4x faster, extra dependency)?
- [ ] Is the hash a unique key? Byte-identical sidecars of different photos break file-level dedupe; the prototype dedupes sidecars per group and addresses rows by id.
- [ ] Path layout in the master: `YYYY/MM/name` from EXIF, with which time zone rule (EXIF local time vs. mtime UTC)?

## Lifecycle

- [ ] Trash retention (prototype: 90 days). Should a final purge also reach backups?
- [ ] Re-upload of content that is in the trash: restore it, or skip? Re-upload of purged content: accept as new?
- [ ] Trashing a parent: cascade to derived copies or not? (Trashing an edit never trashes the original.)
- [ ] Late-arriving sidecars and the name-based stem heuristic for groups.
- [ ] Near-duplicates (bursts, messenger copies): report only, or a review workflow?

## Integrity

- [ ] Parity: own erasure code as in the prototype, or `par2` as an external tool? Second copy instead of parity for small files?
- [ ] Parity at ingest time (no unprotected window) vs. as a separate step.
- [ ] Scrub schedule and locking: a long scrub must not block ingest.

## App integration

- [ ] Refresh cadence: nightly, after each ingest batch, or on demand?
- [ ] Path of app uploads, handling of modified files and of renames (see the reconciler-rules issue).
- [ ] Which app metadata goes into the neutral meta store: people, albums, edit recipes, favourites? One-way pull via API or database export.
- [ ] Keep app sidecars separate per app or convert to one common format?
- [ ] Several users with their own libraries?

## Already decided

- The solution must not depend on filesystem features. ZFS/btrfs are optional accelerators only.
- Apps never write to the master. Only the service does.
- A read-only mount (or overlay lower) protects originals; a hardlink tree does not.
- The service runs in a Docker or LXC container and treats the NAS mount as a plain mount.
