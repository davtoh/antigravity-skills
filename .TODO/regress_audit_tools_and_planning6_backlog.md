# Regress-audit backlog: tools-and-planning-6 (`8b5f484` vs `9fc022c`)

- **Goal:** make `regress-audit` finish cleanly and report timeouts distinctly, reconcile the verified doc/script contradictions from the `feature/tools-and-planning-6` audit, and restore full HEAD test evidence.
- **Engine baseline:** `8b5f484ad0ae5b811a073212b7309cfd39cc036b` vs merge-base `9fc022c24d98038005001efe83d03991c920cb05` (`main`). Base passed (`1224` passed, `0` failed, `3` skipped). Head timed out at `900s` (`712` passed, `0` failed, `4` skipped) because `regress_audit.py` ran `ci --fast` suites serially on Windows.
- **Adjudicated engine findings:** all 5 `RA-WEAKENED-TESTS-53d738` removed test names were replaced by stronger tests (`test_each_item_becomes_its_own_milestone`, `test_message_is_commit_text_only_without_shell_wrapper_or_coauthor`, `test_contradicting_completed_header_is_only_a_note`, `test_recipe_has_five_parts_and_both_vendor_sections`, `test_no_plan_title_asks_for_title_instead_of_file_names` / `test_agent_layout_names_new_files_and_the_commit_line_without_staging`). The 1 extra skip (`3 -> 4`) and incomplete HEAD run remain `UNVERIFIED` until HEAD finishes without timeout.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Milestone 1: regress_audit.py (RA-NEW-FAILURE-d58643, RA-WEAKENED-TESTS-53d738): run…

- [x] **system-diagnostics/scripts/regress_audit.py** (`RA-NEW-FAILURE-d58643`, `RA-WEAKENED-TESTS-53d738`): run `ci --fast` suites in parallel (or preserve last running suite/test and skip delta when a run times out) and report `status: "timeout"` distinctly instead of `"tests pass at base but fail at head"`; cover timeout reporting and skip-diff capture in `system-diagnostics/tests/test_regress_audit_runs.py`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 2: plan_telemetry.py, frontier-architect/scripts/plan_retro_integrity.py…

- [x] **frontier-architect/scripts/plan_telemetry.py**, **frontier-architect/scripts/plan_retro_integrity.py**, **system-diagnostics/scripts/transcript_checks.py**, **frontier-architect/references/plan-contracts.md**, **system-diagnostics/SKILL.md**, **system-diagnostics/references/cli-reference.md**: unify the retrospective step-count grade-cap rubric (currently `steps > 100 -> C` in `plan_telemetry.py:98-100` and `plan-contracts.md:63`, vs `steps > 140` or `(steps > 100 and retries >= 2)` in `plan_retro_integrity.py:12-19` and `transcript_checks.py:72-78`) and document the `steps` thresholds in `transcript-audit` docs.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 3: cdp_inspect.py, system-diagnostics/references/cli-reference.md: either…

- [x] **system-diagnostics/scripts/cdp_inspect.py**, **system-diagnostics/references/cli-reference.md**: either honor `--port` in `run_live` (`cdp_inspect.py:196-226`) or explicitly document that `--port` applies only to `--headless` (`cdp_args.py:46`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 4: SKILL.md, app-debugger/references/environment-and-reporting.md…

- [x] **app-debugger/SKILL.md**, **app-debugger/references/environment-and-reporting.md**, **system-diagnostics/scripts/debug_retro.py**: align `debug-retro --plan <slug>` behavior with docs (currently `debug_retro.py:137-143` returns early after `write_learning_scaffold`, which only writes `LEARNING_SCAFFOLD.md` and does not update `.frontier/LEARN_QUEUE.md`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 5: py.cmd, app-debugger/scripts/py.cmd, refactor-monolith/scripts/py.cmd…

- [x] **frontier-architect/scripts/py.cmd**, **app-debugger/scripts/py.cmd**, **refactor-monolith/scripts/py.cmd**: align Windows `py.cmd` launchers with `system-diagnostics/scripts/py.cmd:6-10` so they check `%CD%\.venv\Scripts\python.exe` before `%VIRTUAL_ENV%` (per `AGENTS.md` Rule 10).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 6: cli-cheatsheet.md…

- [ ] **frontier-architect/references/cli-cheatsheet.md**, **frontier-architect/references/ledger-export-contract.md**, **system-diagnostics/references/cli-reference.md**, **app-debugger/references/environment-and-reporting.md**, **app-debugger/SKILL.md**, **system-diagnostics/SKILL.md**: fix verified doc drift (`observations` accepts `--root` alias in `observation_cli.py:44`; `plan_ledger_export.py --check` / `mini_ci_detect.py:240-245` only check existing `.TODO/ledger/*.json` files; `arch-map` synopsis omits `--symbol`/`--dependents`; `environment-and-reporting.md:30` uses bare `python -c` with nested quotes; `traces --scaffold` omits `django`; `debug-retro --status` omits `escalated`; minor omitted synopsis flags `--timeout`, `show`, `--debug`, `--jobs`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 7: Full verification: rerun regress-audit (or diagnose.py ci --root .…

- [ ] **Full verification**: rerun `regress-audit` (or `diagnose.py ci --root . --fast` on HEAD `8b5f484` / fix branch) to completion with zero timeouts and confirm the `3 -> 4` skip delta.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
