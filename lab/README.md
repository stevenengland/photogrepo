# lab

Throwaway experiments and test kits for the photogrepo restart. Nothing in here is product code.

The design that came out of this: `../docs/architecture.md`.

Start here:

- `VM_AUFTRAG.md`: task brief (German) for a Claude Code session working on the durable test VM.
- `HANDOFF.md`: current state and next steps; every session reads it first and updates it last.
- `KONZEPT.md`: the concept paper (German): requirements, common core, variant A, variant B, lab results.
- Issues: #30 epic, #28 VM test plan, #27 reconciler rules, #29 open decisions, #25 and #26 lab results.

`names/` is the prototype of the design (own names per app), `reconciler/` the earlier one. `results/` holds one folder per topic with a `RESULTS.md`, `tests/` the scripts.

`cloud-lab-2026-12-23/` holds the first cloud lab run:

- `overlay/`: overlayfs experiments. `run_tests.sh` reproduces T1-T12 (`LOWER_PARENT`, `UPPER_PARENT`, `OVL_OPTS`), `classify_upper.py` classifies a write layer, `RESULTS.md` holds the raw evidence.
- `core/`: filesystem-agnostic core prototype (`photogrepo.py`) with `test_core.py` and `RESULTS.md`.
- `issues/`: the issue texts as files.
