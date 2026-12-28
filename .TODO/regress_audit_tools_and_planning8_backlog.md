# Regress-audit backlog: tools-and-planning-8 (`9b38719` vs `9fc022c`)

- **Goal:** record a flaky `verify` honestly, never import over a damaged observation catalog, and correct one protocol sentence.
- **Engine baseline:** `9b38719` vs merge-base `9fc022c` (`origin/main`). Base: 1220 passed, 1 failed, 6 skipped. HEAD: 2682 passed, 0 failed, 8 skipped. Static checks against the parent branch (`a2fba3f`): no findings.
- **Adjudicated engine findings:** `RA-WEAKENED-TESTS-030ae9` is intentional (the 5 removed tests were compared with their replacements). `RA-DESCRIPTION-DRIFT-c1c754` and `RA-DESCRIPTION-DRIFT-43032c` are info only.
- **Not swept:** HUD drawer, capture and core JavaScript in a browser; docs changed before `a2fba3f`; imports while the app is running.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Items

## Milestone 1: Record a flaky verify

- [x] **Record a flaky verify**: `plan_engine.py verify` runs discover commands through `mini_ci_parallel.py`, which retries a failed file alone and exits 0 when it passes, so the recorded result and the commit text show a clean pass.
  - [x] **frontier-architect/scripts/plan_verify.py**, **frontier-architect/scripts/plan_milestone_verify.py**: store the flaky file names with the result and name them in the commit's `Verification:` line.
  - [x] **frontier-architect/tests/test_plan_verify.py**: a part that fails, then passes alone, is recorded as flaky; a clean run records none.
  - [x] **system-diagnostics/references/cli-reference.md**: say under `verify` that test files run in parallel, that a failed file is retried alone, and how a flaky file is recorded.

  Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*verify*.py"`

## Milestone 2: Refuse a damaged catalog

- [x] **Refuse a damaged catalog**: `load_catalog` in `observation_store.py` reads a damaged catalog as empty, so `observations import --apply` replaces it and `observations export` reports 0 of 0, both with exit 0 (reproduced with a truncated file).
  - [x] **system-diagnostics/scripts/observation_store.py**, **system-diagnostics/scripts/observation_cli_transfer.py**: refuse with exit 2 and leave the file untouched, as `observation_backup.py` does; check every other caller of the shared `load_catalog` before changing it, including the import route.
  - [x] **system-diagnostics/tests/test_observation_transfer.py**: export, import preview and `--apply` on a truncated catalog exit 2 and keep its bytes; a missing catalog still imports.
  - [x] **system-diagnostics/references/cli-reference.md**: list the damaged store among the exit 2 cases.

  Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Correct the failed-verify sentence

- [x] **Correct the failed-verify sentence**: `advance` refuses after a failed `verify` and changes nothing; only a leak hit withholds the message but completes the milestone.
  - [x] **frontier-architect/references/phase-protocols.md**: fix the sentence in the `Verifier:` bullet.
  - [x] **system-diagnostics/references/cli-reference.md**: mention the refusal under `advance`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
