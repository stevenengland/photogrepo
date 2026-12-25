# lab/reconciler

Prototype of the refresh cycle. Lab code, not the product: tested with throwaway data (`lab/tests/reconciler/`), no locking, one host.

- `classify_upper.py`: reads a write layer and names what the app did (copy of the cloud lab's classifier).
- `reconcile.py`: `plan` shows it, `apply` carries it into the master repo, `expect` prints the listing a
  view must show afterwards. Rules: see the table of provisional decisions in
  `docs/decision-app-integration.md`. Journal: `<repo>/state/journal.jsonl`.
- `cycle.sh [app ...]`: stop the apps, check the views are unmounted, apply, clear the NFS client cache,
  compare each view with the expected listing, start the apps. On a mismatch the apps stay stopped.
  `MAX_DELETES`, `CONFIRM_DELETES=1`, `RESCAN=0|1`, `CACHE_SYNC=drop|none`, `ON_CONFLICT=manual|keep|delete`,
  `PP_CLEANUP=1` (PhotoPrism forgets missing photos; on a dead mount that is the whole library, so it is off by default).

## Renames

An app's rename is followed in the master (provisional rule, one function: `rename()` in `reconcile.py`).

- With `redirect_dir=nofollow` the kernel refuses to rename a master directory (EXDEV). Tools that then copy and
  delete, as `mv` does, still produce directory renames. They are carried out file by file; files changed, added or
  deleted in the moved directory are handled on their own.
- What another app wrote for a renamed photo (a changed version, a sidecar) moves along in its write layer.
- If the new name is taken in the master, the original stays at its old place and the app keeps its copy.
- If two apps move the same directory to different names, the master ends up with both copies.
- If somebody renames a photo **in the master**, the apps' sidecars for it move along in their write layers. The
  reconciler finds the new name by content, among files that were not there after the last run. A sidecar written since the
  last run cannot be followed; it leaves the view, its copy in `meta/` stays.

**`redirect_dir=on` is not supported.** If any write layer contains a redirect, `apply` refuses the run for all apps,
says so in the output and the journal, and changes nothing. The view check then normally fails too, so the
apps stay stopped.

## Order and interrupted runs

`apply` first takes away (deletes), then moves (renames), then adds (uploads), for all apps together, and journals each
change of a photo in the master before making it. If a run dies, start it again: it finishes the work. `apply-start` without
`apply-end` in the journal marks an interrupted run. Its last entry may not have been carried out, and a file can then be
journaled, or be in the trash, twice.

## Conflicts

A conflict is a file that one app deleted while another app changed or renamed it.

| `ON_CONFLICT` | What happens |
|---|---|
| `manual` (default) | Nothing about the file is touched, every cycle reports it. If it lies in a directory an app deleted or re-created, the deletes in that directory wait too. |
| `keep` | The delete is dropped and the file shows up again in the app that deleted it. The other app's change or rename is processed as usual. |
| `delete` | The original goes to `trash/<cycle>/<path>`, the changed version beside it as `<name>.changed-by-<app><ext>`. Both write layers are cleared. |

By hand (the apps can keep running, the next cycle carries it out):

```
./cycle.sh conflicts
./cycle.sh decide 2023/07/IMG_0140.jpg 39d06ac23f81 keep      # state id from the list; or delete
./cycle.sh decide 2023/07/IMG_0140.jpg - clear                # withdraw
```

A recorded decision goes before the policy. It is bound to the state id (original, what each app did, changed
content). If one of them changes, the decision is reported as outdated and the conflict stays open, whatever
the policy says, until it is decided again or withdrawn. An open conflict also stays open if the app that deleted
the photo adds a file with the same content later. If both happen between two runs, it counts as a rename. The mass-delete threshold counts the delete requests
of conflicts under every policy.

`cycle.sh immich` alone still reads PhotoPrism's write layer; a conflict with an app that keeps running stays open.

Results: `lab/results/2026-12-23-conflicts/` (first version), `lab/results/2026-12-23-reconciler/` (renames, interrupted runs).

Runs: `lab/results/2026-12-23-block-c/c3-refresh.log`, `lab/results/2026-12-23-block-d/d3-cycle.log`.
Not implemented: remounting an SMB lower, write layers with redirects.
