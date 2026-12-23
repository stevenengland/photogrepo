# lab

Throwaway experiments and test kits for the photogrepo restart. Nothing in here is product code.

- `VM_AUFTRAG.md`: task brief (German) for a Claude Code session working on the durable test VM.
- `cloud-lab-2026-12-23/`: results of the first cloud lab run.
  - `overlay/`: overlayfs experiments. `run_tests.sh` reproduces T1-T12 (`LOWER_PARENT`, `UPPER_PARENT`, `OVL_OPTS`), `classify_upper.py` classifies a write layer, `RESULTS.md` holds the raw evidence.
  - `core/`: filesystem-agnostic core prototype (`photogrepo.py`) with `test_core.py` and `RESULTS.md`.
  - `issues/`: issue drafts (epic, lab results, reconciler rules, VM test plan, open decisions).
