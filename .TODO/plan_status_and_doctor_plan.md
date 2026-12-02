# Implementation Plan: `plan-status` Portfolio Overview & `plan-doctor` Drift Repair

> **Origin**: Dec 02 session. Asking "which projects are in progress, completed or not started?" needed a manual loop over `plan_engine.py status <slug>` plus `reconcile`, and the two disagreed with each plan file's own `**Status:**` header.
> **Scope**: `frontier-architect/scripts/` + `frontier-architect/tests/`. Front-door wiring (`diagnose.py plans`, PATH shims) is delegated to `retro_v3_tooling_cli_graph_and_history_plan` Milestone 2 (`expose_cli.py`).

## Design Decisions (user-confirmed)

- **Names**: `plan-status` (read-only) and `plan-doctor` (repair). `project-*` is not used because the repo vocabulary is "plan".
- **Derived state** per plan from four signals: ledger (`.frontier/plans/<slug>/state.json`), plan-file `**Status:**` header, checkbox counts, and kind (plan / backlog / artifact).
- **States**: `not_started`, `in_progress`, `completed`, `stale` (ledger without plan file), `artifact` (learning proposals, execution reports), `unknown` (no milestones, no checkboxes, no header). Drift is a separate flag with reasons, not a state.
- **Precedence rule**: any deliberate `completed` signal (header, ledger, all boxes checked) beats default or stale `in_progress` / `NOT IMPLEMENTED` text. Drift is always reported.
- **Read-only guarantee**: `plan-status` never creates `.frontier/`, never calls `bootstrap_plan`, never writes.
- **Doctor fixes** (all four may apply with `--fix <category>`, dry-run by default): `header-sync`, `classify`, `stale-ledger`, `checkbox`. Each writes an undo record to `.frontier/doctor_backup/`.

## Scenario Combinations Matrix

| Scenario | Preconditions | Expected Behavior | Verifier |
|---|---|---|---|
| Header says COMPLETED, ledger `in_progress` | `frontier_architect_continue`-style plan | state `completed`, drift `header_completed_ledger_in_progress` | `frontier-architect/tests/test_plan_status.py` |
| Header says NOT IMPLEMENTED, ledger `completed` | `universal_debug_observation_connector`-style plan | state `completed`, drift `header_not_started_ledger_completed` | `frontier-architect/tests/test_plan_status.py` |
| `learning_proposal_*` or `*_report` file | Plan file with no milestones | kind `artifact`, hidden from default table, counted in summary | `frontier-architect/tests/test_plan_status.py` |
| Ledger entry with no plan file | `state.json` exists, markdown removed | state `stale` | `frontier-architect/tests/test_plan_status.py` |
| Plan with all boxes unchecked, no ledger | Markdown only | state `not_started` | `frontier-architect/tests/test_plan_status.py` |
| `--json` and `--state in_progress` | Mixed workspace | Machine-readable rows filtered by state | `frontier-architect/tests/test_plan_status.py` |
| No `.frontier/` directory | Fresh workspace | Runs, creates nothing | `frontier-architect/tests/test_plan_status.py` |

## Milestone 1: `plan-status` Read-Only Portfolio Overview *(Active)*
- [x] **frontier-architect/scripts/plan_status.py**: Collect signals per plan (ledger, header, checkboxes, kind), derive state and drift reasons, render a grouped table, `--json`, `--state`, `--all`, `--strict` (exit 1 on drift).
- [x] **frontier-architect/scripts/plan_engine.py**: Register `plan-status` without growing the file past 349 lines.
- [x] **frontier-architect/tests/test_plan_status.py**: Cover every row of the scenario matrix using `Path(tempfile.mkdtemp()).resolve()` workspaces.
- [x] **frontier-architect/references/cli-cheatsheet.md**: Document `plan-status` and its JSON shape.

## Milestone 2: `plan-doctor` Drift Repair *(Deferred to Next Turn / Milestone)*
- [ ] **frontier-architect/scripts/plan_doctor.py**: Dry-run report of problems with proposed fixes; `--fix header-sync|classify|stale-ledger|checkbox|all` with undo records in `.frontier/doctor_backup/`; `reconcile` stays as an alias.
- [ ] **frontier-architect/scripts/plan_engine.py**: Register `plan-doctor` within the line budget.
- [ ] **frontier-architect/tests/test_plan_doctor.py**: Dry-run changes nothing, each fix is idempotent and undoable.
- [ ] **frontier-architect/SKILL.md & references/cli-cheatsheet.md**: Document both commands for agents.
