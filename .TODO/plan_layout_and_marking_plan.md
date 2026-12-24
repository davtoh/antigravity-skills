# Plan Layout and Marking: one milestone per backlog item, status from checkboxes, init lint

Source: retrospective of Claude sessions 5dcf0483, 07c337fa, 992c601b, 8ffd3cf7, 3f681db1; decisions in `.TODO/archive/learning_proposal_plan_layout_marking.md`. Registered 2026-12-14, not started. Checked against the code and reordered on 2026-12-22 (`.TODO/archive/learning_proposal_retro_30sess_1222.md`, decision D3).

Rules: one milestone = one commit = one `plan_engine.py advance`. The checkboxes inside milestones are the only completion truth; prose headers are notes. SSOT for plan tooling is `frontier-architect/scripts/`, for `commit-hint` `system-diagnostics/scripts/`. `plan_engine.py` is 336 lines, so new logic goes into new modules wired with a few lines.

Order: Milestones 1 and 2 run right after Milestone 1 of `retro_30sess_1222_tooling_backlog`. Milestones 3 and 4 can wait until that backlog is done.

## What changed since this plan was written

| Old item | State on 2026-12-22 |
|---|---|
| Backlog items as milestones (old M2) | Not done. `wrap_backlog` still adds one catch-all milestone, so `advance` ticks only that box (session 5a54f6bd) |
| Header contradictions are not drift (old M3) | Not done, and more urgent. `ci --checks` now fails on this drift (`981d72b`), which cost several sessions extra full runs. `63e67a5` fixed one cause: completed plans without milestones falling back to in progress |
| Apply `header-sync` to drifting plans (old M3) | Done by later sessions; `plan-doctor` reports no header drift now. Task removed |
| `ledger_lag` (old M3) | Not done. It searched for `[<slug>]` in commit subjects, which are no longer written. It must use the `Plan-Milestone: <slug>#<n>` line |
| `commit-hint` points at the milestone (old M4) | Mostly covered: it now prints `/frontier-architect continue <slug>`. Dropped |
| Init lint and Approval box (old M1, M5) | Not done. Merged into Milestone 3 |
| Hook denial on `advance --help \| head` | Confirmed as a false positive for `--help`; fixed in `retro_30sess_1222_tooling_backlog` Milestone 3 |

## Milestone 1: --backlog makes one milestone per item

*Active Execution Target.*

- [x] **frontier-architect/scripts/plan_backlog.py**: `wrap_backlog` turns each top-level `- [ ]` item into its own `## Milestone N: <item summary>` with the `--verify` command as its verifier; never append a catch-all milestone; nested lines stay with their item; context prose above stays in place; already ticked items are kept as done.
- [x] **frontier-architect/tests/test_plan_backlog.py**: a 5-item fixture yields 5 milestones; `advance --milestone 2` ticks only item 2; a file with CRLF line endings works and is written back with LF.
- [x] **AGENTS.md** Rule 11 and **frontier-architect/references/plan-contracts.md**: a backlog has one milestone per item and is exempt from the >= 4 milestones master-roadmap rule.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_backlog.py"`

## Milestone 2: Status from checkboxes only

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/scripts/plan_status.py**: stop reporting `header_completed_ledger_in_progress` and `header_not_started_ledger_completed` as drift; show a prose header that contradicts the checkboxes as one info note. Plans without checkboxes keep their recorded state. Keep `uncheckboxed_bullets` and the checkbox-based reasons.
- [x] **frontier-architect/scripts/plan_status.py**: new drift reason `ledger_lag:<n>` when commits on the current branch carry `Plan-Milestone: <slug>#<n>` for milestones that are not recorded as completed (skip silently outside git).
- [x] **system-diagnostics/scripts/mini_ci_checks.py**: the drift step in Checks fails only on checkbox and ledger contradictions, not on prose headers.
- [x] **frontier-architect/tests/test_plan_status.py** and **system-diagnostics/tests/test_mini_ci_checks.py**: a header contradiction is info and Checks pass; `ledger_lag` fires on a temp git repository with 2 such commits and 0 advances; a rewritten commit is not counted twice.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_status.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_mini_ci_checks.py"`

## Milestone 3: Init lint and the Approval box

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/references/plan-contracts.md**: short "Plan anatomy" section at the top: prose context, then `## Milestone N` with 1 to 6 checkboxes naming files, one `py.sh` verifier per milestone, an `**Approval**` box first for "ask first" items.
- [x] **frontier-architect/scripts/plan_lint.py**: new module, called by `init`. ERROR on checkboxes outside any milestone, a milestone without a runnable verifier, or bare `python`/`python3` in a verifier: `init` exits 1 and registers nothing. WARN on more than 6 checkboxes or "ask first" text without an Approval box. Each message names the line.
- [x] **frontier-architect/scripts/** (small helper module): `advance` refuses with exit 1 while the milestone has an unticked `**Approval**` box, and says how to record the answer.
- [x] **frontier-architect/tests/test_plan_lint.py**: one fixture per error and warning, a clean plan, and the Approval refusal with and without the tick. The plans now in `.TODO/` give no errors.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*.py"`

## Milestone 4: Docs and full run

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/references/retrospective-recipe.md**: Part 4 reports every `ledger_lag` plan as a finding, even when the transcript audit shows no failures.
- [x] **frontier-architect/references/cli-cheatsheet.md** and **system-diagnostics/references/cli-reference.md**: document the init lint exit codes, the new `--backlog` shape, `ledger_lag`, and the Approval refusal.
- [x] **repo**: `diagnose.py audit --path frontier-architect/scripts` shows no file over 350 lines.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
