# photogrepo core prototype - results

Lab run of 2026-12-23 in a throwaway VM: 2 vCPU Xeon 2.3 GHz (SHA-NI, AVX-512), 7 GB RAM,
ext4 on a very fast virtual disk (1 GiB O_DIRECT read measured at 2.8 GB/s), Python 3.13, root.
Everything below was actually executed here; anything not run is listed under "Not tested".

Files: `photogrepo.py` (CLI, ~1280 lines, stdlib only at runtime), `test_core.py`, `fs_view_experiment.sh`
and the raw evidence `test_run.log`, `test_results.json`, `bench_results.json`, `fs_view_experiment.log`.

## Tooling that was / was not available

| Tool | Result | Consequence |
|---|---|---|
| `apt-get install par2 libimage-exiftool-perl e2fsprogs` | failed: "Unable to locate package par2 / libimage-exiftool-perl" (e2fsprogs was already present) | no `par2`, no `exiftool` |
| `pip install blake3 reedsolo` | ok (blake3 1.0.12, reedsolo 1.7.0) | used for benchmarks only |
| Pillow 13 | already installed | real JPEGs with EXIF in tests; EXIF date + dHash in the prototype |
| `mount --bind`, `setpriv`, `chattr` | work in this VM | view experiment could run completely |

Parity implementation actually used: **own block-wise Cauchy Reed-Solomon erasure code over GF(2^8),
stdlib only** (`bytes.translate` for GF multiplication, big-int XOR). Not par2 (not installable), and not
`reedsolo` as codec: pure-Python reedsolo measured 0.6-1.0 MB/s (about 35 h per 100 GB). reedsolo was only
used to cross-check the GF(256) multiplication table (matches).

## Test results (`python3 test_core.py`: 11/11 PASS in ~15 s; `pytest`: 11 passed)

| # | Case | Result | What was checked |
|---|---|---|---|
| 1 | ingest basic + idempotent re-run | PASS | 309 files (300 small, 5 x 20 MB, 4 EXIF JPEGs): all hashes equal to source, landing emptied, `originals/YYYY/MM/name`; JPEGs filed by EXIF date (2015/03 ...) although mtime said 2022; empty re-run = no-op; same 309 files dropped again = 309 duplicates, nothing new on disk |
| 2 | exact duplicate, different name | PASS | one file kept, `duplicate` journal entry points to the existing path; two identical files in one run -> 1 ingested + 1 duplicate; empty file rejected and left in landing |
| 3 | name collision, different content | PASS | `IMG_0001.JPG`, `_1`, `_2`, `_3` coexist, first file byte-identical; RAW+JPEG where only the JPEG name is taken get the same new stem (`IMG_0001_4.*`); no-overwrite also holds with `os.link` disabled (simulated FS without hardlinks) |
| 4 | interrupted ingest | PASS | hard exit at 5 points (after intent, mid copy of a 20 MB file, after copy, **after rename/before manifest write**, after manifest/before landing removal) + real SIGKILL twice during a 300-file ingest. After every crash: no partial file under a final name (partial data only as `.pgtmp-*`), no file lost. Re-run: exactly one manifest row and one file per source, temp files gone, landing empty, verify clean |
| 5 | grouping + group trash/restore | PASS | CR2+JPG+`.JPG.xmp`+`.xmp` one group and one directory (sidecar mtime 200 days later); HEIC+MOV one group; trash via RAW hash moves all 4, restore via sidecar hash brings all 4 back; a crash in the middle of a group trash is rolled forward |
| 6 | derive / lineage | PASS | parent + child both active, `derived_from` set, no duplicate event; near-duplicate report lists parent/child under `related`, while an unrelated re-encode of the same picture is flagged `near_duplicate`; identical-bytes "edit" is a duplicate, not a child; trashing the child leaves the parent |
| 7 | trash -> restore, trash -> purge | PASS | round trip byte-identical at the same relpath; deadline = now + 90 d; `purge --now +89d` keeps, `+91d` deletes; manifest row stays as `deleted` tombstone, parity file removed |
| 8 | verify detects damage | PASS | one flipped bit, file truncated by 100 bytes, deleted file, unknown extra file, plus a flipped bit in a trashed file: all reported, exit code 1 |
| 9 | parity repair + limit | PASS | 20 MB files: 3 flipped bits; zeroed 4 KiB (straddling two blocks); zeroed 1 MB burst; 200 KB cut off the end; flipped bit in a small file -> all repaired, sha256 matches again. Limits: 3 MB zeroed, and only 12 KiB placed in 3 blocks of one stripe -> `unrecoverable`, file bytes untouched, exit 1. Damaged parity file detected and rebuilt. `parity` refuses to cover an already corrupt file |
| 9b | erasure code unit check | PASS | 450 random erasure patterns over two small code configurations |
| 10 | journal | PASS | entries with actor, timestamp, hash, JSON details for init, ingest, duplicate, derive, parity_create, verify, verify_corrupt, repair, trash, restore, purge |

Mutation check (tests have teeth): disabling crash recovery fails 4+5; disabling dedupe fails 1, 2, 5, 6, 10;
breaking the code matrix fails 9+9b; making verify always say "ok" fails 8, 9, 10.

## Measurements

| What | Measured | Note |
|---|---|---|
| sha256 (hashlib/OpenSSL, 1 thread) | 1.0-1.3 GB/s in RAM, 1.28-1.42 GB/s on a 256 MB file | CPU has SHA-NI; without it expect much less (not measured) |
| blake3 (pip wheel) | 4.3-5.3 GB/s 1 thread, 7.7-9.9 GB/s with 2 threads | 4-7x sha256 |
| blake2b (stdlib) | 0.76-0.82 GB/s | |
| full scrub (`verify`, 2 GB repo of 100 x 20 MB, incl. parity self-check) | 1194 MB/s | data came from page cache / very fast disk |
| parity creation end to end (read, sha256 check, block checksums, encode, write, fsync) | 157-203 MB/s (197 MB/s on the 2 GB repo) | single core; encode alone 275-417 MB/s |
| parity overhead | 6.71 % for 20 MB files, 6.67 % at 256 MB | 2 parity per 32 data blocks + 8-byte checksum per 4 KiB block |
| parity overhead, small files | 48.9 % for 1000 files of 2-40 KB | fixed cost of about 10 KB per file |
| ingest | 289 MB/s for 100 x 20 MB; 256 files/s for 1000 small files | 3 passes: hash source, copy, read back; 3 SQLite commits per file |
| reedsolo pure Python RS(255,239) | 0.6-1.0 MB/s | reason it was not used as codec |

Scrub time per 100 GB:
- CPU bound on this VM: sha256 about **1.4 min** (100e9 / 1194e6 = 84 s); blake3 would be under 30 s.
- Parity creation: about **8.5 min** per 100 GB (once per file, single core).
- Extrapolated, not measured: a NAS behind 1 GbE (about 110 MB/s) needs roughly 15 min per 100 GB, so storage and
  network decide scrub time, not the hash. sha256 is fine as primary hash on SHA-NI hardware.

## Immutable view for apps: hardlink tree vs read-only bind mount (`fs_view_experiment.log`)

| Action through the view | (a) hardlink tree, root | (a2) hardlinks, originals 0444, app as uid 65534 | (b) ro bind mount, root |
|---|---|---|---|
| truncate (`: > file`) | **original changed** (size 0) | denied (EACCES), original unchanged | EROFS, unchanged |
| in-place overwrite (`dd conv=notrunc`) | **original changed** | denied, unchanged | EROFS, unchanged |
| write temp + rename over the name | original unchanged (link broken) | - | EROFS |
| delete | original unchanged (link count 2 -> 1) | allowed, original unchanged | EROFS |
| chmod | **original mode changed** (same inode) | denied | EROFS |
| same file opened by root | - | **original changed** (root ignores 0444) | - |

- Same inode in both trees (inode 852074, links=2): a hardlink tree is not a copy. It protects against delete and
  rename only. `chown -R` on the view also chowned the originals.
- **Only the read-only bind mount protected the originals against every tested action, including as root.**
  It is a live view (a file added by the service appeared immediately) and is what `docker -v ...:ro` does.
- Hardlink tree + read-only file modes + non-root app gives "app may delete from its view, cannot alter bytes",
  which could carry delete requests, but it depends on the app never running as root, needs one filesystem with
  hardlink support, and shares mode/owner with the original.
- `chattr +i` (tried for comparison) blocks writes even for root but also blocks delete in the view and new
  hardlinks, and is filesystem specific.

## Design notes and limitations found

Crash safety
- Ingest, group trash, restore and purge go through a `pending` intent table and are rolled forward/back by the
  next mutating command. Not covered: `verify --repair` and `parity` (a crash leaves a `.pgtmp-repair-*` or
  `.par.tmp` file; verify reports the former as unknown, nothing cleans it).
- Journal is at-least-once: a crash between the `duplicate` journal entry and removing the landing file logs the
  duplicate again on re-run.
- Repair overwrites the corrupt file via atomic replace; the corrupt version is not kept for forensics.
- Read-back verification after copy uses `posix_fadvise(DONTNEED)`; I could not confirm the bytes really came
  from the device, and on NFS/SMB the client cache may answer.
- There is a window between ingest and `parity` in which a file has no parity.

Filesystem independence
- Atomic no-overwrite publish uses `link()`+`unlink()`; fallback for filesystems without hardlinks is check+rename
  (only safe because of the single-writer lock). Directory fsync errors are ignored.
- The SQLite manifest sits in `DIR/meta` as specified. On NFS/SMB that is the weakest point (file locking,
  `flock`); likely better on local disk with a regular dump into the repo.
- If the manifest is lost, groups, lineage, trash deadlines and the journal are lost; the prototype cannot
  rebuild them from disk.
- Trash relies on `rename` inside one filesystem.

Parity
- Guaranteed: any 2 damaged 4 KiB blocks per segment (<= 64 MiB), and one contiguous burst up to 2*S blocks
  (about 1.3 MB for a 20 MB file, 4 MiB for files >= 64 MiB). 3 damaged blocks in one stripe are fatal.
- A missing file cannot be rebuilt; parity lives on the same filesystem as the data. It complements backup.
- Small files (sidecars) cost about 10 KB parity each; a plain second copy would be simpler for them.

Behaviour decided ad hoc (needs a product decision)
- Byte-identical sidecars of different photos: file-level dedupe would have deleted the second photo's sidecar.
  Prototype dedupes sidecars only inside their group, so one hash can have several rows; `trash HASH` is then
  refused as ambiguous and `id:N` must be used. Uniqueness is on relpath, not hash.
- Re-upload of content that is in trash: restored (config `reingest_trashed=restore|skip`). Re-upload of purged
  content: accepted as new.
- Derived files get their own group, so trashing an edit never trashes the original; trashing the parent does
  not cascade to edits.
- A RAW arriving after its already ingested JPEG joins the JPEG's group and directory.
- Late-arriving sidecars (no partner in the same landing dir) become their own group.
- Group stem heuristic is name based (`IMG_1.v2.xmp` would join `IMG_1`).
- EXIF time is naive local time, mtime is taken as UTC: month folder can differ around midnight at month end.
- One global lock: a long scrub blocks ingest.

## Not tested
- Any filesystem other than local ext4 (no NFS, SMB, FUSE, btrfs, ZFS, case-insensitive targets).
- exiftool code path (not installable); RAW/HEIC/video dates therefore fall back to mtime. Only Pillow EXIF ran.
- Files larger than about 256 MB, multi-segment parity repair on real large files (multi-segment logic was only
  exercised with small block sizes in 9b), real power loss (only process kill), disk-full, read errors (EIO),
  "file still uploading" detection, concurrent commands.
