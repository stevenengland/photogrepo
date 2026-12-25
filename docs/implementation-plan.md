# Implementation plan

Status: proposal for the owner, 24.12.2026. Nothing here is built yet. The design is `docs/architecture.md`; this plan does not change it. Holes found while planning are in section 7; a step closes each one, and `docs/architecture.md` is already corrected where it was wrong.

**How to read it.** One step is one pull request. Acceptance criteria are tagged `(behavior)` or `(structural)`; the first one proves the whole path.
"Verify": **U** = unit test without root, runs in CI. **V** = root test on the lab VM. **A** = with real Immich and PhotoPrism on the lab VM.
Sizes: S, M, L. There is no L; those were split. Lab paths are paths on the lab branch (section 6). Short names for the lab results:

| Short | File | Short | File |
|---|---|---|---|
| names-R | `lab/results/2026-12-24-names/RESULTS.md` | rclone-R | `lab/results/2026-12-23-rclone/RESULTS.md` |
| deploy-R | `lab/results/2026-12-24-deploy/RESULTS.md` | A-R, B-R, C-R, D-R | `lab/results/2026-12-23-block-{a,b,c,d}/RESULTS.md` |
| live-R | `lab/results/2026-12-23-live/RESULTS.md` | core-R | `lab/cloud-lab-2026-12-23/core/RESULTS.md` |
| recon-R | `lab/results/2026-12-23-reconciler/RESULTS.md` | conflicts-R | `lab/results/2026-12-23-conflicts/RESULTS.md` |

See the [PR #31 review and staged rollout](lab-review.md) for proposed safety gates and additional experiments.

## 1 Overview

| Milestone | Steps | What the owner can do afterwards | Real photos? |
|---|---|---|---|
| M1 One thin path | 1 to 6 | Test any machine with `photogrepo check`. See a small library in stand-in apps; delete, upload, rename and edit there | no |
| M2 Nothing gets lost | 7 to 16 | Leave the service running. It survives kills, writers, conflicts, mass deletes and a dead NAS mount | no |
| M3 Both real apps | 17 to 23 | Use Immich and PhotoPrism on the lab VM, take over an existing library, undo deletes, restore the database | no, a copy at most |
| **M4 Real photos** | 24, 25 | Daily use with the real library | **yes, after the gate in step 25** |
| M5 Daily comfort | 26, 27 | Drop files into the landing directory, check the archive for damage | yes |

**M4 is the first milestone that is useful with real photos and safe for them.** Before it, only test photos or a copy.
Until M5, new photos come in through the apps (Immich upload, PhotoPrism upload), not through the landing directory.

### How the three prototypes are merged

This is the hardest part. The rules for it, used by steps 4 to 12:

| Question | Rule | From |
|---|---|---|
| What is a photo? | An ID. Found by the ID stored on the file first, by content second | `names.py`: `read_app`, `tag` |
| May a mounted write layer be changed? | Never. It is only read; every renewal builds a new one. So a repeated pass sees the same input | `live.py`: `cut`; not `reconcile.py`, which cleans in place |
| What was already handled? | A table per app and view generation: path, size, time, content | `live.py`: the "ledger" in `run` |
| What does a delete count against? | Only the version that this app's view showed. Otherwise it is a conflict | `live.py`: `base`; `names.py`: `shown` |
| In which order? | Deletes first, then additions. A change is recorded before it is made | `reconcile.py`: `apply_plan`; core prototype: `pend`, `recover` |
| Which view is active after a crash? | Ask the kernel what is mounted, not the database | new, not tested in the lab |
| App renames | Never reach the master. So `Follower` and `rename` of `reconcile.py` are not needed | `docs/architecture.md` section 1 |

## 2 Order and dependencies

```mermaid
graph TD
  subgraph M1[M1 One thin path]
    1[1 Fresh repository] --> 2[2 check] --> 3[3 Show master in a view] --> 4[4 Delete, upload, rename]
    4 --> 5[5 Second app, name policies] --> 6[6 Edits and sidecars]
  end
  subgraph M2[M2 Nothing gets lost]
    6 --> 7[7 Random test] --> 8[8 Killed at any point]
    7 --> 9[9 Conflicts] --> 10[10 Mass-delete brake]
    8 --> 11[11 Freeze, open files] --> 12[12 Short freeze]
    12 --> 13[13 Service loop] --> 14[14 rclone and NFS] --> 15[15 Changes by others]
    14 --> 16[16 Dead master]
  end
  subgraph M3[M3 Both real apps]
    16 --> 17[17 Real apps] --> 18[18 Immich uploads]
    17 --> 19[19 Photo groups]
    15 --> 20[20 100,000 files]
    18 --> 21[21 Dump and restore] --> 22[22 First import]
    9 --> 23[23 Undo and names commands]
  end
  subgraph M4[M4 Real photos]
    10 --> 24[24 Break it on purpose]
    19 --> 24
    20 --> 24
    22 --> 24
    23 --> 24
    24 --> 25[25 Trial and gate]
  end
  subgraph M5[M5 Daily comfort]
    25 --> 26[26 Landing directory]
    25 --> 27[27 Archive check]
  end
```

## 3 Steps

### M1 One thin path

Stand-in apps are small containers, as in `lab/tests/deploy/`. Until step 11 they must be idle during a pass.

**1. Fresh start for the repository** (S, depends on: none)
What: remove the Django pilot (section 6). New package `src/photogrepo` with the parts of architecture section 3, command `photogrepo`, `tests/unit`, `tests/vm`, a new CI job. Bring `docs/` to master.
Builds on: `docs/architecture.md` section 3; old `setup.cfg`, `.github/workflows/code_checks.yml`.
- (behavior) `photogrepo --version` works from a fresh checkout, and CI runs the unit tests on a pull request.
- (structural) No Django, no `config/`, no `manage.py`. `core` imports neither `os` nor `subprocess`; a test checks that.
- (structural) `.gitignore` no longer hides `*.log` and `lib/`; that already hid lab files once (commit fa7a77c).

Verify: U.

**2. `photogrepo check`: can this machine do it?** (M, depends on: 1)
What: the container image, and a self-test with a few test files that tries everything the design needs, including one small renewal. It answers "VM or LXC?" before anything else is built.
Builds on: `lab/tests/live/swapview.py` `swap`; `lab/tests/deploy/svc.py` `OPTS`; `lab/results/2026-12-24-names/kernel-probe.log`; `lab/tests/live/live.py` `writer_open`; deploy-R findings 1 and 5; A-R 1.5.
- (behavior) In the image, with the rights from the Compose file, it reports OK on the lab VM and, with `userxattr`, in an unprivileged LXC container.
- (behavior) After a master file was replaced under a mounted view, the renewed view shows the new content.
- (behavior) It names what is missing: a right, a kernel function, a write layer on NFS or SMB, or a view directory that is not shared.
- (behavior) It detects a file that a program running as another user holds open for writing (section 7, no. 2).

Verify: V. The owner can also run it on the machine meant for real use; it touches only its own test files.

**3. Show the master in one view** (M, depends on: 2)
What: `photogrepo pass` lists the master, gives every photo an ID, builds a names layer and mounts the view. `photogrepo status` shows the result.
Builds on: `lab/names/names.py` `read_master`, `add`, `assign`, `build`, `read_layer`; `svc.py` `renew`; names-R "How it works".
- (behavior) A container without extra rights lists and reads every photo, also files that are mode 600 of another owner on the master.
- (behavior) An unreadable or empty master stops the pass. It is never taken for "all photos deleted".
- (behavior) NAS system files (`@eaDir`, `#recycle`, `Thumbs.db`, `.DS_Store`) do not become photos.
- (structural) SQLite on local disk; the unit tests of `core` use no files.

Verify: U, V.

**4. Carry a delete, an upload and a rename back** (M, depends on: 3)
What: read the write layer of one app and act on it. The complete circle for one app.
Builds on: `names.py` `scan`, `read_app`, `copy_in`, `cycle`; `lab/cloud-lab-2026-12-23/core/photogrepo.py` `pend`, `recover`, `link_noreplace`; D-R section D2; recon-R "Directory renames".
- (behavior) The app deletes, uploads and renames, then one pass runs: the original is in `trash/`, the upload is in `originals/`, the renamed file kept its name in the master and has the new one in the app.
- (behavior) A directory moved by `mv` counts as renames, not as deletes.
- (behavior) Two files trashed under one path both survive, also after the pass counter was reset.
- (behavior) Unfinished names such as `x.jpg.part` and unknown file types stay in the write layer and appear in `status` (section 7, no. 6).
- (structural) Every change of the master has a record in the database before it happens.

Verify: U, V.

**5. A second app, and name policies** (M, depends on: 4)
What: several apps, each with its own names; policies `stable` and `follow`.
Builds on: `names.py` `free`, `assign`; `lab/tests/deploy/common.sh` `user_actions`; names-R table "How it works".
- (behavior) A file renamed in the master keeps its old name in the `stable` app and gets the new one in the `follow` app. A name the app chose itself stays in both cases.
- (behavior) A delete in one app under its own name hits the right original, and the photo is gone in both.
- (behavior) A name that another photo had in that app is not given out again; the new photo becomes `name (2).jpg`.
- (behavior) A deleted photo that comes back gets its old ID and, with `stable`, its old name.

Verify: U, V.

**6. Edits and sidecars** (M, depends on: 5)
What: edited versions stay with their app, with a copy in `derived/`. Sidecars stay with their app, with a copy in `meta/<app>/`, stored by photo ID.
Builds on: `names.py` `cycle` (versions, `keep`, sidecars); `lab/tests/reconciler/test_conflicts.py` `sidecar_versions_in_meta`, `sidecar_follows_master_rename`; recon-R last section.
- (behavior) After an edit in one app the original is unchanged, only that app shows the edit, and `derived/` has a copy.
- (behavior) A photo renamed and edited in the same moment keeps its ID.
- (behavior) A sidecar follows its photo after a rename in the master. A new photo's sidecar never overwrites the copy of an earlier photo.
- (behavior) The new write layer has owner, mode and time as before, and no overlay attributes of the old one.

Verify: U, V.

### M2 Nothing gets lost

**7. The lab's random test runs against the new code** (M, depends on: 6)
What: port the soak with its independent model. From now on every step must pass it.
Builds on: `lab/tests/names/soak.py` (`master_op`, `app_op`, `check`), `lab/tests/live/p4_soak.py` for operations `soak.py` lacks.
- (behavior) At least the lab's 26 seeds and 2,320 rounds pass on a local master with both xattr kinds.
- (behavior) With one safety rule switched off in the code, the test fails. So it can really find mistakes.
- (structural) The model shares no code with the product; `make test-vm` runs a short version.

Verify: V.

**8. Killed at any point** (M, depends on: 7)
What: finish or undo an interrupted pass, including building layers and swapping views.
Builds on: `lab/tests/reconciler/killer.py`, `test_interrupt.py` (20 cases, `outcome`); core prototype `_recover_ingest`, `_apply_trash`; recon-R "Interrupted runs".
- (behavior) Killed before each single change and in the middle of each copy, then run again: same end state as an undisturbed run, nothing lost, nothing taken in twice.
- (behavior) Killed between attaching the new view and removing the old one: the next start settles on one view and loses no write.
- (behavior) No half-written file remains after the second run.

Verify: V. A power cut is step 24.

**9. Conflicts** (M, depends on: 7)
What: `conflicts` and `decide`, with `ON_CONFLICT=manual|keep|delete`.
Builds on: `reconcile.py` `describe_conflict`, `resolve`, `decide`; `test_conflicts.py` `scenario`, `outdated_decision`, `conflict_survives_a_copy`; `lab/reconciler/README.md` "Conflicts". Cases with "delete against rename" change their meaning: a rename is private now, so the delete goes through.
- (behavior) One app deletes, another edited: nothing changes until `decide`; then the next pass carries it out, both ways.
- (behavior) A decision made for an older state is not used, whatever the policy says.
- (behavior) An open conflict survives renewals, restarts, and a copy with the same content.
- (behavior) The app that deleted the photo puts a file at that name again: the pass does not fail and the file stays visible (section 7, no. 9).

Verify: U, V.

**10. Mass-delete brake** (S, depends on: 9)
What: too many deletes are held until confirmed. Counted over a time window, not per pass (section 7, no. 5).
Builds on: `reconcile.py` `apply_plan` (`max_deletes`); `test_conflicts.py` `threshold`; D-R section D3.
- (behavior) An app deletes 200 photos slowly, spread over many passes: the rest is held once the limit is reached, uploads go on, `confirm` or `reject` settles it.
- (behavior) Many photos missing in the master at once are held too: the apps keep their entries and `status` warns.

Verify: U, V.

**11. Freeze, and never while a file is being written** (M, depends on: 8)
What: pause the apps through the Docker socket, put the renewal off while a file is open for writing. The whole pass is still inside the freeze.
Builds on: `svc.py` `post`, `freeze`; `live.py` `writer_open`, `open_files`; `lab/tests/live/stack.py` `refresh`; live-R section 3.
- (behavior) The race test `lab/tests/live/p4e_race.py`, ported, ends with 0 confirmed operations that are wrong, with writers running as uid 0 and as uid 1000.
- (behavior) Killed while the apps are paused: the next start settles the view first, then unpauses them.
- (behavior) A file that stays open for long does not block the other app's renewal, and `status` names it.

Verify: V.

**12. Short freeze: prepare and commit** (M, the hardest step; depends on: 11)
What: list, hash, copy and build while the apps run. Then freeze, look again, carry over what is new, swap, unfreeze. Each app is committed on its own.
Builds on: architecture section 3; `live.py` `run`, `cut`; `stack.py` `refresh` ("opened in the last moment: unfreeze and wait again").
- (behavior) A 2 GB file finished during prepare causes no freeze above 1 second. Large additions lead to another prepare round.
- (behavior) A delete, a rename or a re-created directory that arrives between prepare and freeze is carried over and handled by the next pass.
- (behavior) Race test, kill test and random test pass again with this order.
- (structural) No hashing and no write to the master inside the freeze, except the final moves to `trash/`.

Verify: U, V. Carrying over deletes that were not handled yet is new; the lab always did a full pass inside the freeze.

**13. The service loop** (M, depends on: 12)
What: watch the write layers, wait for quiet, run a pass, start the apps, recover at start. One process, `restart: always`.
Builds on: `lab/tests/live/daemon.py` `main`, `watch`; `lab/tests/deploy/e4-boot.sh`; deploy-R findings 3 and 4; B-R section B2.
- (behavior) A delete in one app shows in the other within a few seconds without any command.
- (behavior) After a reboot the apps start only after their view was checked. An app started by hand too early is stopped or restarted, and `status` says so.
- (behavior) An app whose mount lacks `rslave` gets no renewal, only a clear message.
- (behavior) An app that crashes is started again, a few times at most. An app the owner stopped stays stopped.
- (structural) A second photogrepo process cannot run a pass; commands go through the same lock.

Verify: V.

**14. Master on rclone and NFS** (M, depends on: 13)
What: "every renewal gets a fresh master" for both kinds. rclone first, it is the home lab's choice. SMB is refused with a clear text until somebody needs it.
Builds on: `stack.py` `rmount`, `rc`, `fresh`, `lower`, options `RDOPT` and `WROPT`; `svc.py` `renew` (NFS mount, `RC`); `lab/tests/block-a/rclone_4c_safe_write.py`; rclone-R sections 3 and 4; A-R section 2.
- (behavior) The random test passes with the master on rclone and on NFS v4.2.
- (behavior) A view on rclone still works after 11 minutes without a renewal.
- (behavior) A mount with options known to be unsafe (default directory cache, write cache on, `--dir-cache-time 0s`) is refused by name.
- (structural) Old NFS mounts are removed after the swap. The database is never on the NAS mount.

Verify: V.

**15. Changes by others on the NAS** (M, depends on: 14)
What: a timer compares the listing with the index and starts a pass.
Builds on: `live.py` `master`, `hsh` (files changed in the last 3 s are hashed again); `lab/tests/live/p4g_listing_race.py`; rclone-R section 3 (20,000 files refreshed in 0.5 s); names-R "Both real apps".
- (behavior) Files added and renamed directly on the NAS appear in the apps after the next timer run.
- (behavior) A listing taken while somebody renames directories is never used if it is incomplete.
- (behavior) Photo A is renamed and another picture gets A's old name before the next pass: A keeps its ID, the other picture is new (section 7, no. 8).

Verify: U, V. The model in `soak.py` must be changed for the last point.

**16. Dead or incomplete master** (M, depends on: 14)
What: notice it at once, hold our own scans, renew when it is back. The view's listing cannot show it, so data is checked too (section 7, no. 1).
Builds on: `lab/tests/names/dead_stat.sh`; `lab/tests/live/p6_rclone.py`; `stack.py` `alive`; `lab/results/2026-12-24-names/apps-5-dead.log`; live-R section 7.
- (behavior) rclone is killed: `status` shows it within seconds and no scan is started, although the view still lists every photo.
- (behavior) rclone starts again: the views are renewed without restarting an app or photogrepo.
- (behavior) The NFS server disappears: photogrepo itself does not hang, and `status` still answers.

Verify: V.

### M3 Both real apps

**17. Immich and PhotoPrism** (M, depends on: 16)
What: one profile per app: containers, path of the view, policy, owner, scan call, secrets. Compose files to copy.
Builds on: `stack.py` `im_scan`, `pp_index`, `im_state`, `pp_state`; `daemon.py` `tell`; `lab/tests/block-c/immich.py`, `lab/tests/block-d/pp.py`; `lab/tests/live/immich-live.override.yml`, `photoprism-live.override.yml`; `lab/tests/names/apps.py`; live-R section 5.
- (behavior) `renames`, `apprename` and `reuse` of `apps.py` give the same results with the service in its container: Immich keeps ID, favourite, album, person and description.
- (behavior) A random run with both real apps, as in `lab/tests/live/p4c_apps.py`, ends without failure on rclone.
- (structural) No code path can call PhotoPrism with `cleanup`. A third app needs only a profile.

Verify: A. Save and restore the lab apps first; they hold a test conflict left open on purpose (`lab/HANDOFF.md`).

**18. Immich's own uploads** (M, depends on: 17)
What: files in Immich's upload folder go to `originals/eingang/immich/`. Immich's view does not list them, so Immich shows each upload once.
Builds on: `daemon.py` `landing`; `reconcile.py` (`landing` in `build_plan` and `apply_plan`); `test_conflicts.py` `own_library`; C-R section C2.
- (behavior) A photo uploaded in Immich appears in PhotoPrism, and once in Immich.
- (behavior) Restart, repeated pass and kill in the middle: each upload is in the master once.
- (behavior) Deleted for good in Immich: the original goes to `trash/`. Changed elsewhere meanwhile: a conflict.
- (behavior) Deleted in PhotoPrism: Immich still has its own copy, and `status` says so (section 5, D7).

Verify: V, A. Leaving these photos out of the names layer is my idea; the lab used Immich's exclusion setting.

**19. Photos that belong together** (M, depends on: 17)
What: RAW+JPEG, Live Photos and sidecars form a group. They get the same number when a name is taken.
Builds on: core prototype `make_plan`, `split_name`; `lab/cloud-lab-2026-12-23/core/test_core.py` `test_05_grouping_and_group_trash_restore`; `names.py` `assign`.
- (behavior) The name of a RAW+JPEG pair is taken: both files get the same number and stay one photo in PhotoPrism.
- (behavior) A Live Photo stays linked in Immich after a rename in the master and after a renewal.
- (behavior) A video above 4 GB is uploaded, edited and renewed without being cut off.

Verify: U, A.

**20. 100,000 files** (M, depends on: 15)
What: measure first, then change only what is too slow.
Builds on: `lab/tests/names/scale.py`; names-R "Size".
- (behavior) With 100,000 files, two apps and 5,000 sidecars on NFS and rclone, the apps are frozen for less than 1 second.
- (behavior) Delay until a change is visible, memory, and disk writes per renewal are measured and written into the results.
- (structural) If a full names layer per change is too slow, unchanged entries are reused. This needs a kernel test of its own first.

Verify: V.

**21. Dump and restore** (M, depends on: 18)
What: the database is dumped to the NAS after passes that changed something. `photogrepo restore` brings it back.
Builds on: `names.py` `read_layer`; names-R "Open"; core-R "Design notes".
- (behavior) The whole local disk of photogrepo is lost: after a restore every photo has the same ID and name in each app, and edits and sidecars are back from `derived/` and `meta/`.
- (behavior) Only the database is lost: it is rebuilt from the names layers.
- (behavior) The dump is newer than the local database (an old VM backup was restored): no pass runs until the owner decides.
- (behavior) After a restore no upload is taken in twice.

Verify: V.

**22. First import, and apps that already have a library** (M, depends on: 21)
What: take in an existing archive without moving a file. Take over the names an app already uses, matched by content.
Builds on: `names.py` `cycle` (branch `first`); `lab/tests/names/apps.py` `start`; names-R "move both apps to such views".
- (behavior) Immich and PhotoPrism with an existing library move to the views: same IDs, albums and favourites, nothing added again.
- (behavior) An import that was stopped goes on without hashing everything again.
- (behavior) Before it starts, a report lists doubles, unknown file types and files that no app will show. Nothing is changed by the report.

Verify: V, A.

**23. Undo, and commands for names** (S, depends on: 9)
What: `trash list`, `trash restore`, `trash purge`; `differences`, `adopt`, `align`.
Builds on: `names.py` `adopt`, `align`, `differences`; core prototype `restore_group`, `_apply_purge`; live-R section 4; `test_core.py` `test_07_trash_restore_purge`.
- (behavior) A deleted photo is restored: it is back in both apps under its old name, and in Immich with its state while that is within Immich's 30 days.
- (behavior) `adopt` puts an app's name into the master and the other apps do not notice.
- (behavior) Nothing is purged before the retention time. A setting of 30 days or less is refused.

Verify: U, V.

### M4 Real photos

**24. Break it on purpose** (M, depends on: 10, 19, 20, 22, 23)
What: the open part of the lab's block H, against the product.
Builds on: `lab/cloud-lab-2026-12-23/issues/4-vm-test-plan.md` block H; core prototype `fsync_dir`; recon-R "Not run".
- (behavior) Hard reset of the VM during a pass, repeated: nothing lost, the service recovers alone.
- (behavior) Local disk full, NAS full: the pass stops with a message, no app loses a confirmed upload.
- (behavior) NFS server gone while both apps scan, and back again: both apps show the same state as before.

Verify: V, A. Needs a VM snapshot from the owner first.

**25. Trial on a copy, then the gate** (M, depends on: 24; needs the owner)
What: an installation guide, a trial with a copy of the real library on the real NAS, then the decision.
Builds on: `docs/architecture.md` sections 2 and 5; block I of the lab plan.
- (behavior) Following only the guide, the owner gets a running setup on a fresh machine, including one restore from backup.
- (behavior) Trial period: every original of the copy still exists by content, and `status` has no unexplained entry.
- (structural) Every row of architecture section 5 has a result, and backups of NAS and VM exist. Only then real photos.

Verify: A, by the owner.

### M5 Daily comfort

**26. Landing directory** (M, depends on: 25)
What: files from Syncthing or other sources are taken in: checked, compared with what is there, filed by date.
Builds on: core prototype `ingest_group`, `probe`, `find_dup`, `exif_date`; core-R tests 1 to 5; `docs/use_case_abstraction.md`.
- (behavior) A JPEG lands and appears in both apps under `YYYY/MM/`. The landing file is gone.
- (behavior) The same picture again, under any name: nothing new in the master, one journal entry.
- (behavior) A file still being written, an empty file and an unreadable file stay where they are and are reported.

Verify: U, V.

**27. Archive check** (M, depends on: 25)
What: read every original on a schedule and compare it with its hash.
Builds on: core prototype `cmd_verify`; core-R test 8 and scrub measurements.
- (behavior) One flipped bit, a shortened file and a missing file are each reported.
- (behavior) A file replaced on purpose by somebody (new time or size) is not called damage.
- (behavior) Uploads and deletes keep working during the check.

Verify: U, V. Repair is decision D6.

**Later, not planned in detail:** web page, analyzer, SMB, reading albums and people out of the apps, near-duplicates, several users.

## 4 What the lab learned, and where it is kept

C = condition in `docs/decision-app-integration.md`, R = rule in architecture section 4.

| Lab finding | Step |
|---|---|
| C1, R1: apps only get the view, master read-only below it | 3, 13, 17 |
| C2: the lower path is a directory below the mount point | 2, 14 |
| C3: write layer only on a local file system | 2 |
| C4, R5: explicit mount options, never `nofollow` | 2 |
| C5, R6: fresh master at every renewal, and a check | 14, 15 |
| C6, R2: no scan and no app start on an empty or dead view; never `cleanup` | 13, 16, 17 |
| C7: never identify a file by its inode number | 4, 7 |
| C8, R4: no renewal while a file is open for writing | 11, 12 |
| C9, R6: special rclone options; `0s` hangs | 14 |
| C10: a new picture gets a new name | 5, 15 |
| R3: directory above the mount, with `rslave`, checked before the swap | 13 |
| R7: `trash/` lives longer than Immich's 30 days | 23 |
| R8: try the kernel functions instead of comparing versions | 2 |
| Cut-off uploads: 70 wrong results with frozen apps and open files ignored (live-R section 3) | 11, 12 |
| Listing race: 1 of 7,118 listings incomplete (`p4g_listing_race.py`) | 15 |
| Same path trashed twice, the first one lost (conflicts-R, bug 1) | 4, 8 |
| New photo deleted while cleaning up after a rename (recon-R "Final loss") | 4, 7 |
| Open conflict disappeared after a copy (recon-R last section) | 9 |
| Older sidecar overwritten in `meta/` | 6 |
| Sidecar lost after a rename in the master | 6 |
| Uploads taken in twice: two memories (live-R section 6) | 8, 18, 21 |
| Photo just taken in was trashed by the next run (recon-R "Interrupted runs") | 8 |
| ID lost after edit, rename, edit (names-R, soak) | 6, 7 |
| Overlay attributes copied along show the wrong version (`lab/results/2026-12-23-live/p1c-origin.log`) | 6 |
| An app that starts first after a boot sees an empty library (deploy-R finding 4) | 13 |
| Two mounts on one write layer (B-R section B2) | 8, 13 |
| Reused name: Immich shows the old thumbnail after one scan (`p4h_back_other.py`) | 5, 17 |
| Owner of the files does not matter with a names layer (deploy-R finding 2) | 2, 3 |

## 5 Decisions for the owner

Only those where the answer changes the work. Without an answer, the default is used.

| # | Question | Recommendation | Default | Step |
|---|---|---|---|---|
| D1 | VM or LXC container? | VM with a kernel that passes `photogrepo check` | VM | 2, 25 |
| D2 | Do your apps already have a library, and is it in Immich's upload folder or an external library? | Take it over, do not start again | both kinds are supported, tested with test data | 22 |
| D3 | An app stores a picture that the master already has. One original or two? | Landing directory and Immich's upload folder: one. Saved directly into a view: two, and reported, otherwise the file disappears from where the app put it | as recommended | 4, 18, 26 |
| D4 | How many deletes are too many? | 50 per app within 24 hours. Emptying a large trash then needs one confirmation | 50 in 24 h | 10 |
| D5 | An app deletes only the JPEG of a RAW+JPEG pair. Does the RAW go too? | No. Only what the app deleted, plus its sidecars | no | 19, 23 |
| D6 | Repair damaged files by own parity data, or from the backup? | Backup. Own parity is a lot of code and about 7 % more space (core-R) | report only | 27 |
| D7 | A photo uploaded in Immich is deleted in PhotoPrism. Immich keeps its own copy. Accept? | Accept and report. The alternative is a delete call to Immich, and then an app API decides about deletes | accept | 18 |
| D8 | How long does `trash/` keep files? If a deleted picture arrives again, restore it? | 90 days. From an app: restore it. From the landing directory: skip it, else a phone brings deleted photos back | as recommended | 23, 26 |

Settled by default from #29, tell me if you disagree: sha256; folders `YYYY/MM` by the camera's local time; deleting an original does not delete its edits; sidecars stay separate per app; one user per app.

## 6 What to delete and what to keep

| What | Proposal |
|---|---|
| Pilot: `app/`, `config/`, `manage.py`, `requirements/`, `docker/`, `docker-compose-dev.yml`, `photogrepo.conf.template`, `scripts/`, `tools/`, old `tests/` | delete in step 1; git history keeps it |
| `setup.cfg`, `pyproject.toml`, `Makefile`, `.pre-commit-config.yaml`, `.gitignore`, `code_checks.yml` | rewrite in step 1, without Django and without Docker Hub secrets |
| Label, release and changelog workflows, `.editorconfig`, `.yamllint.yml` | keep |
| `docs/architecture.md`, `docs/decision-app-integration.md`, this plan, the new diagrams | bring to master in step 1 |
| `docs/use_case_abstraction.md`, `docs/component_abstraction.md`, `docs/Untitled Diagram.drawio` | keep, they explain the component names |
| `docs/component_implementations.md`, `docs/use_case_implementation.md` | delete, architecture section 2 replaces them |
| `lab/` | **not on master.** Keep it on its branch and set a tag, for example `lab-2026-12`. It is evidence, not code to maintain. An agent opens the tag in a second worktree. Tests that are ported live in `tests/vm` |
| `lab/setup/` | stays with the lab; step 7 copies what `make test-vm` needs |
| Dependabot #2, #3, #20, #22, #24 | close: they only change `requirements/constraints.txt` of the pilot |
| Dependabot #10, #19 | not about the pilot: they update workflow actions that stay. Merge or renew in step 1 |

## 7 Problems found

Marked: **[shown]** by a lab run, **[code]** read in the code and not run, **[inferred]** a conclusion. Line numbers are those of commit 1efddfc.
**[tested since]**: tried after the plan was written, logs `lab/results/2026-12-24-deploy/e5-lease.log` and `lab/results/2026-12-24-names/defects.log`.

1. **The start check in rule 2 no longer sees a dead master.** `docs/architecture.md:101` compares the view's listing with the index. With names layers the listing comes from the names layer (`lab/names/names.py:159-171`), which was built from that index. [shown] After rclone was killed the view listed all files, but reading failed (`lab/results/2026-12-24-names/dead-stat.log`, `apps-5-dead.log`). The check must also list the master and read some files. Step 16.
2. **The open-file check may never work in the container.** It takes a file lease (`lab/tests/live/live.py:19-27`). [shown] On the lab VM a process without the right `CAP_LEASE` gets "permission denied" for another user's file, and line 25 reads that as "open for writing". [inferred] `docs/architecture.md:63` grants only `SYS_ADMIN`, so with apps running as uid 1000 renewals would be put off forever. The lab never ran both together (`deploy-R:49`). **[tested since]** True, with Docker and in an unprivileged LXC container. As the file's owner the check works in both. `CAP_LEASE` helps only on a Docker host, not in the LXC container. Steps 2, 11.
3. **The VM probably needs kernel 6.16 too.** `docs/architecture.md:47` asks for it only for LXC, `docs/decision-app-integration.md:55` says 6.5. But rule 5 sets `metacopy=off` (`docs/architecture.md:104`), and `deploy-R:38` lists "without `metacopy=on`" under 6.16. [inferred] from that line; only 7.0 was run. `docs/architecture.md` now asks for 6.16 in both cases.
4. **`redirect_dir=off` means different things on different kernels.** Here it works as "follow" because of the setting `redirect_always_follow=Y` (`A-R:71`, `lab/results/2026-12-23-redirect-dir/RESULTS.md:34`). [inferred] With `N` it would act like `nofollow`, which rule 5 forbids. **[tested since]** Not so on 7.0: `off`, `follow` and `nofollow` all work with both settings. Step 2 still tries it on every new kernel.
5. **"50 deletes per cycle" does not protect in live operation.** `docs/decision-app-integration.md:175` comes from the stop-and-go cycle. [inferred] With a pass every few seconds, a slow mass delete stays below 50 each time. Step 10 counts over a time window.
6. **Temporary names would stay in the master.** An upload written as `x.jpg.part` and renamed afterwards can be taken in before the rename (`lab/names/names.py:199-203`). App renames no longer reach the master (`docs/architecture.md:20`), so `x.jpg.part` would remain. **[tested since]** It does. Step 4.
7. **"Every original once" is not what the prototype does.** `docs/architecture.md:10` against `lab/names/names.py:199-202`, which takes in a copy as a second photo. The core prototype removes doubles (`lab/cloud-lab-2026-12-23/core/photogrepo.py:647`). Decision D3.
8. **A name reused between two passes mixes up two photos.** `lab/names/names.py:58-63` keeps the ID with the name, and the test accepts that (`lab/tests/names/soak.py:99-102`). It is against condition 10 (`docs/decision-app-integration.md:113`): Immich would show another picture with the old favourite and albums. **[tested since]** The wrong picture appears under the old name. Step 15.
9. **A held delete can break the prototype.** If the app puts another file at a name with an open conflict, `lab/names/names.py:216-219` creates that entry twice, which fails after the master was already changed. With the same content the file would vanish from the view. [code] The soak never does this. **[tested since]** The pass fails with `FileExistsError`. Step 9.
10. **The trash can overwrite again.** The fix from `reconcile.py` is missing in `lab/names/names.py:195-196`. [code] It matters when the pass counter goes back, for example after a restore. **[tested since]** Of two deleted files only the second was left. Step 4.
11. **The Compose example has gaps.** (a) `docs/architecture.md:69-70` binds the mount points themselves. [inferred] After an rclone restart, or if the NAS is mounted after the container started, photogrepo keeps the dead mount. Bind the directory above with `rslave`. (b) With NFS the service mounts the master itself (`lab/tests/deploy/svc.py:33-34`), so it needs the server address, not `/master`. (c) The lab made the view directory shared first (`lab/tests/deploy/e1-docker.sh:6`); the example does not say so. Steps 2, 14, 16.
12. **`restart: "no"` has a price.** `docs/architecture.md:72`: nobody restarts a crashed app, and `docker compose up` after an app update starts it without photogrepo's check. [inferred] Step 13.
13. **Paused apps stay paused if photogrepo dies at that moment.** `lab/tests/deploy/svc.py:39` unfreezes only on a normal end; the architecture does not mention it. If photogrepo cannot start again, the owner has to run `docker unpause`. The guide must say so. Step 11.
14. **"Disappears everywhere" is not true for Immich's own uploads.** `docs/architecture.md:18`: Immich keeps its copy in its own folder. Decision D7.
15. **Write options for rclone contradict each other.** Rule 6 points to condition 9, which demands `--default-permissions` (`docs/decision-app-integration.md:111`). In the LXC setup writing worked only without it, or with other uid settings (`deploy-R:21-22`). `check` must handle both.
16. **Only a completely empty master is refused** (`lab/names/names.py:54`). If one folder of the NAS is missing, its photos would leave the apps. [code] Step 10.
17. **"Only photogrepo writes there" is a rule, not a protection.** `docs/architecture.md:10` against line 21. If somebody replaces or deletes a file directly on the NAS, photogrepo has no copy (`live-R:276-277`). Only the NAS backup helps.
18. **The kernel developers call part of this undefined.** Changing the master between two mounts is not covered when a data-only layer is used (`deploy-R:40-42`). It worked in every lab run on 7.0. The self-test therefore includes a renewal, and every new kernel needs `check` again.
19. **"1 to 5 seconds" holds for about 500 files** (`docs/decision-app-integration.md:54`). At 100,000 files a pass took 8 to 11 s and a names layer 396 MB (`names-R:60-63`). [inferred] With two apps that is about 800 MB written per renewal, also for a single changed photo. Step 20.
