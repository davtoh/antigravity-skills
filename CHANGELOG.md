# Changelog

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

## [2026-12-19] docs: Sync Milestone 2 docs, cross-references, expose safety wording, and ARCHITECTURE.md
- **Type**: docs
- **Files** (8):
  - `ARCHITECTURE.md`
  - `frontier-architect/references/audit-recipe.md`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/references/retrospective-recipe.md`
  - `system-diagnostics/SKILL.md`
  - `system-diagnostics/evals/evals.json`
  - `system-diagnostics/references/cli-reference.md`
  - `system-diagnostics/scripts/expose_cli.py`

## [2026-12-19] refactor: Regress-Audit Backlog M3: Test Class Splits, Eval Parity & Doc Sync
- **Type**: refactor
- **Summary**: Split 6 over-budget TestCase classes to <=12 methods, added 5 evals covering ci/runs/leak-scan/observations/plan-doctor/reconcile/linked observation store with explicit skill eval rules, and synced AGENTS.md, ARCHITECTURE.md, SKILL.md, cli-reference.md, leak-scrub-recipe.md, observations.md, cli-cheatsheet.md, and regress-audit-recipe.md.
- **Files** (18):
  - `AGENTS.md`
  - `ARCHITECTURE.md`
  - `frontier-architect/evals/evals.json`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/references/regress-audit-recipe.md`
  - `frontier-architect/tests/test_plan_checks.py`
  - `frontier-architect/tests/test_plan_engine_obs_gate.py`
  - `frontier-architect/tests/test_plan_ledger_export.py`
  - ... (+10 more)
- **Verification**: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast

## [2026-12-15] feat: Share results across machines and make retros check commits
- **Type**: feat
- **Summary**: Short honest commit hints, retros that record what went wrong, tracked proposal archive, slim merged ledger, and a commit check plus zsh variable guard.
- **Files** (4):
  - `system-diagnostics/scripts/retro_commit_check.py`
  - `.claude/hooks/block_piped_verifiers.py`
  - `frontier-architect/references/retrospective-recipe.md`
  - `frontier-architect/scripts/plan_shared_results.py`
- **Verification**: diagnose.py ci --root . --fast

## [2026-12-14] feat: [M3/3] server-side fallbacks (tier 3 fetch, tier 4 CDP capture) and docs; live check partial
- **Type**: feat
- **Summary**: Tier 3 sidecar fetch_url with SSRF guards, tier 4 observations capture via CDP, tests and docs. Live check on the host app partial: tier 4 verified, tier 3, video and course-image tier UNVERIFIED; HUD follow-ups in obs_hud_capture_followups_backlog.
- **Files** (8):
  - `system-diagnostics/scripts/observation_fetch.py`
  - `system-diagnostics/scripts/observation_cdp_capture.py`
  - `system-diagnostics/scripts/observation_cli_capture.py`
  - `system-diagnostics/scripts/observation_screenshots.py`
  - `system-diagnostics/scripts/observation_cli.py`
  - `system-diagnostics/tests/test_observation_fetch.py`
  - `system-diagnostics/tests/test_observation_cdp_capture.py`
  - `system-diagnostics/references/observations.md`
- **Verification**: python -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"

## [2026-12-08] refactor: Persist HUD drawer and composer drafts across reloads
- **Type**: refactor
- **Files** (6):
  - `.TODO/debug_hud_session6_backlog.md`
  - `system-diagnostics/assets/hud_core.js`
  - `system-diagnostics/assets/hud_drawer.js`
  - `system-diagnostics/assets/hud_followup.js`
  - `system-diagnostics/tests/fixtures/hud/ux_session6_drafts_driver.js`
  - `system-diagnostics/tests/test_observation_hud_session6.py`

## [2026-12-02] fix: Harden transcript auditor, Claude bg_launch detection, and batch obs show
- **Type**: fix
- **Summary**: Included write_file and normalized Windows paths in parallel_same_file_edits, tracked all subagent types in schedule_while_subagent, derived Claude bg_launch from tool_use run_in_background, and aligned observation_cli _show batch error handling with _transition.
- **Files** (3):
  - `system-diagnostics/scripts/transcript_auditor.py`
  - `system-diagnostics/scripts/transcript_claude.py`
  - `system-diagnostics/scripts/observation_cli.py`
- **Verification**: 560 system-diagnostics tests, 47 app-debugger tests, frontier-architect tests PASS; diagnose.py audit & scan PASS

## [2026-11-28] feat: HUD Confirmation UX, Provenance Display & Plan-Engine Closure Gate
- **Type**: feat
- **Summary**: Add confirmed/resolved filters, resolution provenance badges, and one-click Confirm/Reopen actions in HUD drawer; warn on unresolved active OBS-NNN IDs during plan_engine.py advance.
- **Files** (10):
  - `.TODO/observation_confirmation_provenance_and_plan_gate_plan.md`
  - `frontier-architect/references/cli-cheatsheet.md`
  - `frontier-architect/scripts/plan_cli_helpers.py`
  - `frontier-architect/scripts/plan_engine.py`
  - `frontier-architect/tests/test_plan_engine_fixes.py`
  - `system-diagnostics/assets/hud_drawer.js`
  - `system-diagnostics/assets/hud_drawer_render.js`
  - `system-diagnostics/references/observations.md`
  - ... (+2 more)
- **Verification**: python -m unittest discover -s system-diagnostics/tests -p test_observation*.py; python -m unittest discover -s frontier-architect/tests -p test_*.py

## [2026-11-27] feat: Observation HUD v1.1 UX Fixes (U1-U7)
- **Type**: feat
- **Summary**: Added composer edit mode, drawer draft preservation, multi-element picks without kind overwrite, clickable related_ids linker, Dismissed filter with Reopen/Undo, live counts, and 2-step delete confirmation.
- **Files** (8):
  - `.TODO/observation_hud_ux_v1_1_plan.md`
  - `system-diagnostics/assets/hud_core.js`
  - `system-diagnostics/assets/hud_drawer.js`
  - `system-diagnostics/assets/hud_drawer_render.js`
  - `system-diagnostics/assets/hud_picker.js`
  - `system-diagnostics/scripts/observation_assets.py`
  - `system-diagnostics/tests/fixtures/hud/ux_driver.js`
  - `system-diagnostics/tests/test_observation_hud.py`
- **Verification**: python -m unittest discover -s skills/system-diagnostics/tests -p test_*.py
