# Retro Tooling Backlog: Commit-Check Scoping, Audit-Catch Calibration, Plan Integrity & Recipe Hardening (2026-12-19)

Source: 18-session cross-repo retrospective (`retro_18sess_dec08_dec19`, Decisions D1, D2, D3, D4 `skills/`-scoped, D5 coverage & retro-history).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes go in `system-diagnostics/scripts/`. Keep every script under 350 lines (split before growing: `frontier-architect/scripts/plan_engine.py` is currently 336L) and every function under 40 lines. **No client/product name, internal host, route, or absolute user path may appear in any file, fixture, or commit message** (Rule 13; verify with `diagnose.py leak-scan --all-files`).

## Milestone 1: SSOT `retro_commit_check.py` & `transcript_checks.py` Fixes (D1)

- [ ] **system-diagnostics/scripts/retro_commit_check.py**: fix `_step_times` cross-repo commit misattribution so sessions in `<external repo>` that merely invoke `skills/.../scripts/` CLI tools never steal commits belonging to `skills/` (require workspace/edited-path match to `root` or ignore shared skill-runner invocations).
- [ ] **system-diagnostics/scripts/retro_commit_check.py**: fix `_check_verification` false `verification-unrecorded` flags on Windows backslash verifier paths (normalize `\` to `/` on `claim` to match `_blob`) and accept verified `plan_engine.py verify` executions for the commit's milestone.
- [ ] **system-diagnostics/scripts/retro_commit_check.py**: fix `_check_subject` single-file double-counting (count distinct changed files named rather than both `stem` and `name` of the same file, and extend the right boundary to `(?![\w.-])` so naming `diagnose.py` once never fires `file-list-subject`).
- [ ] **system-diagnostics/scripts/transcript_checks.py**: expand `_is_audit_catch` to classify direct `ruff`/`mypy`, `[mini_ci` (underscore), multi-line PowerShell `unittest` commands, and verbose `unittest` runs where `FAILED (failures/errors=...)` appears past char 600 as `audit_catch` instead of `cmd_fail`.
- [ ] **system-diagnostics/scripts/transcript_checks.py**: add a permanent `signature-guess-thrash` flag when a session hits `>= 2` `TypeError`/`AttributeError` unexpected-kwarg or missing-positional-arg errors in probe/benchmark commands.
- [ ] **system-diagnostics/tests/test_retro_commit_check.py** and **system-diagnostics/tests/test_transcript_audit_catches.py**: add unit tests using neutral synthetic fixtures covering cross-repo attribution isolation, Windows backslash and `plan_engine verify` trailers, single-filename subject non-FP, `ruff`/`mypy`/`[mini_ci]`/multi-line & tail `unittest` audit catches, and `signature-guess-thrash`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_retro_commit_check.py system-diagnostics/tests/test_transcript_audit_catches.py system-diagnostics/tests/test_transcript_auditor.py`

## Milestone 2: Plan Integrity, Workspace Digest Parity & `AGENTS.md` Sync (D2) — *Deferred to Next Turn / Milestone*

- [ ] **frontier-architect/scripts/plan_telemetry.py** and **frontier-architect/scripts/plan_sessions.py**: when `plan_engine.py retrospective` runs without explicit `--cid` or `--steps`/`--retries`, attempt workspace-scoped active-session CID fallback (and emit an actionable warning when unresolved) so non-Claude sessions stop leaving `Retrospective integrity` `--steps`/`--retries` gaps.
- [ ] **frontier-architect/scripts/plan_engine.py** (extract helper if approaching 350L; currently 336L) and **frontier-architect/scripts/plan_cli_helpers.py**: warn in `advance` when `verify.json` has no passing verification for `target_idx` (preventing `Verification: not run` surprises) and check all prior milestones (`1..target_idx-1`) for missing retrospectives rather than only `target_idx - 1`.
- [ ] **frontier-architect/scripts/plan_digest.py**, **frontier-architect/scripts/plan_scaffold.py**, and **frontier-architect/scripts/plan_status.py**: preserve `not_started` and `unknown` statuses from `plan-status` in `LEARN_QUEUE.md` (never render them as `in_progress 0/N`) and deduplicate near-identical bullets in `tool_gaps` and `skill_learn_candidates`.
- [ ] **AGENTS.md**: add `perf` to the `diagnose.py` subcommand list in §1 and remove the hardcoded subcommand count (`27`) so `AGENTS.md` stops drifting when new subcommands land.
- [ ] **frontier-architect/tests/test_plan_digest.py**, **frontier-architect/tests/test_plan_retro_signals.py**, and **frontier-architect/tests/test_plan_engine_fixes.py**: add unit tests covering CID fallback/warnings, unverified and missing-prior-retro `advance` warnings, `LEARN_QUEUE.md` status parity, and bullet deduplication.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests frontier-architect/tests/test_plan_digest.py frontier-architect/tests/test_plan_retro_signals.py frontier-architect/tests/test_plan_engine_fixes.py`

## Milestone 3: Recipe & Skill Rules, Retro-History Correctives & Full Sign-Off (D3 + D5) — *Deferred to Next Turn / Milestone*

- [ ] **frontier-architect/references/audit-recipe.md**: mandate looking up class constructors, methods, and schema columns via `diagnose.py arch-map --path . --symbol <Class.method>` before writing any inline benchmark or diagnostic probe.
- [ ] **app-debugger/SKILL.md**: reinforce mandatory `run_diagnose.py debug-retro` closeout for every `/app-debugger` session `>= 20` steps (including RCA-only exits) and `diagnose.py commit-hint` whenever files were modified.
- [ ] **frontier-architect/references/phase-protocols.md**: reinforce 1-milestone-per-session discipline even on small 2-milestone child plans and calling `diagnose.py changelog add` at most once per milestone at closeout.
- [ ] **retro-history correctives & full verification**: log `plan_engine.py retro-history corrective --root .` entries for resolved tags (`retro-commit-cross-repo-misattribution`, `thrash-flag-false-positive`, `signature-guess-thrash`, `retro-steps-missing`, `learn-queue-status-drift`, `debug-retro-missing`, `single-session-bloat`), confirm `diagnose.py leak-scan --all-files` is clean, and run full `ci --fast`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Cross-repo commit check | External-repo session invoking `skills/.../py.cmd` within 30m of a `skills/` commit | `retro_commit_check` does not attribute the `skills/` commit to the external-repo session | `test_retro_commit_check.py` |
| Windows verify trailer | Commit has `Verification: .venv\Scripts\python.exe -m pytest -q` while log blob normalized `/` | `_check_verification` normalizes separators and reports 0 findings | `test_retro_commit_check.py` |
| Single filename in subject | Subject mentions `diagnose.py` once and `diagnose.py` is modified | `_check_subject` counts 1 file (not `diagnose` + `diagnose.py`) and reports 0 findings | `test_retro_commit_check.py` |
| Linter / multi-line unittest | Direct `ruff`/`mypy`, `[mini_ci]`, or multi-line PowerShell `unittest` exit 1 | `_is_audit_catch` classifies as `audit_catch` (not `cmd_fail`) | `test_transcript_audit_catches.py` |
| Probe signature thrash | `>= 2` `TypeError`/`AttributeError` kwarg/arg errors in one session | `transcript_checks` emits `signature-guess-thrash` flag | `test_transcript_audit_catches.py` |
| Retro telemetry fallback | `plan_engine.py retrospective` without `--steps`/`--retries` | Resolves active workspace CID or prints explicit integrity warning | `test_plan_retro_signals.py` |
| Advance without verify/retro | `plan_engine.py advance` with unverified milestone or skipped prior retro | Prints visible warning without silently hiding missing evidence | `test_plan_engine_fixes.py` |
| Workspace digest status | Workspace has `not_started` and `unknown` plans plus duplicate tool gaps | `LEARN_QUEUE.md` shows accurate statuses and deduplicated bullets | `test_plan_digest.py` |
