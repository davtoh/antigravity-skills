# Retro Tooling Backlog: Proposal Noise Filter, Timeout/Orphan Reaper, Celery `bind=True` & Fast `scan` (2026-12-20)

Source: 11-session cross-repo retrospective (`retro_11sess_1220`, Decisions D1–D2).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Keep every script under 350 lines (current counts: `retro_commit_check.py` [312L], `plan_scaffold.py` [297L], `signature_drift_rules.py` [278L], `transcript_proposals.py` [259L], `transcript_checks.py` [257L], `plan_commit_hint.py` [157L], `plan_checks.py` [78L]) and every function under 40 lines. **No client/product name, internal host, route, or absolute user path may appear in any file, fixture, or commit message** (verify with `diagnose.py leak-scan --all-files`).

## Milestone 1: Retro Signal Precision, Commit Window & Queue Hygiene (F1, F3, F8, F9)

*Active Execution Target.*

- [x] **system-diagnostics/scripts/transcript_proposals.py**: filter non-proposal summary/reflection prefixes (`What went well`, `What went wrong`, `Token Grade`, `TRI`) so `PROPOSALS` only surfaces actionable proposals, `/learn` candidates, and tool gaps.
- [x] **system-diagnostics/scripts/transcript_checks.py**: classify truncated background `diagnose.py tests` and `diagnose.py audit` exit-1 outputs as `audit_catch` instead of `cmd_fail`.
- [x] **system-diagnostics/scripts/retro_commit_check.py**: tighten the session start-time lower bound so commits authored before a session started are not attributed to the next session (extract a helper if approaching 350L).
- [x] **frontier-architect/scripts/plan_commit_hint.py**: replace `.replace('_plan', '')` with `.removesuffix('_plan')` when normalizing plan slugs.
- [x] **frontier-architect/scripts/plan_scaffold.py** and **system-diagnostics/scripts/mini_ci_record.py**: prune already-resolved/completed items when refreshing `LEARN_QUEUE.md` and keep `ci_full.json` synced when `diagnose.py ci` exits 0.
- [x] **system-diagnostics/tests/test_transcript_proposals.py**, **system-diagnostics/tests/test_transcript_auditor.py**, **system-diagnostics/tests/test_retro_commit_check.py**, and **frontier-architect/tests/test_plan_engine_fixes.py**: add neutral unit tests covering reflection-bullet filtering, truncated background test `audit_catch`, commit-window lower bound, `.removesuffix('_plan')`, and queue/CI state sync.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_transcript_proposals.py system-diagnostics/tests/test_transcript_auditor.py system-diagnostics/tests/test_retro_commit_check.py frontier-architect/tests/test_plan_engine_fixes.py`

## Milestone 2: macOS Timeout Sizing, Orphan Run Reaper, Celery `bind=True` & Fast `scan` (F2, F4, F5)

*Deferred to Next Turn / Milestone.*

- [ ] **frontier-architect/scripts/plan_checks.py** and **frontier-architect/scripts/plan_engine.py**: raise `ci --checks` timeout to 300s and make `plan_engine.py verify` default/override timeouts configurable for slower local macOS runs.
- [ ] **system-diagnostics/scripts/run_state.py** and **system-diagnostics/scripts/runs_cli.py**: auto-reap stale `running` run records whose PID is no longer alive when listing runs (`diagnose.py runs list`).
- [ ] **system-diagnostics/scripts/signature_drift_rules.py**: detect `bind=True` on Celery `@shared_task` / `@app.task` decorators and set `drop_first=True` so bound task calls do not false-positive `CALLABLE_SIGNATURE_DRIFT`.
- [ ] **system-diagnostics/scripts/surface_scanners.py** and **system-diagnostics/scripts/defect_catalog.py**: add default exclude globs (`.frontier/`, `.diagnostics/`, `.TODO/archive/`, `evals/`) and a `--changed-only` fast mode to `diagnose.py scan` so full-repo scans complete promptly.
- [ ] **system-diagnostics/tests/test_session3_bug_guards.py**, **system-diagnostics/tests/test_run_state.py** (or existing runs test), and **frontier-architect/tests/test_plan_engine_fixes.py**: add neutral unit tests for timeout config, dead-PID orphan reaping, Celery `bind=True` non-FP, and `scan` default excludes / `--changed-only`; log `plan_engine.py retro-history corrective --root .` entries, verify `diagnose.py leak-scan --all-files` clean, and run `diagnose.py ci --root . --fast`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Summary/reflection bullet in chat | `What went well`, `What went wrong`, `Token Grade`, or `TRI` bullet | Filtered out of `PROPOSALS` output | `test_transcript_proposals.py` |
| Truncated background test failure | Truncated `diagnose.py tests` or `diagnose.py audit` exit-1 output | Classified as `audit_catch`, not `cmd_fail` | `test_transcript_auditor.py` |
| Prior-session commit near boundary | Commit timestamp earlier than audited session start time | Not attributed to the following session | `test_retro_commit_check.py` |
| Slug containing `_plan` mid-string | `my_plan_v2_plan` passed to `plan_commit_hint.py` | Normalized to `my_plan_v2` via `.removesuffix('_plan')` | `test_plan_engine_fixes.py` |
| Queue & `ci_full.json` sync | Resolved queue item or green `diagnose.py ci` exit 0 | Stale item pruned; `ci_full.json` records `exit_code: 0` | `test_plan_engine_fixes.py` |
| Slow macOS checks / verify run | `ci --checks` or custom `verify` timeout override | Uses 300s default / configured timeout without premature 180s abort | `test_plan_engine_fixes.py` |
| Dead-PID orphan `running` run | `diagnose.py runs list` encounters `running` record with dead PID | Reaped to terminal stale/error status instead of staying `running` | `test_run_state.py` |
| Bound Celery task call | `@shared_task(bind=True)` called synchronously without `self` | `drop_first=True`; zero `CALLABLE_SIGNATURE_DRIFT` FP | `test_session3_bug_guards.py` |
| Full-repo or changed-only `scan` | `diagnose.py scan --root .` or `--changed-only` | Skips `.frontier/`, `.diagnostics/`, `.TODO/archive/`, `evals/`; completes promptly | `test_session3_bug_guards.py` |
