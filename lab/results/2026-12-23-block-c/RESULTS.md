# Block C: Immich on the view

Immich v4.0.1 by Compose (`lab/apps/immich/`). The external library `/mnt/view` is a Docker volume of type
overlay: lower = read-only, root-squashed NFS v4.2 mount of the master, upper = local ext4.
Test library: 271 files (synthetic JPEG, PNG, MP4, XMP sidecars, 4 public-domain portraits for faces).
Scripts: `lab/tests/block-c/`. Raw output: the `.log` files in this folder. All actions went through the
Immich API, as the web and mobile clients do.

## C1 First scan (`c1-scan.log`)

Scan, thumbnails, metadata, faces, smart search and OCR for 271 assets in 332 s. Afterwards the write
layer had **0 entries** and the master digest was unchanged.
Verdict: reading the whole library through the view writes nothing to it. No copy-up from scanning.

## C2 What each action leaves in the write layer (`c2-actions.log`)

| Action in Immich | Write layer | Master |
|---|---|---|
| Move to trash | nothing | unchanged |
| Empty trash | 1 whiteout | unchanged |
| Permanent delete of a photo with sidecar | 2 whiteouts (photo and `.xmp`) | unchanged |
| Permanent delete of a video | 1 whiteout | unchanged |
| Description, rating | new `<name>.xmp` (818 bytes), photo not copied up | unchanged |
| Date, location, tag | same `.xmp` grows | unchanged |
| Edit on a photo that has a sidecar in the master | replacement `.xmp` in the write layer | unchanged |
| Favourite, archive, album | nothing (database only) | unchanged |
| Crop and rotate | nothing, `isEdited=true` (database only) | unchanged |
| Upload by API | file under Immich's own upload folder, not in the view | unchanged |
| Upload by shared link | same | unchanged |

Verdict: delete and metadata edit work fully and stay in the write layer. Uploads never reach the view;
they land in Immich's internal folder, so the reconciler needs that folder as a second source ("landing
directory"). No app API is needed to find out what the user did.

Not established: where Immich keeps the rendered result of an edited image (the check for it was invalid).
One sidecar comparison (`sudo diff` with process substitution) failed and was not repeated.

## C3 Refresh cycle (`c3-refresh.log`)

The reconciler prototype (`lab/reconciler/`) applied Immich's write layer: 4 files to `trash/`, 2 sidecars
copied to `meta/immich/`, 2 uploads ingested to `originals/eingang/immich/`. 5 new photos were added to
the master at the same time.

- Diff of the master's originals shows exactly these changes.
- View verified against the expected listing (281 files), **downtime 16.9 s** (stop 0.2, reconcile 0.3,
  verify 1.4, start 15.0).
- After the rescan (10 s) Immich's state differs only where it should: asset count 270 to 275, the new
  photos found. Album (4 assets), 4 people with 6 assets each, favourite, archive, `isEdited`,
  description, rating, tags and **all asset ids** unchanged.
- First attempt: the test had removed the Docker volume and the cycle's check recreated it as an empty
  plain volume. The verification found 0 of 281 files, aborted and left the apps stopped. The guard
  worked; `cycle.sh` now checks the volume type.

Verdict: Immich keeps albums, people and edits across a refresh. Assets keep their ids because their paths
in the view do not change.

## C4 NAS not mounted (`c4-guard.log`)

| Situation | Result |
|---|---|
| NAS unmounted, `lowerdir` = subdirectory of the mount | Container start fails with a mount error. Immich never runs on an empty library. Restart policy does not retry; `compose up` after the NAS is back is enough. State identical. |
| NAS unmounted, but the `lowerdir` path exists as an empty directory | Immich starts on an empty view. After a scan: active assets 268 to 2, 279 in trash, all marked offline, album shrinks from 4 to 1, people gone from the listing. |
| Recovery from that: NAS mounted, restart, rescan | State identical to before: assets, album, people, edits all back. |

Verdict: the empty-library case is prevented by the path rule and is recoverable in Immich if it happens
anyway. Immich's trash retention (30 days by default) is the limit for recovery; not tested beyond minutes.

## Joint cycle with PhotoPrism

See `../2026-12-23-block-d/RESULTS.md`, D3.

## Not covered

- The NAS disappearing while Immich is running (block H).
- Immich's own schedule for library scans; the lab triggered the scan through the API.
- Several days of operation (block E), Immich upgrades, mobile clients.
