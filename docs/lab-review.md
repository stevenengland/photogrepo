# PR #31 review and staged rollout

25 December 2026 · [PR #31](https://github.com/stevenengland/photogrepo/pull/31) at
[`c5181f8`](https://github.com/stevenengland/photogrepo/tree/c5181f8dd00fd796d4a48c6780e0668ee8dd3613) · proposal for the owner

**Start with inventory, replay and restore. Keep live publication experimental.** The lab makes a strong case for giving each app its own
names. Its biggest unanswered question is whether one app can keep using yesterday's view while another changes the archive.
Answer that before committing to the storage layout or promising continuous availability.

This review supplements the [owner's design](architecture.md) and [27-step plan](implementation-plan.md). It proposes changes to the order
and acceptance criteria. No prototype or product behavior has changed. Keep the lab on its branch, pin the evidence and port the tests
selectively as the PR suggests. The evidence links below refer to that branch.

## What earned confidence

| Experiment | What I would carry forward | Limit of the result |
|---|---|---|
| [Cloud core](../lab/cloud-lab-2026-12-23/core/RESULTS.md) | 11 passing tests covered interrupted ingest, groups, lineage, trash, verification and repair. Breaking recovery or deduplication made tests fail. Reuse those tests across every upload route. | Local disk. The VM branch builds on this earlier work. Remote durability and the combined service were outside the test. |
| [88 mount runs](../lab/results/2026-12-23-block-a/RESULTS.md), [container tests](../lab/results/2026-12-23-block-b/RESULTS.md) and [alternatives](../lab/results/2026-12-23-alternatives/RESULTS.md) | Local write layers isolated app writes. Network inode changes, stale views, misleading read-only app behavior and lost mount propagation explain the design better than a feature checklist. | Read-only network lowers failed freshness checks after external writes. An unchanged original digest proves isolation for those app actions. The privileged reconciler still has to earn write access. |
| [Immich and PhotoPrism](../lab/results/2026-12-24-names/apps-2-renames.log) | Stable paths preserved Immich asset identity, favourite, albums and people for file rename, move and directory rename. PhotoPrism followed the new names and retained its UID, with some regenerated titles. Keep private renames and explicit `adopt`. | [Name reuse](../lab/results/2026-12-23-live/RESULTS.md) can transfer state or let Immich expiry delete a replacement. Database-only edits still depend on app backups. |
| [Reconciler](../lab/results/2026-12-23-reconciler/RESULTS.md) and [kill log](../lab/results/2026-12-23-reconciler/interrupt-after-fixes.log) | 706 conflict checks and 462 process kill points after fixes. Journal intent, compare against the version shown, hold conflicts for a person and replay the same operation. | Different code from `names.py`. No power failure. The later [names defects](../lab/results/2026-12-24-names/defects.log) include a trash overwrite after a counter reset, a held delete collision, a premature upload and mistaken identity. |
| [Live race](../lab/results/2026-12-23-live/p4e-race.log) and [deployment](../lab/results/2026-12-24-deploy/RESULTS.md) | Freezing alone truncated 35 uploads, counted twice across view and master. Waiting for writers eliminated observed errors in the guarded runs. Test the lease as the file owner. | Continuous writers delayed renewal up to 39.6 s. Docker and nested Incus used six files and stand-ins without the writer guard. Real apps on names layers used a host service. |
| [Names soak](../lab/results/2026-12-24-names/soak.log) and [scale](../lab/results/2026-12-24-names/scale.log) | 26 seeds, 2,320 rounds, 6,530 operations, zero reported failures. The [model](../lab/tests/names/soak.py) explicitly swaps identities on reuse and drops IDs from its layer comparison. Assert ID, bytes and history independently. | [Scale harness](../lab/tests/names/scale.py) used one app's tiny files. NFS served the inventory, but `mount()` used the local NAS path in both runs. 8.40/10.84 s after two renames are pass times. `du` reported 396M allocated per layer. Measure actual writes and pauses separately. |

The most valuable result is the change in design after observing failures. Preserve the negative controls, raw logs and independent
model. No single run combines the new names policy, crash recovery, short freezes, container privileges, real apps and real NAS.

**Review checks.** The Sol xhigh research agent reran the unchanged cloud core scripts in a temporary directory.
All 11 tests passed. I checked the saved results, recounted the names soak and kill logs and ran the two probes below.
The VM, NAS, kernel and app results here come from the lab records. This review did not rerun those environments.

## Five decisions before building the write path

### 1. What keeps old bytes available?

[Linux documents changes to a mounted underlying filesystem as undefined](https://docs.kernel.org/filesystems/overlayfs.html#changes-to-underlying-filesystems).
Plan §7.18 discusses offline changes. There is also an **online** problem. In [the service](../lab/tests/deploy/svc.py),
`cycle()` moves originals before the views swap. Pausing an app leaves its overlay mounted. A fresh read mount can improve cache
freshness, yet both generations can still refer to the same mutable tree.

Consider A deleting a photo while B has a long upload. Steps 11–12 let A advance while B waits. If the original moves to trash,
B's names layer can still list it and point at a missing path. If B edited it meanwhile, the conflict rule also matters.

**Decision:** can the target NAS supply a genuinely immutable tree per published generation at acceptable cost? Trial a read-only
snapshot where available and a sealed copy as a portable reference. Keep each until all readers and outstanding work have drained.
If neither is viable, start with scheduled maintenance, stop all consumers, release all old mounts, apply changes, build entirely
fresh layers and verify before restart. Keep the existing archive untouched if no safe mode fits. A passing kernel probe alone
cannot settle this. Require one authorized master writer, with direct NAS changes held for review.

For step 12, let prepare write only to staging. Revalidate the input generations and revisions at commit. Record the intended
and observed generation per app. After a crash between swaps, inspect what each app can actually see, including any writes to
the new generation. Keep both generations until recovery accounts for them. If a reader can still write through a directory
handle to a detached view, defer the swap or stop that consumer. Test this separately from an already open file.

### 2. What identifies a photo and authorizes a delete?

Give logical photos, byte revisions, app names and ingest sources separate identities. A matching hash proves byte equality.
Decide whether two identical imports should share a lifecycle. Under D3/D7, keep each source association and ensure that deleting
one cannot silently remove another's only copy. A retained Immich upload must neither resurrect a trashed item on restart nor be
reported as globally erased. Reserve retired names and hold ambiguous edit versus replacement cases. Define D5 group behavior
before assigning names, even if unsupported pairs initially stay pending.

Require the app, generation, photo ID, shown revision and current verified revision for a delete. Recheck other apps' pending edits.
If evidence is incomplete, retain both sides. A threshold limits damage from many valid requests. One missing NAS directory,
even below D4, is a health incident. Set D8 against the actual app retention settings. Recovering a file after app trash
expiry cannot guarantee restoration of its albums or favourites.

### 3. When is a photo protected?

Separate app success, durable local staging, verified archive commit and independent backup. Agree how much pending work may be
lost with the VM and how long recovery may take. A service cannot retroactively protect a file acknowledged only on the app disk.
Keep a recoverable source until the promised protection level is met.

Use one ingest path and a durable operation ID across retries. Record intent, stage outside published trees, verify remote bytes,
publish without overwriting, record completion and then retire sources. On an uncertain result, inspect both ends before retrying.
The [rclone experiments](../lab/results/2026-12-23-rclone/RESULTS.md) found write-back could acknowledge a lost upload and a cached
existence check could allow overwrite. Prove collision handling and durability on the chosen backend early. Refuse writes if it
cannot meet the contract. Never derive trash uniqueness from a restorable counter.

### 4. What survives a restore?

Back up the catalog, journal, reserved names, conflicts, source associations, pending write layers and [app databases and files](https://docs.immich.app/administration/backup-and-restore/).
Associate them with a repository ID and consistent checkpoint. Step 21 should treat names layers as evidence for salvage.
Require a checkpoint plus replay for automatic recovery. If histories disagree, start in inspection mode. Exercise a restore into
an empty VM and compare the **next decision** as well as today's bytes.

I ran [two small probes](../lab/tests/names/review_probes.py) against the lab code with temporary files and user xattrs.
Reproduce on Linux with `python3 -B lab/tests/names/review_probes.py`. No mounts or apps are involved.

* A follow-policy app that saw `a.jpg` move to `b.jpg` and one that only saw `b.jpg` both yield
  `{'b.jpg': ('b.jpg', '1')}` from `read_layer`. Adding a different `a.jpg` requires `a (2).jpg` in the first history
  and `a.jpg` in the second. The layer alone cannot reconstruct that choice.
* Replacing five bytes with five different bytes and restoring mtime left the old hash in [the index](../lab/names/names.py).
  Size and time can accelerate inventory. They cannot establish the revision for deletion or distinguish repair from corruption.

### 5. What can the service trust?

Start with one dedicated Docker VM, pinned app images, local ext4 and one NAS transport, preferably the owner's rclone/SFTP.
The socket and mount rights effectively grant control of the VM. Keep ordinary apps away from raw layers, credentials and the
socket. Treat app paths, links and writable ID attributes as untrusted input. Validate against the service's generation records.
Keep backup deletion outside service authority. Decide how to suspend app-initiated scans and manual restarts during outages.
The [dead mount run](../lab/results/2026-12-24-names/apps-5-dead.log) still listed files when reads failed. Sample reads are an
alarm, never permission to infer deletes from absence.

## Rollout by increasing authority

These are proposed gates over the existing steps. Keep the previous mode selectable. Increase one of library size, app count,
backend variety or write authority at a time. Through the step 25 trial use generated files or isolated copies with separate app databases.

| Stage | What to enable and learn | Evidence to advance |
|---|---|---|
| 0 · Before the rewrite (1–3, 14, 20) | Keep pilot retirement separate. Run inventory with read-only credentials. On scratch storage compare sealed generations with maintenance mode. Hold an old reader and delay B while A deletes, then kill the service between swaps. | Old and new reads match their own manifests, or the switch waits. Measure space for overlapping generations. Pick a viable publication mode before building live service machinery. |
| 1 · Planner (3–10, 21–23) | Replay captured events without mutations. Include all four names defects, both probes, stale decisions, duplicate sources and partial listings. Generate the proposed diff and reason per ID. | Independent model catches deliberately broken rules. Restore reproduces the same next plan, including holds. Unrecognized events preserve inputs and block affected actions. |
| 2 · One app on scratch storage (4, 8, 14, 17, 24) | Use the actual container and first real app early. Manually admit additions only during maintenance. Retain the source. Interrupt copy, publish and journal completion. Fill disks and disconnect the NAS. | Each accepted upload has one verified outcome or an explicit recoverable pending record. Retry twice. No overwrite, unexplained change or duplicate. Restore independently. |
| 3 · Two apps on a copy (5–6, 9–13, 16–19, 23) | Enable edits and private names, then manually approved trash and undo. Compare stopped and live passes against identical traces. Exercise app scans, directory handles across swaps, uploads, conflicts and expiry. | Same IDs, revisions, metadata and decisions in both modes. Reject stale approvals. A stuck writer never loses work. If live fails, keep maintenance mode. |
| 4 · Owner rehearsal (20–25, verification from 27) | On the real network scale the copy from a mixed album to the whole library. Include large video, RAW pairs and Live Photos. Run across scheduled jobs, reboot, outage, hard reset on a disposable VM and restore from backup. | Independently account for every original by ID, digest and location. Compare albums, people and favourites. No unresolved discrepancies. Measure freeze, convergence, backlog and storage against agreed budgets. Owner signs off at step 25. |
| 5 · Limited real use (after 25) | Start with one separately backed-up collection and one app. Observe first, then allow additions, then edits, then a second app. Preview every delete. Expand by collection after each clean review. | Reconcile against a fresh manifest and rehearse undo before enabling manual trash. Consider bounded automatic trash only after observing normal delete rates. Keep purge disabled until a full retention and restore drill and separate owner approval. |

Keep SMB, additional kernels, LXC, parity and neutral metadata export as separate qualification work. [Epic #30](https://github.com/stevenengland/photogrepo/issues/30)
still needs a demonstrated repair path, even if D6 chooses backup restore. Report-only scrub leaves that requirement open.
For traceability, distinguish the app that made a filesystem request from a human actor whose identity is unknown.

## How to learn when the next surprise arrives

* **Record each trial.** Capture versions and mount options, cohort, input manifest, expected outcome, per-app generations,
  pending operations and oldest age, free space, bytes written, freeze and action-to-visible p50/p95/max. Count writer deferrals
  separately. [Live tests](../lab/results/2026-12-23-live/RESULTS.md) reached 18.5 s to converge. Use the proposed subsecond
  freeze target for responsiveness and set a separate freshness budget after measuring the real workload.
* **Stop on the first unexplained difference.** Wrong bytes or identity, unaccounted uploads, stale generations, partial listings
  or a failed restore block promotion. Disable writes, renewal, scans and purge. Stop affected consumers if their view is unsafe.
  Preserve every generation, journal and pending upload. A latency miss alone can trigger batching or scheduled maintenance.
  Test the stop procedure with a paused app and a dead service. Stopping the service alone leaves mounted views active.
* **Recover without discarding new work.** Compare actual mounts, checkpoint, app state and NAS hashes. Export pending changes
  before restoring anything. Rebuild on a copy, replay verified operations and reconcile the difference before reconnecting.
  An older VM snapshot alone can repeat a delete or forget a new upload.
* **At each review** the operator records the surprise, smallest reproducer, affected invariant, decision, owner and next test.
  Add the case to replay, rerun the previous gate and repeat the same cohort before widening. An upgrade reopens the relevant
  gate. Elapsed time alone never promotes a trial.
