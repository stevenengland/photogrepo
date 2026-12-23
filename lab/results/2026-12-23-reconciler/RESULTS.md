# Reconciler: directory renames, redirects, interrupted runs (2026-12-23)

Follows the findings in `../2026-12-23-redirect-dir/RESULTS.md` (cases 7 and 8) and the conflict toggle in
`../2026-12-23-conflicts/RESULTS.md`. "Before" is `reconcile.py` of commit b546818. Usage and rules:
`lab/reconciler/README.md`.

| Log | Command (in `lab/tests/`) | Result |
|---|---|---|
| `test-conflicts.log` | `sudo reconciler/test_conflicts.py` | 673 checks, 0 failed |
| `test-interrupt.log` | `sudo reconciler/test_interrupt.py` | 401 kill points in 20 cases, 40 checks, 0 failed |
| `rd-copy-mv.log` | `sudo python3 redirect-dir/rd.py recon ...` | the 4 copy-and-delete cases are right after one cycle; a redirect is refused |
| `cycle-stub.log` | `reconciler/test_cycle_stub.sh` | `cycle.sh` with a stub `docker`, including the refusal |
| `rehearsal.log` | `reconciler/rehearse_on_copy.sh` | the lab's open conflict settled both ways on copies, nothing lost, source unchanged |
| `previous-version.log`, `interrupt-previous-version.log` | the same tests against b546818 | the bugs below |

## Directory renames with `redirect_dir=nofollow`

The kernel answers EXDEV, a tool such as `mv` then copies and deletes.

| Case | Before | Now |
|---|---|---|
| directory moved, nothing else | skipped in every cycle | moved in the master in one cycle, no delete request counted |
| moved, then a file added, deleted or changed inside | all originals to the trash, copies taken in one cycle later | moved in one cycle, only what the app deleted or replaced is in the trash |
| moved, new directory with new files at the old name | not run | both in the master |
| another app has a changed version or a sidecar for a photo inside | not run | they move along in that app's write layer |
| another app deleted a photo inside | not run | a conflict for that photo (manual, keep, delete); the rest of the directory moves |
| two apps move it to the same name | not run | one move |
| two apps move it to different names | not run | the master holds both copies |

A directory move is split into one rename per file, so there is one code path. The rule "renames are followed" sits in
one function, `rename()`.

## Redirects

If a write layer contains `trusted.overlay.redirect` or `user.overlay.redirect`, `apply` changes nothing for any app,
returns 1, and names the directories in the output and the journal (`refused`). In `cycle.sh` the view check then fails as
well and the apps stay stopped. Tested with `trusted.*`; the kernel does not allow `userxattr` together with
`redirect_dir=on`.

## Interrupted runs

`test_interrupt.py` kills `apply` before every single change it makes (and in the middle of every copy), runs it again
and compares with an undisturbed run. Cases: trash, ingest, renames, directory renames, re-created directories, conflicts
with delete and keep, uploads from the app's own library.

Bugs this showed in b546818. Nothing was lost for good in them:

1. **A photo just taken in was trashed by the next run**: after an upload into a directory the app had created and then
   renamed (15 of 24 kill points), and if another app had deleted the directory it was added to (11 of 20).
2. **Every later run crashed** after an interrupted upload from Immich's own library (9 of 18), with `FileExistsError`.

The first conflict version of today could also bring back a photo whose conflict had been settled as `delete`
(`interrupt-first-conflict-version.log`).

Changed: deletes first, then renames, then additions, for all apps together; markers that hide a directory go before
anything is added to it; each change of a photo in the master is journaled before it is made; `apply-start` and
`apply-end` in the journal show an interrupted run, and the next run removes its half-written files.

## Final loss found and fixed

**A new photo could be finally lost.** An app moves a photo out of a directory, deletes and re-creates the directory, and
saves a new photo under the old name. The cleanup after the rename removed "the whiteout at the old name", which by then
was the new photo. Reproduced with b546818 (`previous-version.log`). Now only real whiteouts are removed.

The other final loss, two trashed versions of one path overwriting each other, is described in
`../2026-12-23-conflicts/RESULTS.md`.

Also fixed: `expect` was wrong when an app replaced a photo by a directory of the same name, which would have left the apps
stopped. Such files are reported and stay in the write layer.

## Known limits

- An app moves photo A onto the name of an existing photo B: A goes to the trash, the app's version of B stays in its
  write layer and is copied to `derived/`. The master keeps the old B. Nothing is lost.
- If two apps put different files under one new name, the second stays in its write layer and reaches the repo
  (`derived/`) one cycle later.
- After an interrupted run a version can be in the trash twice, and a journal entry can exist for a change that was
  only made by the next run.
- `apply` never looks at the content of an upload in Immich's own library again after taking it in.

## Not run

- The new version with the real apps, and with the master on NFS, SMB or rclone (tests ran on local ext4).
- A power cut. The kill test stops the process; it says nothing about data the kernel had not written yet. `apply`
  flushes copied files and the journal, but not directories.
- A kill while `cycle.sh` itself runs. If `apply` crashes, `cycle.sh` goes on and starts the apps as long as the views match
  the expected listing.
- `decide` or a second `apply` at the same time (no lock).

## Later the same day: four fixes after the tests with the real apps

Found in `../2026-12-23-live/`, each reproduced with a test that fails on aa2f49a.

| Defect | Now |
|---|---|
| An open conflict disappeared when the app that had deleted the photo got another file with the same content | stays open, the file is taken in as new (`conflict-copy-after-fixes.log`) |
| After a rename in the master, Immich's sidecar was dropped from the view, and with it description and rating | the sidecar moves along |
| A new photo's sidecar overwrote the copy in `meta/` of an earlier photo with that name | the old copy goes to the trash |
| `cycle.sh` ran PhotoPrism's `index --cleanup`, which empties the database if the library is unreachable | plain `index`; `PP_CLEANUP=1` for the old way |

| Check | Result |
|---|---|
| `test_conflicts.py` (`conflicts-after-fixes.log`) | 706 checks, 0 failed |
| `test_interrupt.py` (`interrupt-after-fixes.log`) | 40 checks, 0 failed |
| soak against an independent model, seeds 301 to 305 and 311 to 315, NFS v4, v3, SMB, local (`soak-after-fixes.log`) | 800 rounds, 4,141 operations, 0 failures |
| `cycle.sh` once with both real apps, nothing to do except the open conflict | both views as expected, originals, copies and trash unchanged, 14.9 s downtime |

The moving sidecar was tested with files, not yet with Immich itself. Without `cleanup`, PhotoPrism keeps entries of deleted
photos: a photo renamed to a name that a deleted one had takes over that entry and loses its own state.
