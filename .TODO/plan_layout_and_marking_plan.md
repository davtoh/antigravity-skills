# Plan Layout and Marking: commit-sized milestones, init lint, derived status

Source: retrospective of Claude sessions 5dcf0483, 07c337fa, 992c601b, 8ffd3cf7, 3f681db1; decisions in `.TODO/learning_proposal_plan_layout_marking.md`. Trigger: `.TODO/obs_hud_capture_followups_backlog.md` had 9 checkboxes above a catch-all milestone, so the engine showed 0/1 while 3 items had shipped (repaired by hand on 2026-12-14).

Rules: one milestone = one commit = one `plan_engine.py advance`. The checkboxes inside milestones are the only completion truth; prose headers are notes. SSOT for plan tooling is `frontier-architect/scripts/`, for `commit-hint` `system-diagnostics/scripts/`. `plan_engine.py` is 310 lines, so new logic goes into new modules wired with a few lines. Start after `obs_hud_capture_followups_backlog` is finished.

Open: the hook denial on `advance --help | head` (session 07c337fa, step 48) is unverified as a false positive and is not in scope here.

## Milestone 1: Plan anatomy and init lint

- [ ] **frontier-architect/references/plan-contracts.md**: add a short "Plan anatomy" section at the top: template (prose context, then `## Milestone N` with 1 to 6 checkboxes naming files, one `py.sh` verifier per milestone, an `Approval` box first for "ask first" items, manual checks in their own milestone) and the rule one milestone = one commit = one advance; backlogs are exempt from the >= 4 milestones master-roadmap threshold.
- [ ] **frontier-architect/scripts/plan_lint.py**: new module; ERROR on checkboxes outside any milestone, a milestone without a runnable verifier, or bare `python`/`python3` in a verifier; WARN on more than 6 checkboxes in a milestone or "ask first" text without an `Approval` box. Each message names the line and links to "Plan anatomy".
- [ ] **frontier-architect/scripts/plan_engine.py**: `cmd_init` runs the lint after parsing; errors fail `init` with exit 1 and register nothing; warnings print and continue.
- [ ] **frontier-architect/tests/test_plan_lint.py**: one fixture per error and warning, plus a clean plan; the repaired `obs_hud_capture_followups_backlog.md` passes clean.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*.py"`

## Milestone 2: --backlog makes one milestone per item

- [ ] **frontier-architect/scripts/plan_backlog.py**: `wrap_backlog` turns each top-level `- [ ]` item into its own `## Milestone N: <item summary>` with the `--verify` command as its verifier; never append a catch-all milestone; leave context prose above in place.
- [ ] **frontier-architect/tests/test_plan_backlog.py**: a 5-item fixture yields 5 milestones that pass the Milestone 1 lint; `advance --milestone 2` ticks only item 2.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_backlog.py"`

## Milestone 3: Status from checkboxes only

- [ ] **frontier-architect/scripts/plan_status.py**: stop reporting `header_completed_ledger_in_progress` and `header_not_started_ledger_completed` as drift; show a prose header that contradicts the checkboxes as one info note; keep `uncheckboxed_bullets` and the checkbox-based reasons.
- [ ] **frontier-architect/scripts/plan_status.py**: new drift reason `ledger_lag:<n>` when `git log --grep "[<slug>]"` finds more commits since the plan was registered than milestones recorded as completed (skip silently outside git).
- [ ] **frontier-architect/tests/test_plan_status.py**: header contradiction is info, not drift; `ledger_lag` fires on a temp git repo fixture with 2 tagged commits and 0 advances.
- [ ] **.TODO/**: run `plan_engine.py plan-doctor --fix header-sync` dry run, then apply it to the currently drifting plans; record the `--undo` run id in the commit body.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_status.py"`

## Milestone 4: commit-hint points at the milestone to advance

- [ ] **system-diagnostics/scripts/commit_hint.py**: when the diff or title names a plan slug or an item id (for example `OBS-006`) that matches an open milestone, print `Next: plan_engine.py advance <slug> --milestone N` instead of the generic line; never tick anything.
- [ ] **system-diagnostics/tests/**: test with a fixture plan where an item id maps to milestone 2, and with no match (generic Next line kept).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_commit_hint*.py"`

## Milestone 5: Approval box blocks advance

- [ ] **frontier-architect/scripts/plan_engine.py** (or a small helper module): before patching checkboxes, `advance --milestone N` refuses with exit 1 when milestone N has an unticked `**Approval**` box, and says how to record the answer; every other advance is unchanged.
- [ ] **frontier-architect/tests/**: refused with an unticked Approval box; succeeds once it is ticked; milestones without one are unaffected.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_*.py"`

## Milestone 6: Retrospective ledger-lag check and docs

- [ ] **frontier-architect/references/retrospective-recipe.md**: Part 4 flags every `ledger_lag` plan from `plan-status` (Milestone 3) as a finding, even when the transcript audit shows 0 failures.
- [ ] **frontier-architect/references/cli-cheatsheet.md** and **system-diagnostics/references/cli-reference.md**: document the init lint exit codes, the new `--backlog` shape, `ledger_lag`, and the Approval refusal.
- [ ] **repo**: run `diagnose.py ci --root . --fast` and `diagnose.py audit --path frontier-architect/scripts` (no file over 350 lines).

Verifier: `sh system-diagnostics/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
