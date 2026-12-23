# lab/reconciler

Prototype of the refresh cycle. Lab code, not the product: no tests of its own, no locking, one host.

- `classify_upper.py`: reads a write layer and names what the app did (copy of the cloud lab's classifier).
- `reconcile.py`: `plan` shows it, `apply` carries it into the master repo, `expect` prints the listing a
  view must show afterwards. Rules: see the table of provisional decisions in
  `docs/decision-app-integration.md`. Journal: `<repo>/state/journal.jsonl`.
- `cycle.sh [app ...]`: stop the apps, check the views are unmounted, apply, clear the NFS client cache,
  compare each view with the expected listing, start the apps. On a mismatch the apps stay stopped.
  `MAX_DELETES`, `CONFIRM_DELETES=1`, `RESCAN=0|1`, `CACHE_SYNC=drop|none`.

Runs: `lab/results/2026-12-23-block-c/c3-refresh.log`, `lab/results/2026-12-23-block-d/d3-cycle.log`.
Not implemented: `rename_dir`, resolving a conflict, remounting an SMB lower, crash recovery in the middle
of `apply`.
