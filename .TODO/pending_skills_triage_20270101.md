# Pending Skills Triage Backlog (2027-01-01)

Slug: `pending_skills_triage_20270101` | Source: `plan_engine.py compile-pending --root .` (68 items: 16 actionable + 52 hygiene).
Compiled from gitignored `.frontier/` state and triaged into cohesive milestones so historical warnings do not obscure real work.

## Milestone 1: Fold & Deduplicate `LEARN_QUEUE.md` `AGENTS.md` Candidates (12 items)

Review each queued project `/learn` candidate below, merge duplicates, drop anything already covered or stale, and fold durable rules into `AGENTS.md` (keeping well under the 24,000-byte cap).

- [ ] **AGENTS.md**: When modifying `py.cmd` on Windows, never invoke the script through `py.cmd` itself because `cmd.exe` reads batch files by byte offset.
- [ ] **AGENTS.md**: When exempting English complaint questions from `is_plain_question`, allow optional pronouns between `didn't` and the verb so `'Why didn't I get ...?'` is caught.
- [ ] **AGENTS.md**: When adding text to load-set reference docs, check `test_token_baseline.py` headroom first and trim redundant wording in the same edit.
- [ ] **AGENTS.md**: Merge duplicate `assets/hud_*.js` 300-line ceiling entries (`test_observation_hud.py`): include `test_observation_contract_doc.py` exact equality between `R.ROUTES` and `observation-connector-contract.md`, and clearing `sessionStorage` alongside `localStorage` for Chrome tests sharing a `file://` URL.
- [ ] **AGENTS.md**: When writing headless Chrome E2E tests with inline JS eval blocks, define `_PAGE_*_JS` constants at module scope so `_probe` stays under the 40L function budget.
- [ ] **AGENTS.md**: Shared `trace_redact` keeps write-time and render-time scrubbing consistent and non-mutating without inverting the `recorder->cli` dependency.
- [ ] **AGENTS.md**: When extending `retro_commit_check.attach` to multi-repo mode, only add the `repo` key when `len(targets) > 1` so single-repo JSON and Markdown outputs stay byte-identical.
- [ ] **AGENTS.md**: When deriving 0-task milestone completion from `child_plans` inside `_build_plan_state`, check persisted parent state before `bootstrap_plan` inside `_auto_sync_parent` so auto-sync still records `commit_sha`, `completed_at`, and retrospective rollup.
- [ ] **AGENTS.md**: When filtering self-echo prefixes in `transcript_proposals._is_boilerplate`, guard labeled echoes with a narrow regex on `_strip_label()` output instead of running the whole `_INLINE_SKIP_RE` so real proposals starting with words like `verified` or `options` are preserved.
- [ ] **AGENTS.md**: When extending `_is_audit_catch` for truncated background test runs, check the runner allowlist line matches `run_diagnose.py` and PowerShell variable aliases and guard `has_runner_crash` against expected missing-file or import strings in truncated test logs while keeping non-truncated crashes and `can't open file` as `cmd_fail`.
- [ ] **AGENTS.md**: Override `ArgumentParser.error()` in `plan_cli_helpers.py` matching `argument subcommand: invalid choice` so valid subcommand positional args are never intercepted and `plan_engine.py` stays under 350L.
- [ ] **Scaffold & Verify**: Refresh workspace scaffold via `plan_engine.py digest --all --write-scaffold` and verify `AGENTS.md` stays under 24,000 bytes with all contract checks green.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 2: Fix 4 Open Tooling & CI Flake Gaps (4 items)

Resolve each open tooling gap recorded in `.frontier/LEARN_QUEUE.md` and close it with `plan_engine.py retrospective --close-gap "<text>" --commit <sha>`.

- [ ] **tooling**: Fix `diagnose.py tests` run with explicit file paths so `system-diagnostics/tests` is added to `sys.path` for sibling imports (e.g., `test_observation_record_timing.py`).
- [ ] **tooling**: Fix `test_observation_hud_projects.py` `BROKEN->OLDER` debounce race under parallel CI load (12/12 standalone, occasional 1/12 failure in `ci --fast`).
- [ ] **tooling**: Split `TestRules` in `system-diagnostics/tests/test_retro_commit_check.py` to satisfy the `<= 12` methods class budget (currently pre-existing `class_budget_overrun`).
- [ ] **tooling**: Harden `frontier-architect/tests/test_plan_state_io.py` against transient Windows `PermissionError` on `O_CREAT|O_EXCL` lock file under parallel `ci --fast` load.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: Triage Historical Hygiene & Prevent Future Noise Pile-Up (52 items)

Address or classify the 52 historical hygiene items so `compile-pending` stays focused on actionable work.

- [ ] **debugging (1)**: Confirm or dismiss the unconfirmed debug retro: `PR 23 CI failed: hud_perf.js 315>300 lines and extension e2e reload test threw null.style`.
- [ ] **reconcile (9)**: Audit completed-plan `unreachable_sha` drift items (`debug_hud_picker_filter_sort_and_drag_plan`, `diagnostics_budget_and_auditor_hygiene_plan`, `diagnostics_trace_and_brief_hardening_plan`, `formalized_spike_lifecycle_plan`, `mini_ci_agnosticism_and_parity_plan`, `mini_ci_engine_plan`, `observation_confirmation_provenance_and_plan_gate_plan`, `pr11_edge_case_hardening_and_evals_plan`, `retro_v3_tooling_cli_graph_and_history_plan`) and either re-resolve/waive them or extend `plan-doctor` to handle squashed historical SHAs cleanly.
- [ ] **retro_integrity (42)**: Audit the 35 completed legacy plans missing retrospective entries and 7 milestones missing `--steps` (`obs_hud_any_page_backlog` M3–M6, `obs_hud_capture_followups_backlog` M5, `shared_results_and_adaptive_retro_plan` M3–M4); decide whether to backfill/archive or add a historical cutoff / `--include-historical` filter in `plan_pending_compiler.py` so completed legacy plans do not permanently inflate `compile-pending` counts.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py reconcile`
