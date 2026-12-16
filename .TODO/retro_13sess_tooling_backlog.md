# Retro Tooling Fixes: truthful verification, CI refresh and retro checks (2026-12-16)

Source: `.TODO/learning_proposal_retro_13sess_1216.md` (sections 3, 6 and 7; decisions in section 9). Runs before Milestone 7 of `obs_hud_any_page_backlog`.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes go in `system-diagnostics/scripts/`. Files stay under 350 lines and functions under 40.

## Milestone 1: One source for verification

- [x] **frontier-architect/scripts/plan_milestone_verify.py**: read the `Verifier:` line of each milestone, record the last `verify` result per milestone, and build the commit's `Verification:` text from that record (`not run` when there is none, the failing exit code when it failed).
- [x] **frontier-architect/scripts/plan_parser.py**: accept test commands that start with the `sh .../py.sh` launcher.
- [x] **frontier-architect/scripts/plan_verify.py** and **plan_engine.py**: `verify` runs the active milestone's command (or `--milestone N`), and stops instead of reusing the last command anyone ran.
- [x] **frontier-architect/scripts/plan_commit_hint.py**: `advance` writes the recorded command and result, never fixed text.
- [x] **frontier-architect/scripts/plan_engine.py**: `next` prints the ready-to-run `verify`, `advance` and `retrospective` commands.
- [x] **frontier-architect/scripts/plan_telemetry.py**: `retrospective` fills in steps from `CLAUDE_CODE_SESSION_ID` when `--steps` and `--cid` are missing.
- [x] **frontier-architect/tests/test_plan_milestone_verify.py**: cover each rule above, including two plans in one workspace.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"`

## Milestone 2: CI refreshes the generated block

- [x] **system-diagnostics/scripts/mini_ci.py**: a local run rewrites a stale `ARCHITECTURE.md` block, says so and continues; with env `CI` set it stays a strict check.
- [x] **system-diagnostics/tests/**: cover the local refresh and the strict check.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_mini_ci*.py"`

## Milestone 3: Scanner false alarms

- [ ] **system-diagnostics/scripts/cross_module_rules.py**: recognise tuple assignments to `self`, and treat a class with a base that is not in the scanned files as dynamic.
- [ ] **system-diagnostics/tests/**: both patterns stay quiet and a real missing attribute is still reported.
- [ ] **.diagnostics/defect_catalog.json**: dismiss DEFECT-001 with its reason and rescan (local file, not committed).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_cross_module*.py"`

## Milestone 4: Plan files and commit subjects

- [ ] **frontier-architect/scripts/plan_engine.py**: `status` names the missing plan path when only its ledger exists and checks git stashes for it; `init` prints a commit hint for a new plan file.
- [ ] **system-diagnostics/scripts/commit_hint.py**: ask for `--title` instead of building a subject from file names.
- [ ] **.TODO/archive/learning_proposal_claude_12sess_1211.md**: restore from `e58c8cd`, and run `plan-doctor --fix header-sync`.
- [ ] **frontier-architect/tests/** and **system-diagnostics/tests/**: cover the three behavior changes.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 5: Retro checks

- [ ] **system-diagnostics/scripts/transcript_claude.py**: count `debug-retro` only when the command ran, and mark a session as debugging from the typed `/app-debugger` command.
- [ ] **system-diagnostics/scripts/retro_commit_check.py**: also match later commits through `Plan-Milestone`, flag file names used as a subject, and flag a `Verification:` line with no matching recorded run.
- [ ] **frontier-architect/references/retrospective-recipe.md**: report commits ahead of the remote and the last CI result.
- [ ] **system-diagnostics/tests/**: cover each rule.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
