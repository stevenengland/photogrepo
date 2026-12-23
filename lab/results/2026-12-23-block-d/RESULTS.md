# Block D: PhotoPrism on the view, and the joint refresh cycle

PhotoPrism build 261029 by Compose (`lab/apps/photoprism/`), unprivileged, Docker defaults, MariaDB 11.
`/photoprism/originals` is a Docker volume of type overlay: lower = read-only, root-squashed NFS v4.2 mount
of the master, upper = local ext4. Scripts: `lab/tests/block-d/`. Raw output: the `.log` files here.
Actions went through PhotoPrism's web API and WebDAV.

## D1 First index (`d1-index.log`)

327 files indexed in 1 min 56 s, faces in 32 s: 273 photos, 2 videos, 4 face clusters. Write layer
**0 entries**, master unchanged. Sidecars (275 YAML, 2 JPEG) and cache went to PhotoPrism's storage folder.
Verdict: indexing writes nothing to the view.

## D2 What each action leaves in the write layer (`d2-actions.log`, `d2b-webdav.log`)

| Action in PhotoPrism | Write layer | Master |
|---|---|---|
| Archive | nothing | unchanged |
| Permanent delete | 1 whiteout | unchanged |
| Permanent delete of a photo stacked with an `.xmp` | 2 whiteouts | unchanged |
| Permanent delete of a video | 1 whiteout | unchanged |
| Title, caption, date, favourite | nothing; YAML in `storage/sidecar/` | unchanged |
| Label, album | nothing; YAML in `storage/backup/albums/` | unchanged |
| Naming a face cluster | nothing (database) | unchanged |
| Web upload (2 files) | new files `2022/01/<date>_<hash>.jpg` | unchanged |
| Import with "move" (3 files) | new files, import folder emptied | unchanged |
| WebDAV MKCOL, PUT, MOVE of a new file or new directory | new files; a renamed new directory is marked opaque | unchanged |
| WebDAV MOVE of a master file | copy at the new name plus whiteout; classifier pairs them as `rename` | unchanged |
| **WebDAV MOVE of a master directory** | **HTTP 403, log `invalid cross-device link`, nothing changed** | unchanged |
| WebDAV DELETE of a master directory | one whiteout for the directory | unchanged |

Verdict: delete, metadata edit, upload and import work fully. PhotoPrism keeps metadata in its own storage
folder, so nothing of it reaches the view, and its uploads land in the view at a path PhotoPrism chooses.

One function is lost: **renaming a directory that exists in the master fails** (EXDEV). This is overlayfs
with `redirect_dir` off; PhotoPrism does not fall back to copy and delete. Turning `redirect_dir` on would
make it work but puts redirect xattrs into the write layer that the reconciler would have to follow, and
it is the option the cloud lab advised against. Left off; listed as an open decision.

## D3 Joint refresh cycle for both apps (`d3-cycle.log`)

Extra actions before the cycle: a tool rewrote a photo inside PhotoPrism's view (`exiftool -Rating=5`),
Immich deleted the same photo (a conflict), and a file in PhotoPrism's view was touched (no-op copy-up).

Plan: Immich 1 new sidecar, 1 modified sidecar, 1 delete. PhotoPrism 6 new files, 4 deletes, 1 directory
delete (9 files), 1 rename, 1 modified photo, 1 metadata-only copy-up. 14 delete requests, 1 conflict.

| Step | Result |
|---|---|
| Cycle with mass-delete threshold 5 | Reconciler refuses: `blocked=14 ... nothing applied, confirmation needed`. Master originals byte-identical before and after. Both views verified, apps restarted. Downtime 36.9 s. |
| Cycle with deletes confirmed | applied 15, skipped 2 (both sides of the conflict). Downtime **20.6 s** (stop 5.3, reconcile 0.6, verify 1.8, start 12.9). Rescan of both apps finished 21.8 s after start. |
| Master after the cycle | 7 files added (5 uploads, 1 WebDAV file, the renamed file at its new path), 14 paths gone from `originals/` (13 to `trash/<cycle>/`, 1 by the rename). Nothing else differs. |
| Journal | 13 trash, 6 ingest, 1 rename, 2 sidecar-to-meta, 1 drop-noop-copy, 1 drop-opaque-marker, 1 conflict |
| Write layers after the cycle | Immich: its 2 sidecars and the whiteout of the conflict file. PhotoPrism: the modified conflict file. Everything else is gone. |
| Immich state | assets 274 to 268, 13 assets in trash and marked offline. Album, people, favourite, edits, ids of all other assets unchanged. |
| PhotoPrism state | photos 276 to 268. Album, named person, edited title, caption, label, favourite unchanged. The renamed photo keeps its uid. |

Findings:

1. **Master and app state survive a full cycle for both apps.** No original was changed or finally deleted;
   every delete is in `trash/` and in the journal.
2. **A delete in one app reaches the other app as "offline, in trash"**, not as a silent disappearance.
   In Immich the 13 files PhotoPrism deleted sit in Immich's trash until its retention ends.
3. **A rename in one app is a new asset in the other.** Immich shows the old path as trashed and offline
   and the new path as a new asset with a new id (step 8 of the log). Album membership, favourite and
   faces of that photo in Immich do not follow (corrected later: album and favourite are lost, the person is recognised
   again, see `../2026-12-23-live/RESULTS.md`). PhotoPrism itself kept the uid and set a new generated
   title ("Moved / 2023").
4. **The conflict stayed visible and unresolved**, as the rules in #27 ask: Immich keeps its whiteout,
   PhotoPrism keeps its modified copy, the master keeps the original, the journal has a `conflict` entry.
   Until someone decides, the two apps show different states for that photo, and every later cycle will
   report it again.
5. **The mass-delete guard works** and leaves both apps running on the unchanged state.
6. A bug in the prototype surfaced and was fixed before this run: an opaque marker on a directory that
   was ingested stayed in the write layer and would have hidden the directory's future content. The
   reconciler now removes such markers and the expected-listing check would catch a leftover.

## Not covered

- `rename_dir` in the reconciler (the prototype skips it). Corrected later: it does occur with `redirect_dir` off, when a tool
  copies and deletes as `mv` does; handled since aa2f49a.
- PhotoPrism's own schedule for indexing; the lab ran `photoprism index --cleanup` through `docker exec`.
- PhotoPrism in an LXC container, PhotoPrism with SQLite on the view, several users.
- Several days of operation (block E) and failure injection (block H).
