Lab run of 2026-12-23: a throwaway Python prototype of the core (`photogrepo.py`, stdlib only at runtime, SQLite manifest) with 11 automated test cases, all passing on local ext4 (re-run twice). It shows that checksums, scrub, repair, trash and crash-safe ingest can be provided by the software itself, without ZFS or btrfs.

## Commands in the prototype

`init`, `ingest`, `derive`, `trash`, `restore`, `purge`, `verify [--repair]`, `parity`. Every command writes to a journal table.

## Test results

| # | Case | Result |
|---|---|---|
| 1 | Ingest of 309 files into `originals/YYYY/MM/`, idempotent re-run | PASS |
| 2 | Exact duplicate with a different name | PASS |
| 3 | Name collision with different content (no overwrite) | PASS |
| 4 | Interrupted ingest: 5 crash points + real SIGKILL, no half-written file under a final name, nothing lost | PASS |
| 5 | Grouping RAW+JPEG+sidecars and HEIC+MOV, group trash/restore | PASS |
| 6 | Derived copy with lineage: reported as related, not as duplicate | PASS |
| 7 | Trash -> restore; trash -> purge after the deadline (tombstone row stays) | PASS |
| 8 | Verify detects a flipped bit, truncation, a missing file, an unknown file | PASS |
| 9 | Parity repair, and the limit where damage is reported as unrecoverable | PASS |
| 9b | Erasure code unit check, 450 random patterns | PASS |
| 10 | Journal entry for each action | PASS |

Mutation check: disabling crash recovery, dedupe, the code matrix or verify makes the matching tests fail.

## Measurements (2 vCPU with SHA-NI, very fast virtual disk)

| What | Measured |
|---|---|
| sha256, 1 thread | 1.0-1.3 GB/s |
| blake3 (pip wheel), 1 thread | 4.3-5.3 GB/s |
| Full scrub incl. parity self-check | 1194 MB/s, about 1.4 min per 100 GB (CPU-bound) |
| Parity creation, end to end | 157-203 MB/s, about 8.5 min per 100 GB |
| Parity overhead | 6.7 % for 20 MB files, 49 % for 2-40 KB files (about 10 KB fixed cost per file) |
| Ingest | 289 MB/s for 20 MB files, 256 files/s for small files |

Behind a 1 GbE NAS link, storage and network will decide scrub time, not the hash (roughly 15 min per 100 GB, extrapolated, not measured).

## Parity

`par2` was not installable in the lab, and pure-Python `reedsolo` managed only 0.6-1.0 MB/s. The prototype therefore uses its own block-wise Cauchy Reed-Solomon erasure code (2 parity blocks per 32 data blocks, 4 KiB blocks, per-block checksums).

- Repaired: 3 flipped bits, a zeroed 4 KiB block, a 1 MB burst, 200 KB cut off the end.
- Unrecoverable (file left untouched, exit code 1): a 3 MB burst, or 3 damaged blocks in one stripe.
- A missing file cannot be rebuilt. Parity sits on the same filesystem as the data; it complements backup, it does not replace it.

## Immutable view for apps: what actually protects the originals

| Action through the view | Hardlink tree (`cp -al`), root | Hardlinks, originals 0444, non-root app | Read-only bind mount |
|---|---|---|---|
| Truncate / overwrite in place | **original changed** | denied | EROFS |
| chmod / chown | **original changed** | denied | EROFS |
| Delete | original intact | original intact | EROFS |

Only the read-only mount protected the originals against every action, including as root. A hardlink tree is not a copy and is rejected as a protection mechanism.

## Limitations found

- `verify --repair` and `parity` are not crash-journaled yet.
- There is a window between ingest and `parity` in which a file has no parity.
- The manifest lives in `DIR/meta`; on NFS/SMB, SQLite locking is the weakest point. If the manifest is lost, groups, lineage, deadlines and the journal are lost.
- Trash relies on `rename` within one filesystem. One global lock: a long scrub blocks ingest.
- Read-back verification after copy may be answered from the client cache on NFS/SMB.

## Not tested

NFS/SMB/FUSE, case-insensitive targets, the exiftool path (only Pillow EXIF ran, so RAW/HEIC/video dates fall back to mtime), files larger than 256 MB, real power loss, disk full, read errors, concurrent commands.

## Lab artifacts (not in the repo yet)

`photogrepo.py`, `test_core.py`, `fs_view_experiment.sh`, `RESULTS.md`, raw logs.
