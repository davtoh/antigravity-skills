# Audit 2026-12-24: Small Fixes Before Milestone 2 (OBS-059, A5, A6)

> Origin: `/frontier-architect audit` with the linked observation store, 2026-12-24. Decision (user): these fixes first, then `step_2_observation_site`.

Related plan: `obs_projects_and_safe_data_master_roadmap`.

| P | ID | Symptom | Root cause | Missed by |
| :--- | :--- | :--- | :--- | :--- |
| P1 | A5 | `audit --path .` reports 1 type error, while `audit --path system-diagnostics` reports 86 | mypy exits 2 on a duplicate `tests` module and checks nothing; `audit_stages.run_linter` counts that line as one finding, so `audit-brief` does not list mypy as UNVERIFIED | tests |
| P2 | OBS-059 | The browser runs an old extension build and nothing says so (seen 2026-12-22 and again 2026-12-24) | the build hash is only in the manifest; the HUD never compares it with the source the store runs from | tests |
| P3 | A6 | `brief` says 0 files are over 350 lines while 5 tracked test files are | `brief_sections.architecture` scans without tests and does not say so | tests |

Rules: write the failing test before each fix. No file over 350 lines, no function over 40; HUD assets stay under 300 lines. One milestone = one `plan_engine.py advance` = one commit, after the user's yes.

## Milestone 1: The audit and the brief say what they did not check (A5, A6)

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_static_auditor.py**: a folder with two `tests` packages gives an mypy `ERROR` that names the blocking line, not a finding; normal type errors (exit 1) stay findings; `audit-brief` lists mypy under `UNVERIFIED`.
- [x] **system-diagnostics/scripts/audit_stages.py**: treat mypy exit 2 as `ERROR` (nothing was checked), show the blocking line and say to run `audit --path <folder>` per folder. The exit code stays 1.
- [x] **system-diagnostics/scripts/brief_sections.py** and **system-diagnostics/tests/test_brief.py**: the architecture line says that test files are not counted.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_static_auditor*.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*brief*.py"`

## Milestone 2: An old extension build says it is old (OBS-059)

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/tests/test_observation_extension.py** and **test_observation_bridge_routes.py**: same build gives no message; a different build gives one message; a store that sends no build gives none.
- [x] **system-diagnostics/scripts/observation_extension.py**: one function returns the build hash; the build writes it where the service worker can read it. Building outside the default folder prints which other build exists, so two copies are noticed.
- [x] **system-diagnostics/scripts/observation_routes.py**: `GET /health` returns `extension_build` as an additive field. If the hash cannot be computed (a vendored copy has no `extension/`), the field is left out and `/health` still answers 200.
- [x] **system-diagnostics/extension/sw.js**: on turn-on, compare both values. When they differ the HUD still starts, and its status line says to run `observations extension`, press Reload and reload the tab.
- [x] **system-diagnostics/references/observation-connector-contract.md** and **observations.md**: the new field, and that the store must be restarted after its Python code changes.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
