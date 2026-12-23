# Retro Tooling Backlog: leak-scan merges, fast honest verification, hook precision, commit links, HUD reload (2026-12-22)

Source: `.TODO/archive/learning_proposal_retro_30sess_1222.md` (decisions D1 to D4; "matrix n" is its Part 3).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. No script over 350 lines and no function over 40; extract a module before growing one that is close. Write every generated file with `encoding="utf-8", newline="\n"`. No client data in files, fixtures or messages. Reproduce each bug with a failing test before fixing it.

Order: Milestone 1 here, then Milestones 1 and 2 of `plan_layout_and_marking_plan`, then Milestone 2 here, then Milestone 6 (it makes the rest quicker to verify), then Milestones 3 to 5.

## Milestone 1: leak-scan sees merge commits, and the Windows timing test is stable (matrix 1, 5)

*Active Execution Target.*

- [x] **system-diagnostics/scripts/leak_scan.py**: the per-commit `--range` scan skips merges (`rev-list --no-merges`). Also scan the lines a merge adds that are in none of its parents (conflict resolutions and edits made in the merge), and the merge's message and identities. Do not report again what a parent already contains.
- [x] **system-diagnostics/scripts/leak_rewrite.py**: the rewrite kit lists commits with the same flag; cover merges there too, and make `--check-kit` fail when a term remains in one.
- [x] **system-diagnostics/tests/test_leak_guard_git.py** and **system-diagnostics/tests/test_leak_rewrite.py**: a term added only in a merge commit is reported once; a clean merge of a parent reports nothing new; a term in a merge message is reported.
- [x] **system-diagnostics/tests/test_observation_record_timing.py**: `test_a_real_click_names_its_handler_and_request` assumes the 150 ms handler is slower than the request, which was false on Windows (run 51157314236). Make the fixture's request reliably shorter, or assert the script and the request without assuming which is slowest. Keep the check that the handler is named.
- [x] **repo**: run `leak-scan --range` over the branch since `main` with the fix, and report any new hit to the user before changing history.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_leak_*.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_record_timing.py"`

## Milestone 2: fast and honest verification (matrix 2, 3, 4, 6, 7, 15)

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/scripts/plan_verify.py**: replace the fixed 180 s default. Use 3 times the last passing duration of the same command, never under 600 s; `--timeout` and `PLAN_VERIFY_TIMEOUT` still win. The timeout message names the limit and where it came from.
- [x] **system-diagnostics/scripts/** (new module, used by `mini_ci.py`): run the test files of a suite in parallel parts, at most half the CPU cores and never more than 4 parts with Chrome tests. Run a failed file again alone; if it then passes, report it as FLAKY by name. Print one total and keep every log of a failed part.
- [x] **frontier-architect/scripts/plan_verify.py**: record the real passed and failed totals of `ci --fast` in the baseline (today it says "0 passed").
- [x] **system-diagnostics/scripts/mini_ci_checks.py**: when a `SKILL.md`, `references/`, `evals/` or workflow file changed, Checks also run the fast contract tests (skill evals, workflow parity, token baseline). Keep Checks near its current time.
- [x] **system-diagnostics/tests/test_token_baseline.py**: report every oversized load set in one run, not only the first.
- [x] **frontier-architect/scripts/plan_checks.py**: `advance` lists test files in any skill that name a changed module and were not covered by the milestone's verifier. It is a note, not a block.
- [x] **system-diagnostics/tests/** and **frontier-architect/tests/**: a flaky file is named, a real failure still fails, the limit follows the last duration, and a module imported by another skill's fixture is listed.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: hook, line endings and commit hint (matrix 8, 9, 13, 14, decision D2)

*Deferred to Next Turn / Milestone.*

- [x] **.claude/hooks/block_piped_verifiers.py**: allow `--help` calls, and ignore verifier names that appear only inside a quoted argument (for example `init --verify '...unittest...' | tail`). Keep denying a real piped verifier.
- [x] **.claude/hooks/block_piped_verifiers.py**: deny a background verifier followed by `echo "exit $?"` as the last command, because the task then reports exit 0. The message shows a form that keeps the code (`rc=$?; echo "exit $rc"; exit $rc`).
- [x] **system-diagnostics/scripts/mini_ci_checks.py**: flag a changed tracked file whose working copy has CRLF or mixed line endings where `.gitattributes` asks for LF (`git ls-files --eol`). It checks the result, whichever tool wrote the file.
- [x] **system-diagnostics/scripts/commit_hint.py**: when a message saved by `advance` exists for the same changes, `--verify` and `--why` replace only their own lines and keep the subject and `Plan-Milestone:`; only `--title` or another `--plan` starts a new message.
- [x] **AGENTS.md** and **frontier-architect/references/claude-adapter.md**: remove the co-author trailer instruction for this repository; the `--trailer` flag stays for others.
- [x] **AGENTS.md** Rule 8 area: one line for D2. Tracked files are changed with the edit tools; scripts may write scratch files only; a bulk change by script needs the user's yes, an exact match count for each replacement, and `newline="\n"`.
- [x] **system-diagnostics/tests/test_block_piped_verifiers_hook.py** (move it if it lives elsewhere), **test_commit_hint.py**, **test_mini_ci_checks.py**: one test for each case above.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 4: commit links and audit signals (matrix 10, 12, 16, 17, 18)

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/scripts/** (observations CLI): find stored commit ids that no branch contains and propose the commit with the same subject and changes. Dry run by default, with undo. Never guess between two candidates. Do not touch the real store without the user's yes.
- [x] **frontier-architect/scripts/plan_cli_helpers.py**: `export_after_command` also exports the parent plan of a child plan, so `retrospective` does not leave the master ledger stale.
- [x] **frontier-architect/scripts/plan_cli_retro.py**: `--tri` can be given more than once and keeps every value.
- [x] **system-diagnostics/scripts/static_auditor.py**: a pass without `ruff` or `mypy` says "PASS (lint and types not run)" in the summary line, not only in the log.
- [x] **system-diagnostics/scripts/transcript_cues.py**: recognise the missed complaints listed in matrix 18, with neutral wording in the fixtures.
- [x] **system-diagnostics/scripts/transcript_proposals.py**: "Went well" and "Went wrong" notes are not unadopted proposals.
- [x] **frontier-architect/references/retrospective-recipe.md** rule 7: suggest `regress-audit` only when skill code (`*/scripts/`, `*/assets/`, `*/SKILL.md`) changed since the last full `regress-audit` of this branch, not whenever the branch differs from `main`. If the last audit is not recorded anywhere, have `regress-audit` record the commit it audited; if that commit was rewritten, compare by content. Wording-only changes in `references/` and plan files do not count. Stay within the token baseline.
- [x] **frontier-architect/references/retrospective-recipe.md**: a retrospective ends with one next step and its reason. When a plan was registered, that step is `continue <slug>`; a needed `regress-audit` is named as "before the PR", not as a second `Next:` line. Update `test_retrospective_recipes.py` to match.
- [x] **system-diagnostics/scripts/signature_drift_rules.py**: a call to a function parameter is not a call to a module function of the same name (DEFECT-001).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 5: the HUD says when an extension reload turned it off (matrix 19, 20)

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/assets/** (extension): after a reload the extension forgets its tabs and shows nothing. Show it on the toolbar icon (badge or title). Ask the user before adding any new visible control.
- [x] **system-diagnostics/scripts/observation_extension.py** and **system-diagnostics/references/observations.md**: the steps after a rebuild end with "click the toolbar icon again", and name the folder that was built.
- [x] **frontier-architect/references/plan-contracts.md**: one line: a milestone that changes visible UI includes its check in a real browser, and is not called done while that is open.
- [x] **system-diagnostics/tests/test_observation_extension_e2e.py**: after a reload the icon shows the off state, and a click turns the HUD on again.
- [x] **live check with the user**: reload the extension on a real page and confirm the message and the steps.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_extension*.py"`

## Milestone 6: every verifier is fast, with a time target (user request, 2026-12-22)

*Deferred to Next Turn / Milestone.* Needs the parallel runner of Milestone 2.

Goal: `ci --fast` from about 6 minutes to 2 minutes or less on the user's Mac, with the same tests and the same findings. Also in scope: `ci --checks`, `plan_engine.py verify`, `advance`, `commit-hint`, `regress-audit`, `audit`, `scan`, and the GitHub jobs (on Windows the main suite alone took 640 s). A run split by hand did 2,216 tests in 99 s (session 8e8b39c9), so the goal is realistic.

- [x] **repo**: measure before changing anything. Three runs of each command above, median time, time per stage, and the 20 slowest test files and tests. Write the table into this plan and show it to the user; work on the largest costs first.
- [x] **system-diagnostics/tests/**: remove waste in the slowest tests: one Chrome per test class instead of one per test where isolation allows it, waiting for a condition instead of a fixed sleep, shared read-only fixtures instead of a new git repository per test. No test is deleted, skipped or weakened to save time.
- [x] **system-diagnostics/scripts/** and **frontier-architect/scripts/**: remove repeated work inside one command (the same git call, file scan or parse done by several checks, one Python start per check). Run independent checks side by side.
- [x] **system-diagnostics/scripts/mini_ci_record.py**: when the code, the Python version and the Chrome version match the last full pass, say so and name that run instead of repeating it; `--force` always runs. Never reuse a failed, partial or flaky run.
- [x] **.github/workflows/ci.yml**: use the same parallel runner; keep the local and GitHub steps equal.
- [x] **system-diagnostics/tests/**: the number of tests run before and after is the same, and a deliberately broken test in each suite still fails the run.
- [x] **AGENTS.md** §4: update the times with the measured ones. Each run prints its total time, and warns when it is over the target; it does not fail for being slow.
- [x] **repo**: five full runs in a row with no flaky test, and the before and after table in this plan. If 2 minutes is not reached, report what remains and its cost.

### Measurements (2026-12-23, 10 cores, load average 38 to 224 during the runs)

Median of three runs, seconds; `ci --fast` after is the median of five runs in a row (94, 88, 86, 87, 88), no flaky test.

| Command | Before | After |
| :-- | --: | --: |
| `ci --fast` | 146 (1 flaky file in 3 runs) | 88 |
| `ci --fast`, code that already passed | 146 | 4 |
| `ci --checks` | 24.5 | 4.5 |
| `regress-audit --no-tests` | 17.1 | 3.1 |
| `scan` | 10.3 | 5.5 |
| `audit` | 1.1 | 1.2 |
| `plan_engine.py status` | 0.3 | 0.3 |

`verify` and `advance` cost their verifier plus the Checks tier. `commit-hint` takes 4.5 s with changes; it was only timed on a clean tree before, so there is no comparison.

Stages before: checks 25 s one after another (`regress-audit` 18, contract tests 2.7, `leak-scan` 1.8, validator 1.5, the rest under 0.3 each), suites 121 s.

Slowest test files before, inside the parallel run: `test_observation_extension_e2e` 96.5, `test_observation_pull_choice` 40.0, `test_cdp_inspect` 38.0, `test_observation_pull_edits` 32.4, `test_observation_extension_record` 23.2, `test_observation_hud_e2e` 22.9, `test_observation_pull_cli` 16.7, `test_regress_record` 13.8, `test_observation_hud_capture_diff` 12.8, `test_observation_hud_capture_steps` 12.4, `test_observation_hud_capture` 11.0, `test_leak_rewrite` 10.2, `test_regress_origin` 9.6, `test_observation_hud_capture_forms` 9.3, `test_observation_cli` 8.9, `test_observation_relink` 8.9, `test_observation_hud_shot_viewer` 7.9, `test_observation_hud_capture_look` 7.5, `test_observation_hud_capture_pseudo` 6.8, `test_observation_identity` 6.6.

Slowest tests before: two mocked `test_cdp_inspect` tests at 21.1 and 10.5 (they waited out a 10 s page-load timeout), `test_spike_fixtures` 17.0, `test_forged_tap_events_cannot_add_unknown_fields` 10.8, `test_page_changing_mid_capture_does_not_shift_styles` 8.3, `test_longest_block_is_much_shorter` 7.1, `test_a_second_reload_keeps_the_off_badge` 7.1, `test_live_state_renders_like_static_markup` 7.0; all others under 5.5.

What cost the time: one git process per file in `regress-audit` (1,033), every `scan` rule walking the same trees again, checks one after another, a 0.5 s server shutdown per store pull in the tests, and fixed waits. Flaky causes: Chrome reporting the page as hidden on a busy machine (reproduced; the HUD does not poll then), and a 5 s limit on the preview.

Same results: `regress-audit` findings and `scan` findings (406 on a standard library sample) are identical before and after; all 2,327 tests are still there, plus 17 new ones; a planted failure in each suite fails the run. Not verified: the GitHub jobs on Linux and Windows, until a push.

What remains: Chrome files are most of the suite time, at most 4 at once; the slowest is `test_observation_extension_e2e`, 17 to 46 s depending on the load.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
