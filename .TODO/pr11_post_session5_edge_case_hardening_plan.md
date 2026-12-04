# PR #11 Post-Session 5 Edge-Case Hardening, Run-State & Evals Parity Plan

> **Branch**: `feature/skill-normalizations-strengthening-3` (commits `5783071..HEAD`, audited at `b668e6b` vs `main` `d278abb`)
> **Scope**: Fix edge cases introduced in the 10 commits after PR #11's first hardening pass (`5783071` — Session 5 static guards, `run_state`/`runs_cli`/`audit_stages`/`native_exec`, `commit-hint`, `plan_verify` run-state consumption, and Rule 12 heredoc stripping), add missing `skill-creator` evals parity for those features, and clean up test hygiene/budget overruns.
> **Cross-Machine Continuation**: Run `/frontier-architect continue pr11_post_session5_edge_case_hardening_plan` (after `plan_engine.py init .TODO/pr11_post_session5_edge_case_hardening_plan.md`).

---

## Modularity & Non-Regression Invariants

- All modified `.py` files must stay under `350L` soft / `500L` hard, `<= 12` methods/class, `<= 40L`/function (`diagnose.py audit --path <targets>`).
- Zero regressions across `.github/scripts/validate_skills.py` and all 4 skill `unittest` suites (`frontier-architect`, `system-diagnostics`, `app-debugger`, `refactor-monolith`).
- Portable POSIX repo-relative paths only; no local `file:///` URIs or absolute machine paths.

---

## Scenario Combinations Matrix

| Subsystem | Scenario / Edge Case | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| CSS `[hidden]` Guard (`AUD-09`) | `#live-stream-img { display: block; }` alongside global `[hidden] { display: none; }` or `.feed[hidden] { display: none; }`, or `#live-stream-img[hidden] { opacity: 0; }` | Still flagged (neither `[hidden]` `(0,1,0)` nor `.feed[hidden]` `(0,2,0)` beats `#id` `(1,0,0)`); passes only when `#live-stream-img[hidden]` declares `display: none` | `test_surface_contracts_session5.py` |
| Router DI Guard (`AUD-07`) | `Depends(get_db())` eager call, `deps.get_db()` attribute call, nested `dashboard/routers/v1/cams.py` | All three flagged; `Depends(get_db)` and `request.app.state.get_db()` stay clean | `test_surface_contracts_session5.py` |
| Rule 12 Hook | `echo "a << EOF"\npython -m unittest \| tail -5`; `set -o pipefail; set +o pipefail; pytest \| head -5`; hyphenated `<<'END-MSG'` | Quoted `<<` does not swallow next line (blocked); `set +o pipefail` re-enables guard (blocked); hyphenated heredoc body ignored (allowed) | `test_block_piped_verifiers_hook.py` |
| Run State & CLI | `diagnose.py runs status ../../.frontier`; corrupt `state.json` in one run dir; `run_tracked(..., quiet=True, timeout=0.5)` | Traversal rejected (exit 1); `list_runs` skips corrupt dir; timeout summary written to original stdout (not swallowed in log or stderr) | `test_run_state.py` |
| Native Exec & Audit Stages | `run_native` timeout on Windows PowerShell; `mypy`/`ruff` non-zero exit with config error on `stderr` only | Timeout message printed to `stdout` (zero native stderr); `audit_stages` surfaces `stderr` lines instead of `Flagged 0 error(s)` | `test_native_exec.py`, `test_audit_stages.py` |
| Compound Verifier Run State | `plan_verify` running two `diagnose.py` commands chained (`tests && audit`) where first fails or prints test counts | Aggregates all new runs created during verify; preserves `passed_tests` and fails if any run ended in `error`/`timeout`/`killed` | `test_plan_verify_run_state.py` |
| Skill Evals & Plan Hygiene | Post-`5783071` features (`ROUTER_BARE_DI_LOOKUP`, `HIDDEN_ATTR_SPECIFICITY_OVERRIDE`, `runs`, `--quiet`, `--only`, `commit-hint`) | Covered in `evals.json`, `trigger_eval.json`, `test_skill_evals.py`; `validate_skills.py` passes | `validate_skills.py`, `test_skill_evals.py` |

---

## Milestone 1: Static Guards & Rule 12 Hook Edge-Case Fixes *(Active)*

- [ ] **system-diagnostics/scripts/surface_layout_checks.py**: Strip CSS `/* ... */` comments before rule parsing; remove the invalid `or "[hidden]" in selectors` and `.class[hidden]` exemptions in `check_hidden_attr_specificity`; require an `#<eid>[hidden]` selector whose rule body declares `display: none`.
- [ ] **system-diagnostics/scripts/router_di_rules.py**: Remove `in_depends` suppression (so eager `Depends(get_db())` is flagged while valid `Depends(get_db)` stays clean), detect module-qualified `deps.get_db()` (`ast.Attribute` excluding `*.app.state.*`), and match nested router packages (`"routers" in p.parts[:-1]`).
- [ ] **.claude/hooks/block_piped_verifiers.py**: Make `strip_heredoc_bodies` quote-aware (ignore `<<` inside single/double quotes) and support hyphenated delimiters (`[\w-]+`); reset `pipefail = False` on `set +o pipefail` in `violates()`.
- [ ] **system-diagnostics/tests/test_surface_contracts_session5.py**: Update `test_class_hidden_override_passes` to assert `.feed[hidden]` and bare `[hidden]` do NOT suppress `#id { display: ... }`, add `#id[hidden] { opacity: 0; }` negative test, add `Depends(get_db())` / `deps.get_db()` / nested `routers/v1/` tests, and clean up temp dirs via `addCleanup`.
- [ ] **system-diagnostics/tests/test_block_piped_verifiers_hook.py**: Add regression tests for quoted `<<`, `set +o pipefail`, and hyphenated heredoc delimiters.

### Verifier (Milestone 1)
- `python -m unittest system-diagnostics/tests/test_surface_contracts_session5.py system-diagnostics/tests/test_block_piped_verifiers_hook.py`
- `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/surface_layout_checks.py system-diagnostics/scripts/router_di_rules.py .claude/hooks/block_piped_verifiers.py`

---

## Milestone 2: Run-State, Native Exec, Audit Stages & Plan Verify Hardening *(Deferred to Next Turn / Milestone)*

- [ ] **system-diagnostics/scripts/runs_cli.py**: Reject `args.run_id` containing path separators or `..` and assert `run_dir.resolve().is_relative_to(runs_root.resolve())`.
- [ ] **system-diagnostics/scripts/run_state.py**: Guard `list_runs` against malformed `state.json` per directory; preserve original stdout fd in `_capture` so `_start_timer._expire` emits timeout summary to the caller's stdout even under `quiet=True`; save/restore prior `ACTIVE` in `run_tracked`.
- [ ] **system-diagnostics/scripts/native_exec.py**: Write the `[TIMEOUT]` banner to `sys.stdout` instead of `sys.stderr` to preserve PowerShell zero-stderr safety.
- [ ] **system-diagnostics/scripts/audit_stages.py**: When `proc.returncode != 0` and `proc.stdout` yields 0 matched lines, fall back to `proc.stderr` lines so config/CLI errors are never masked as `Flagged 0 error(s)`.
- [ ] **frontier-architect/scripts/plan_verify.py**: Update `_consume_run_state` to inspect all runs created during `cmd_verify` (combining logs for `_parse_test_counts` and failing if any run has `status` in `("error", "timeout", "killed")`).
- [ ] **system-diagnostics/tests/test_run_state.py**: Add traversal, corrupt `state.json`, quiet-timeout stdout, and `addCleanup` temp-dir hygiene tests; add `stderr`-only error tests in `system-diagnostics/tests/test_audit_stages.py`, stdout timeout test in `system-diagnostics/tests/test_native_exec.py`, and multi-run test in `frontier-architect/tests/test_plan_verify_run_state.py`.

### Verifier (Milestone 2)
- `python -m unittest system-diagnostics/tests/test_run_state.py system-diagnostics/tests/test_native_exec.py system-diagnostics/tests/test_audit_stages.py frontier-architect/tests/test_plan_verify_run_state.py`
- `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/runs_cli.py system-diagnostics/scripts/run_state.py system-diagnostics/scripts/native_exec.py system-diagnostics/scripts/audit_stages.py frontier-architect/scripts/plan_verify.py`

---

## Milestone 3: Evals Parity, Plan-Doctor Sync & Test Budget Cleanup *(Deferred to Next Turn / Milestone)*

- [ ] **system-diagnostics/evals/evals.json**: Add deterministic eval cases covering Session 5 guards (`ROUTER_BARE_DI_LOOKUP`, `HIDDEN_ATTR_SPECIFICITY_OVERRIDE`), tracked runs (`diagnose.py runs`, `--quiet`, `audit --only`), and zero-input `diagnose.py commit-hint`.
- [ ] **system-diagnostics/evals/trigger_eval.json**: Add balanced positive/negative trigger queries for run-state inspection and Session 5 static contract guards, and extend `system-diagnostics/tests/test_skill_evals.py` anchors accordingly.
- [ ] **system-diagnostics/tests/test_observation_cli.py**: Split `CliTests` (13 methods -> `<= 12` methods/class); trim or split `frontier-architect/tests/test_plan_engine_fixes.py` (`TestPlanEngineFixes` 13 methods, 56L function), `system-diagnostics/tests/test_changelog_manager.py` (377L), and `system-diagnostics/tests/test_diagnose.py` (398L) below `350L` / `12` methods.
- [ ] **frontier-architect/scripts/plan_engine.py**: Run `plan-doctor --fix header-sync` to reconcile the 2 drifted ledgers (`diagnostics_and_debugging_architecture_plan_refined`, `frontier_architect_continue_implementation_plan`) and verify full regression across all skills.

### Verifier (Milestone 3)
- `python .github/scripts/validate_skills.py`
- `python -m unittest discover -s frontier-architect/tests -p "test_*.py"`
- `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
- `python -m unittest discover -s app-debugger/tests -p "test_*.py"`
- `python -m unittest discover -s refactor-monolith/tests -p "test_*.py"`
