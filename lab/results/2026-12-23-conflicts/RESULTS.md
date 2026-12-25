# Conflict policy of the reconciler (2026-12-23)

The logs here belong to the first version of the toggle. The same tests were run again on the current version, see
`../2026-12-23-reconciler/`.

Question: one app deletes a file, another app changed or renamed it. Who wins? Owner's decision: a toggle, with
deciding by hand as the default. Usage: `lab/reconciler/README.md`.

| Log | Command | Result |
|---|---|---|
| `test-conflicts.log` | `sudo lab/tests/reconciler/test_conflicts.py` | 528 checks, 0 failed |
| `cycle-stub.log` | `lab/tests/reconciler/test_cycle_stub.sh` | `cycle.sh` with a stub `docker`: policy, threshold, `conflicts` and `decide` arrive; no ABORT |
| `previous-version.log` | `probe_previous_version.py` against `reconcile.py` of commit b546818 | 5 FAIL lines, the four bugs below |
| `rehearsal.log` | `lab/tests/reconciler/rehearse_on_copy.sh` | the lab's open conflict settled both ways on copies, nothing lost |

## What the tests cover

Real overlay mounts on ext4 (kernel 7.0), throwaway data. After every case: each original and each version an app
wrote still exists by sha256, and each re-mounted view equals the expected listing.

- Delete against modify, delete against rename, deleted directory and re-created (opaque) directory with one
  conflicting file. Each with manual, keep and delete by policy, keep and delete by recorded decision, and with
  either app processed first. The opaque case also with `userxattr`.
- Outdated decision (used by nobody, not even by a policy), withdrawn decision, conflict gone before the cycle,
  decision before policy, wrong state id refused.
- Threshold blocks under both policies, nothing changes, the decision survives and is carried out after confirmation.
- Two conflicts in one directory with one decided: both wait.
- File moved out of a directory that is then deleted; upload removed from Immich's own library but changed elsewhere;
  cycle of one app while the other keeps running.
- A second run changes nothing.

## Rehearsal with the open conflict `2023/07/IMG_0140.jpg`

Immich deleted it, PhotoPrism's view holds a changed copy (195361 against 198175 bytes). Copies had the same digest as
the source, and the source digest was the same before and after.

| Decision | Immich's view | PhotoPrism's view | Repo |
|---|---|---|---|
| none | absent, 273 files | changed version, 273 files | untouched |
| keep | original, 274 files | changed version, 273 files | original in `originals/`, changed version in `derived/` |
| delete | absent, 273 files | absent, 272 files | both in `trash/<cycle>/2023/07/`: `IMG_0140.jpg`, `IMG_0140.changed-by-photoprism.jpg` |

The real conflict is still open.

## Bugs found in the earlier version, fixed

1. **An original could be finally lost.** If the same path went to the trash twice in one cycle, the second
   `rename()` replaced the first. Reproduced with three apps (A deletes the file, B re-creates its directory with a new
   file of that name, C deletes the file). The trash now never overwrites.
2. **An undecided conflict inside a re-created directory kept the apps down.** The other files in it were moved to the
   master while the directory stayed hidden, so the view check failed and the cycle ended in ABORT.
3. **A cycle blocked by the threshold did the same** if an app had re-created a master directory.
4. **A cycle for one app alone ignored conflicts** with the other app and carried the delete out.

A conflict was also not seen when the delete came from Immich's own library (an upload removed there, changed in the
other app). It is now.

## Not tested

- The new version with the real apps: not run, because the apps were in use by another test. How Immich and
  PhotoPrism react when a deleted photo comes back after `keep` is therefore unknown.
- The new version with the master on NFS, SMB or rclone (tests ran on local ext4).
- An interruption in the middle of `apply`: tested and fixed later, see `../2026-12-23-reconciler/RESULTS.md`.
- `decide` running at the same moment as `apply` (there is no lock).
