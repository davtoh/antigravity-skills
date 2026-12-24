# Lint and Type Cleanup Backlog: `audit` passes on the four `scripts/` folders (2026-12-24)

Source: finding 11 of `learning_proposal_retro_9sess_1224.md`. Measured on 2026-12-24 with `diagnose.py audit --path <folder>`:

| Folder | `ruff` | `mypy` | Functions over 40 lines |
| :-- | --: | --: | --: |
| `frontier-architect/scripts` | 5 | 4 | 0 |
| `system-diagnostics/scripts` | 41 | 1 | 0 |
| `app-debugger/scripts` | 0 | 0 | 0 |
| `refactor-monolith/scripts` | 29 | 27 | 4 |

Rules: one milestone = one commit = one `plan_engine.py advance`. Behavior does not change. Some imports look unused but other modules or tests read them through that file: search for users first, and mark a real re-export with `# noqa: F401` instead of removing it. No blanket ignores and no lint rule turned off. Change tracked files with the edit tools; `ruff --fix` is a bulk change by script and needs the user's yes first.

## Milestone 1: frontier-architect and system-diagnostics scripts pass the audit

*Active Execution Target.*

- [ ] **frontier-architect/scripts/**: fix the 5 lint and 4 type findings.
- [ ] **system-diagnostics/scripts/**: fix the 41 lint findings and the relative import in `arch_graph.py`. The packaged skill must still import it.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: refactor-monolith scripts pass the audit

*Deferred to Next Turn / Milestone.*

- [ ] **refactor-monolith/scripts/**: fix the 29 lint and 27 type findings. Where a type finding shows a real missing check (for example a regex that may not match), add a test for that case.
- [ ] **refactor-monolith/scripts/**: split the four functions over 40 lines: `cmd_run_tests` and `cmd_typecheck` in `auxiliary_tool_bridge.py`, `scope_baseline_to_target` in `contract_diff_engine.py`, and `main` in `code_health_audit.py`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
