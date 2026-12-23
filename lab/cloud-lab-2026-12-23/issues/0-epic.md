photogrepo restarts from scratch under the same name. The old Django pilot in this repo is superseded.

## Goal

A single-point-of-truth master repo for original photos and videos. Photo apps such as Immich and PhotoPrism are replaceable front ends: they get full functionality on a view of the repo, but can never damage the originals. The service runs in a Docker or LXC container on any Linux filesystem; a NAS mount is transparent to it.

## Requirements

| # | Requirement |
|---|---|
| R1 | Immutable originals: no app can overwrite or finally delete one |
| R2 | One write path: new files reach the repo only through ingest |
| R3 | Exact duplicate detection by content hash; derived files are related, not duplicates |
| R4 | Delete is a request: trash with retention, then final purge |
| R5 | Integrity: bit errors are detected and repaired |
| R6 | Upload through apps (e.g. drop link for third parties) ends up in the master |
| R7 | Edits are possible; the original stays, the edit is linked to it |
| R8 | Selected app metadata (e.g. people) can be pulled into a neutral meta store |
| R9 | App-agnostic: switching or adding an app needs little app-specific code |
| R10 | Every change is traceable: who, when, what |
| R11 | Filesystem-independent: checksums, repair, trash and immutable views are provided by the software; ZFS/btrfs are optional accelerators |

## Architecture

- **Core (same in every variant):** landing zone -> ingest (hash, dedupe, date, grouping) -> master repo; manifest + journal; meta store; trash; scrub + parity; backup.
- **App integration, variant B (preferred):** each app gets a writable overlay view: lower = read-only master, upper = per-app write layer. Deletes become markers, writes become copies, new files stay in the write layer. A reconciler reads the write layers and files requests against the master. No app API in the critical path.
- **Variant A (fallback):** read-only mount plus one API adapter per app.
- **Known limit of any filesystem layer:** crops in Immich, albums and recognised people are database rows of the app, not files. Pulling them into the meta store needs an API or database export in both variants.

## What the documentation says about the apps

- Immich external libraries: with a read-only mount, metadata edits fail silently; with a writable mount Immich can delete the files. Files missing on disk are moved to Immich's trash on rescan and removed after 30 days. ([libraries](https://docs.immich.app/features/libraries/), [XMP sidecars](https://docs.immich.app/features/xmp-sidecars))
- Immich edits (crop, rotate, mirror) are stored in the database; the original is not modified. ([release 2.5.0](https://immich.app/blog/v2.5.0-release))
- PhotoPrism keeps sidecars, cache and thumbnails in a separate storage folder; uploads and imports write into the originals folder; permanent delete removes originals from the filesystem. ([folders](https://docs.photoprism.app/user-guide/backups/folders), [delete](https://docs.photoprism.app/user-guide/organize/delete/))
- overlayfs: layers must not change while mounted; offline lower changes are allowed only without metacopy, index, xino, redirect_dir. ([kernel docs](https://docs.kernel.org/next/filesystems/overlayfs.html))

## Roadmap

1. Core: ingest, manifest, trash, scrub, parity, backup.
2. Prototype of the overlay view with Immich and PhotoPrism on a test VM.
3. Decision: variant B, or fallback.
4. Reconciler service.
5. Upload path for third parties.
6. Optional metadata pull into the meta store.
7. Optional live view (own FUSE filesystem) if the refresh delay hurts.

## Sub-issues

- Lab results: overlayfs as per-app write layer
- Lab results: FS-agnostic core prototype
- Design: reconciler rules for the per-app write layer
- VM test plan
- Open design decisions

## Working agreement for sessions

Read this issue and the VM test plan first. Record results as comments on the block you worked on. Report only what was actually run.
