The reconciler is the only component that reads the per-app write layers and turns them into requests against the master repo. These rules follow from the overlayfs lab results. Items marked **decision** are open.

## Mount rules

- Overlay options stay at kernel defaults: `redirect_dir`, `metacopy`, `index`, `xino` off. Otherwise offline changes to the lower layer are not allowed.
- Lower = master repo, mounted read-only for the overlay. Upper and workdir on a local volume: not overlayfs, not FUSE, not NFS/SMB.
- In unprivileged containers mount with `-o userxattr`. The classifier must understand char-device whiteouts and `trusted.overlay.*` / `user.overlay.*` markers.
- The lower layer is only changed while the view is unmounted: stop app, umount, apply, clean upper, mount, start app, rescan.
- Never rely on inode numbers.

## Classification of the upper layer

| Found in upper | Meaning | Action |
|---|---|---|
| Whiteout for a file | App deleted the file | Delete request -> trash with retention |
| Whiteout for a directory | App deleted the whole tree | Expand to every lower file below it, then as above |
| Opaque directory | Directory was deleted and recreated | Every lower file below it that is not in upper is a delete request |
| File that exists in lower, same sha256 | No-op copy-up (chmod, utimes, read-write open) | Drop from upper at the next refresh |
| File that exists in lower, different sha256 | Overwrite, or delete + recreate (indistinguishable) | Derived working copy with lineage to the lower hash |
| New file + whiteout elsewhere with the same sha256 as the lower file | Rename | **decision**: follow the rename in the master, or keep it as view-only state |
| New media file | Upload or export | Ingest |
| New sidecar (`.xmp`, `.yml`, `.json`) | App metadata | Keep in upper so the app keeps seeing it; copy to the meta store keyed by the parent hash |

## Cleanup invariants

1. An upper entry is removed in the same offline window in which its effect lands in the lower layer.
2. No whiteout may remain for a name that no longer exists in lower (it would hide a later file with that name).
3. No opaque directory may remain after it has been processed (it would hide files added to lower).
4. No copy-up may remain for a file removed from lower (it would keep the file visible).
5. After each refresh the reconciler compares the merged listing with the listing expected from the manifest. The kernel reports none of these inconsistencies.

## Safety rules

- Mass-delete threshold: more than N delete requests in one cycle need confirmation.
- Two apps disagree (one deletes, one edits the same file): report, do nothing automatically.
- Every request and every applied change goes into the journal.

## Open decisions

- **Path of app uploads.** If a file uploaded through an app is ingested to a different path than the app wrote it to, the app sees delete + new and loses its own metadata for that asset. Either the master keeps the app-relative path for such files, or the file stays in upper permanently.
- **Modified files.** After ingesting the derived copy: keep the modified file in upper so the app still sees its edit at the old path?
- **Renames.** A rename costs a full copy in upper until it is resolved. Follow app renames in the master or not?
- **Directory renames** return EXDEV. Check whether Immich and PhotoPrism fall back to copy + delete.
- **Near-real-time requests.** Watching the upper layer with inotify works; do we want delete requests to reach the trash before the next refresh?
