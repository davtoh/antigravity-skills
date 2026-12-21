# Retro Tooling Backlog: Cross-Repo Commit Guard, Debug-Retro Gate, Proposal/Grep Precision & Milestone-Size Warning (2026-12-20)

Source: 12-session cross-repo retrospective (`retro_12sess_1220`, Decisions D1–D4).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Keep every script under 350 lines (current counts: `plan_engine.py` [336L], `retro_commit_check.py` [321L], `transcript_proposals.py` [260L], `transcript_checks.py` [259L], `plan_commit_hint.py` [157L], `plan_commit_resolve.py` [144L]) and every function under 40 lines; extract helpers rather than exceeding 350L. **No client/product name, internal host, route, or absolute user path may appear in any file, fixture, or commit message** (verify with `diagnose.py leak-scan --all-files`).

## Milestone 1: Auditor Precision, Debug-Retro Gate, Commit-Hint Cleanup & Milestone-Size Warning (F1, F2, F4, F5, F7, D4)

*Active Execution Target.*

- [x] **system-diagnostics/scripts/retro_commit_check.py**: require workspace/repo path or touched-file intersection before attributing commits by timestamp window so commits from another repository are never misattributed (extract a small helper if approaching 350L).
- [x] **system-diagnostics/scripts/transcript_proposals.py**: add `retrospective\s+logged|next\s+step` to `_INLINE_SKIP_RE` so status/handoff bullets do not leak into `PROPOSALS`.
- [x] **system-diagnostics/scripts/transcript_checks.py**: exempt `git grep` exit-1 with empty output (zero-match semantics) from `cmd_fail` classification.
- [x] **frontier-architect/scripts/plan_commit_resolve.py**, **frontier-architect/scripts/plan_commit_hint.py**, and **app-debugger/SKILL.md**: replace `slug.replace("_plan", "")` with `slug.removesuffix("_plan")` at `plan_commit_resolve.py:40`, deduplicate repeated path tokens in generated commit subjects, and emit a `debug-retro` closeout warning when `commit-hint` runs for a debug session without a recent `debug-retro` entry (also reinforce closeout in `app-debugger/SKILL.md`).
- [x] **frontier-architect/scripts/plan_cli_helpers.py** (and **frontier-architect/scripts/plan_engine.py** if needed, keeping `<350L`): emit a non-blocking milestone-size warning during `plan_engine.py init` when a single milestone targets more than 3 unrelated top-level modules/subsystems.
- [x] **system-diagnostics/tests/test_retro_commit_check.py**, **system-diagnostics/tests/test_transcript_proposals.py**, **system-diagnostics/tests/test_transcript_auditor.py**, and **frontier-architect/tests/test_retro_12sess_guards.py** (keeping `frontier-architect/tests/test_plan_engine_fixes.py` at `<350L`): add neutral unit tests covering cross-repo commit guard, `Retrospective logged`/`Next Step` proposal filtering, `git grep` exit-1 non-FP, `.removesuffix("_plan")` + subject token dedup, `commit-hint` debug-retro warning, and `init` milestone-size warning; log `plan_engine.py retro-history corrective --root .` entries and verify `diagnose.py leak-scan --all-files` clean.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_retro_commit_check.py system-diagnostics/tests/test_transcript_proposals.py system-diagnostics/tests/test_transcript_auditor.py frontier-architect/tests/test_plan_engine_fixes.py frontier-architect/tests/test_retro_12sess_guards.py`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Commit in Repo A during Repo B session | Timestamp-overlapping commit in `skills/` while session only touched an external repo | Skipped by `retro_commit_check.py`; zero `verification-unrecorded` FP | `test_retro_commit_check.py` |
| Status/handoff bullets in chat | `**Retrospective logged**: ...` or `**Next Step**: ...` bullet | Filtered out of `PROPOSALS` output | `test_transcript_proposals.py` |
| Zero-match `git grep` command | `git grep -n "<pattern>"` exits `1` with empty output | Not counted as `cmd_fail` | `test_transcript_auditor.py` |
| Slug with mid-string `_plan` & duplicate dir tokens | `my_plan_v2_plan` resolution or two `apps/` files in subject | Normalized via `.removesuffix("_plan")`; subject emits `apps/` once | `test_plan_engine_fixes.py` |
| `commit-hint` after debug work without `debug-retro` | Debug session invokes `diagnose.py commit-hint` with no recent `debug-retro` | Prints actionable `debug-retro` closeout reminder | `test_plan_engine_fixes.py` |
| Over-packed milestone on `plan_engine.py init` | Single milestone targeting `>3` unrelated top-level modules | Emits non-blocking split warning during `init` | `test_plan_engine_fixes.py` |
