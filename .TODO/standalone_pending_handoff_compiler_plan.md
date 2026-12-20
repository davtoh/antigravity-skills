# Standalone Pending-Work Compiler & Cross-Machine Handoff Plan (2026-12-20)

Context: `.frontier/` (`LEARN_QUEUE.md`, `retro_history.jsonl`, `LEARNING_SCAFFOLD.md`) and `.diagnostics/` (`TRC-*`, `DEFECT-*`) are gitignored across repos, so pending lessons, traces, scan defects, missing retros, and plan drift are lost when switching machines or starting a fresh session in another repo. This plan adds a standalone `plan_engine.py compile-pending` command and multi-repo handoff gate so any session in any repo can compile all local pending work into a Git-tracked `.TODO/*.md` plan in one command.

Rules: one milestone = one commit = one `plan_engine.py advance`. Keep every script under 350 lines (split before growing `frontier-architect/scripts/plan_engine.py`) and every function under 40 lines. **No client/product name, internal host, route, or absolute user path may appear in any file, fixture, or commit message** (verify with `diagnose.py leak-scan --all-files`).

## Milestone 1: Standalone Pending-Work Compiler CLI

*Active Execution Target.*

- [x] **frontier-architect/scripts/plan_pending_compiler.py**: create a focused stdlib module (< 280L, functions <= 40L) that collects pending local state for `--root <repo>` — unresolved `.frontier/LEARN_QUEUE.md` candidates, unadopted proposals, active `.diagnostics/trace_catalog.json` (`TRC-*`), active `.diagnostics/defect_catalog.json` (`DEFECT-*`), `plan_engine.py reconcile` drift items, missing retrospective integrity warnings, and unpushed commit count — and renders a portable Git-tracked `.TODO/<slug>.md` backlog plan (dry-run by default; supports `--write`, `--init`, `--slug`, `--exclude-defect <ID...>`, and `--json`).
- [x] **frontier-architect/scripts/plan_engine.py** and **frontier-architect/scripts/plan_cli_retro.py**: register `compile-pending` subcommand delegating to `plan_pending_compiler` (keep every file < 350L).
- [x] **frontier-architect/tests/test_plan_pending_compiler.py**: add unit tests with neutral synthetic repos covering dry-run preview, `--write --init` portable plan creation, `--exclude-defect` filtering, empty/clean repo no-op, and zero absolute-path / `file:///` leakage.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests frontier-architect/tests/test_plan_pending_compiler.py`

## Milestone 2: Multi-Repo Handoff Summary, Recipe Gate & Documentation Sync

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/scripts/plan_pending_compiler.py**: add `--repos <path...>` multi-repo handoff summary mode reporting per-repo unpushed commits, gitignored pending counts, and one-command `compile-pending --write --init` invocations.
- [x] **frontier-architect/references/retrospective-recipe.md**, **frontier-architect/references/cli-cheatsheet.md**, and **frontier-architect/SKILL.md**: add a Part 5 Cross-Machine & Multi-Repo Handoff step so retrospectives touching external repos automatically offer `plan_engine.py compile-pending --root <repo> --write --init` before switching machines.
- [x] **frontier-architect/tests/test_plan_pending_compiler.py**: add multi-repo summary tests, verify `diagnose.py leak-scan --all-files` clean, and run full `diagnose.py ci --root . --fast`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Dry-run preview | `plan_engine.py compile-pending --root <repo>` | Prints compiled pending summary and proposed `.TODO/` plan without writing files | `test_plan_pending_compiler.py` |
| Standalone compilation | `compile-pending --root <repo> --write --init --slug <slug>` | Writes portable Git-tracked `.TODO/<slug>.md` and registers it with `plan_engine.py init` | `test_plan_pending_compiler.py` |
| Upstream FP filtering | `compile-pending --exclude-defect DEFECT-001` | Excludes upstream tooling FP from active checkboxes while noting upstream ownership | `test_plan_pending_compiler.py` |
| Clean repo no-op | Repo with 0 pending lessons, traces, defects, or drift | Reports clean state and does not emit an empty backlog file | `test_plan_pending_compiler.py` |
| Multi-repo handoff summary | `compile-pending --repos <repoA> <repoB>` | Lists per-repo unpushed commits, pending counts, and ready-to-run compile commands | `test_plan_pending_compiler.py` |
