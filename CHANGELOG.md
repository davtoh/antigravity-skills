# Changelog

## [2026-12-26] fix: Fix regress-audit doc, schema, and Windows py.sh launcher mismatches (D1-D7)
- **Type**: fix
- **Summary**: Completed both milestones (162ab8b, 47132eb), synced 3 stale local tool gaps, and verified the full suite (2654 passed, 0 failed, 38 skipped).
- **Files** (2):
  - `.TODO/regress_audit_tools_and_planning8_followup_backlog.md`
  - `.TODO/ledger/regress_audit_tools_and_planning8_followup_backlog.json`
- **Verification**: diagnose.py ci --root . --fast

## [2026-12-24] fix: Finish the tools-and-planning-8 regress-audit backlog
- **Type**: fix
- **Summary**: verify records flaky test files by name, observation import and export refuse a damaged catalog (exit 2, file untouched), and the docs say that advance refuses after a failed verify
- **Files** (6):
  - `frontier-architect/scripts/plan_verify.py`
  - `frontier-architect/scripts/plan_milestone_verify.py`
  - `system-diagnostics/scripts/observation_store.py`
  - `system-diagnostics/scripts/observation_cli_transfer.py`
  - `frontier-architect/references/phase-protocols.md`
  - `system-diagnostics/references/cli-reference.md`
- **Verification**: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast

## [2026-12-24] feat: Finish the 9-session retrospective tooling backlog
- **Type**: feat
- **Summary**: Whole commit subjects, learning records that stay true, push_status.py --explain for a failed GitHub run that a later commit fixes, and one backlog item for doc-only edits
- **Files** (6):
  - `system-diagnostics/scripts/push_status.py`
  - `frontier-architect/scripts/plan_checks.py`
  - `frontier-architect/references/phase-protocols.md`
  - `frontier-architect/references/regress-audit-recipe.md`
  - `frontier-architect/references/retrospective-recipe.md`
  - `system-diagnostics/references/cli-reference.md`
- **Verification**: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast

## [2026-12-24] refactor: Finish tools-and-planning-6 regress-audit backlog
- **Type**: refactor
- **Files** (3):
  - `.TODO/ledger/regress_audit_tools_and_planning6_backlog.json`
  - `.TODO/regress_audit_tools_and_planning6_backlog.md`
  - `system-diagnostics/tests/test_regress_audit_runs.py`

## [2026-12-22] feat: Plan layout and marking: one milestone per backlog item, status from checkboxes, init lint and Approval box
- **Type**: feat
- **Summary**: init --backlog makes one milestone per item, plan status comes from checkboxes and reports ledger_lag, init lints plans, and advance refuses an unticked Approval box
- **Files** (9):
  - `.TODO/learning_proposal_retro_30sess_1222.md`
  - `.TODO/ledger/plan_layout_and_marking_plan.json`
  - `.TODO/plan_layout_and_marking_plan.md`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/references/phase-protocols.md`
  - `frontier-architect/references/plan-contracts.md`
  - `frontier-architect/references/retrospective-recipe.md`
  - `system-diagnostics/references/cli-reference.md`
  - ... (+1 more)
- **Verification**: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast

## [2026-12-22] fix: Make regress-audit name failing tests and match the docs to the commit contract
- **Type**: fix
- **Summary**: The new-tab test ignores Chrome extension targets, regress-audit reports failing test names and can pass on this repo, changelog add points at commit-hint, and the docs state the real behaviour of commit-hint, advance, the launchers and config_dir.
- **Files** (23):
  - `.TODO/regress_audit_tools_and_planning5_backlog.md`
  - `AGENTS.md`
  - `ARCHITECTURE.md`
  - `app-debugger/SKILL.md`
  - `app-debugger/references/environment-and-reporting.md`
  - `frontier-architect/evals/evals.json`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/references/phase-protocols.md`
  - ... (+15 more)
- **Verification**: diagnose.py ci --root . --fast

## [2026-12-21] fix: Harden retro auditor precision, debug-retro commit-hint gate, and init milestone-size warning
- **Type**: fix
- **Summary**: Guarded cross-repo commit attribution via retro_commit_scope, filtered status/handoff proposal noise, exempted empty git grep exit-1 across Antigravity and Claude auditors, fixed mid-string _plan resolution and subject path dedup, added commit-hint debug-retro closeout warning, and added non-blocking >3-module milestone-size warning on init.
- **Files** (19):
  - `.TODO/ledger/_global.json`
  - `.TODO/retro_12sess_1220_tooling_backlog.md`
  - `ARCHITECTURE.md`
  - `app-debugger/SKILL.md`
  - `frontier-architect/scripts/plan_cli_helpers.py`
  - `frontier-architect/scripts/plan_commit_hint.py`
  - `frontier-architect/scripts/plan_commit_resolve.py`
  - `frontier-architect/tests/test_retro_12sess_guards.py`
  - ... (+11 more)
- **Verification**: plan_engine.py verify retro_12sess_1220_tooling_backlog; diagnose.py ci --root . --fast (OK)

## [2026-12-20] feat: Add multi-repo handoff summary and retrospective gate for compile-pending
- **Type**: feat
- **Summary**: Added --repos multi-repo handoff summary mode, Part 5 retrospective cross-machine handoff gate, Eval 37 parity coverage, and trimmed SKILL.md under token baseline.
- **Files** (11):
  - `.TODO/ledger/standalone_pending_handoff_compiler_plan.json`
  - `.TODO/standalone_pending_handoff_compiler_plan.md`
  - `ARCHITECTURE.md`
  - `frontier-architect/SKILL.md`
  - `frontier-architect/evals/evals.json`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/references/retrospective-recipe.md`
  - `frontier-architect/scripts/plan_cli_retro.py`
  - ... (+3 more)
- **Verification**: diagnose.py ci --root . --checks (7/7 OK); targeted suites OK (full ci --fast exited 124 at 900s in step 11/11)

## [2026-12-20] feat: Retro tooling backlog: vendor install, scanner precision, and queue hygiene
- **Type**: feat
- **Summary**: Added --vendor connector install with external-first fallback, extracted clock_domain_rules.py, exempted template test exec(), refined LEARN_QUEUE dedup, updated plan_checks timing estimate, and resolved TRC-001.
- **Files** (18):
  - `.TODO/ledger/_global.json`
  - `.TODO/ledger/retro_16sess_1220_tooling_backlog.json`
  - `.TODO/retro_16sess_1220_tooling_backlog.md`
  - `ARCHITECTURE.md`
  - `frontier-architect/references/retrospective-recipe.md`
  - `frontier-architect/scripts/plan_checks.py`
  - `frontier-architect/scripts/plan_proposals.py`
  - `frontier-architect/tests/test_plan_queue_dedup.py`
  - ... (+10 more)
- **Verification**: diagnose.py ci --root . --fast (exit 0)

## [2026-12-20] feat: Add Django connector adapter, 8 MiB screenshot cap, and observations install UX
- **Type**: feat
- **Summary**: Added first-class Django observation adapter (@csrf_exempt, loopback-gated reads, no trailing slash), route-aware 8 MiB (+1) screenshot body cap, guided diagnose.py observations install with framework auto-detection, and synced contract/workflow docs.
- **Files** (3):
  - `system-diagnostics/SKILL.md`
  - `system-diagnostics/references/observation-connector-contract.md`
  - `system-diagnostics/references/observations.md`
- **Verification**: python -m unittest discover -s system-diagnostics/tests -p test_*.py (1348 ok, 3 skipped)

## [2026-12-20] feat: Complete retro_18sess_dec08_dec19_tooling_backlog tooling and recipe hardening
- **Type**: feat
- **Summary**: Scoped retro_commit_check, expanded transcript_checks, synced workspace CID and LEARN_QUEUE parity, added Symbol Lookup Gate, >=20-step debug-retro closeout, 1-milestone-per-session rule, 7 retro-history correctives, and Eval 38 rule mappings.
- **Files** (6):
  - `.TODO/ledger/_global.json`
  - `.TODO/retro_18sess_dec08_dec19_tooling_backlog.md`
  - `app-debugger/SKILL.md`
  - `frontier-architect/references/audit-recipe.md`
  - `frontier-architect/references/phase-protocols.md`
  - `system-diagnostics/tests/test_skill_evals.py`
- **Verification**: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast

## [2026-12-19] feat: Add HUD Perf Monitor and stdlib diagnose.py perf profiler
- **Type**: feat
- **Summary**: Added opt-in hud_perf.js Perf Monitor with zero-overhead teardown, stdlib perf_profiler.py and diagnose.py perf CLI (sample-stacks, db-audit), observations attach-perf and perf_snapshot validation with safe optional merge on import, docs, eval #38, and unit tests.
- **Files** (20):
  - `.TODO/debug_hud_perf_inspector_and_reopen_lifecycle_plan.md`
  - `.TODO/ledger/debug_hud_perf_inspector_and_reopen_lifecycle_plan.json`
  - `ARCHITECTURE.md`
  - `system-diagnostics/assets/hud_core.js`
  - `system-diagnostics/assets/hud_drawer_actions.js`
  - `system-diagnostics/assets/hud_drawer_render.js`
  - `system-diagnostics/assets/hud_perf.js`
  - `system-diagnostics/evals/evals.json`
  - ... (+12 more)
- **Verification**: python -m unittest discover -s system-diagnostics/tests -p test_*.py (1331 ok, 3 skipped)
