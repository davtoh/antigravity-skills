# Regress-audit backlog: tools-and-planning-5 (`07e1094` vs `9fc022c`)

- **Goal:** get PR #19 green, let `regress-audit` pass on this repo, and make the docs match the code.
- **Rules:** one milestone = one `advance` = one commit, made only after you say yes. No push without asking.
- **On start:** copy this to `.TODO/regress_audit_tools_and_planning5_backlog.md` and register it with `plan_engine.py init --backlog`.

## Milestone 1: Fix the failing tests

- [x] **system-diagnostics/tests/test_observation_hud_shot_viewer.py**: count and close only new targets of type `page`, so a `chrome-extension` target no longer fails the new-tab test.
- [x] **system-diagnostics/tests/test_mini_ci_checks.py**: clear `DIAGNOSE_REGRESS_CHILD` in `TestRegressStep` and `TestWorkflowParity`; add a test that the variable still skips the nested audit.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_mini_ci_checks.py"`
Also: run it once with `DIAGNOSE_REGRESS_CHILD=1` set, and the shot viewer test 10 times, because its failure depends on timing.

## Milestone 2: Make `regress-audit` say what failed

- [x] **system-diagnostics/scripts/regress_audit.py**, **regress_worktree.py**: put the failing test names in the JSON and the finding. Today the log is deleted, so finding them took a second full run.
- [x] **system-diagnostics/tests/test_regress_audit_runs.py**: cover names from a failing suite and an empty list from a passing one.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_regress_audit*.py"`

## Milestone 3: Correct the docs (and one command's output)

- [x] **AGENTS.md**, **run-state-and-guards.md**, **phase-protocols.md**, **system-diagnostics/evals/evals.json**: `commit-hint` needs `--title` when no plan changed.
- [x] **AGENTS.md**, **system-diagnostics/SKILL.md**: on a leak, `advance` completes the milestone but withholds the commit message.
- [x] **cli-cheatsheet.md**, **phase-protocols.md**: restore the correct `<config_dir>` definition.
- [x] **app-debugger/SKILL.md**, **environment-and-reporting.md**: one closeout order: `debug-retro`, `transcript-audit`, `commit-hint` last.
- [x] **cli-reference.md**: `--connect-timeout` default is 30 s.
- [x] **changelog_manager.py**, its tests, and the refactor-monolith docs: replace the raw `git commit` snippet with a pointer to `commit-hint`.
- [x] Check the sweep's 11 unconfirmed items against the code; fix the real ones and list the rejected ones here. Result: none rejected; both suspected items (runs are stored under the current folder, `ARCHITECTURE.md` shim paths) were real too. Left as they are: the `.venv` step is still missing from both app-debugger and refactor-monolith launchers and from the frontier-architect `py.cmd` (documented instead).
- [x] **CHANGELOG.md**: record the work with `diagnose.py changelog add`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Done when

- `regress-audit` reports no new test failure. Its "3 tests removed" finding will remain: it is a false positive, since all three were rewritten.
- After a push you approve, PR #19 passes on Ubuntu and Windows.

## Questions for you

- Should `changelog add` stop printing `git commit` (my default), or keep it for repos without these skills?
- Should `advance` instead refuse before marking the milestone complete? I assumed no: fix the docs, not the behaviour.
