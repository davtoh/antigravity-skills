# Implementation Plan: Retro v3 SSOT Hygiene, Direct PR/CLI Exposer, Tier 1 `arch_graph.py` & Continuous Retro History

> **Source**: [learning_proposal_retro_dec01_v3.md](C:/Users/User/.gemini/antigravity/brain/14155c1b-1fd9-4af4-8660-09edd38a5923/learning_proposal_retro_dec01_v3.md) + user decisions (`A1`–`A5`).
> **Scope**: `system-diagnostics/` and `frontier-architect/` inside `C:\Users\User\.gemini\config\skills`.

## Scenario Combinations Matrix

| Scenario | Preconditions | Expected Behavior | Verifier |
|---|---|---|---|
| `diagnose.py traces show [--id TRC-NNN]` | `.diagnostics/trace_catalog.json` exists or empty | Lists catalog or filters to matching `TRC-NNN` (`exit 1` if missing ID) | `system-diagnostics/tests/` |
| Default `plan_engine.py status` with `0/0` legacy plans | `.frontier/plans/` has stale `0/0` `in_progress` + active `M>0` plan | Skips `0/0` plans and selects active plan with `total_milestones > 0` | `frontier-architect/tests/test_plan_engine.py` |
| `plan_engine.py digest --all --write-scaffold` | Completed plans have unresolved `/learn` candidates | Surfaces unresolved candidates in `.frontier/LEARN_QUEUE.md` | `frontier-architect/tests/test_plan_engine.py` |
| `diagnose.py changelog pr-description --branch <ref> --copy` | Git repo with base + target ref | Generates PR markdown for `<ref>` and copies to clipboard | `system-diagnostics/tests/` |
| `diagnose.py expose [--install-git-alias]` | User requests direct CLI / PATH shims | Installs user PATH wrappers (`diagnose`, `pr-desc`, etc.) idempotently | `system-diagnostics/tests/` |
| `diagnose.py arch-map --symbol <name> / --dependents <file>` | Python/JS workspace | Returns exact `file:line`, signature, callers, reverse dependents `< 0.5s` | `system-diagnostics/tests/` |
| `plan_engine.py retro-history record/show/trend` | Retrospective runs across sessions | Appends `.frontier/retro_history.jsonl` and flags `>= 2` recurring defects | `frontier-architect/tests/` |

## Milestone 1: P4 SSOT Tooling & State-Drift Fixes *(Active)*
- [x] **system-diagnostics/scripts/trace_cli.py**: Accept `show` as an alias for `list` (with optional `--id` filtering to a single `TRC-NNN` issue) and add unit tests in `system-diagnostics/tests/`.
- [x] **frontier-architect/scripts/plan_state.py**: Update `resolve_plan_path()` (delegating helper logic to `plan_reconcile.py` so `plan_state.py` stays `< 350 L`) so default `plan_engine.py status` skips `0/0` legacy plans and prefers active plans with `total_milestones > 0`.
- [x] **frontier-architect/scripts/plan_digest.py**: Fix workspace `LEARN_QUEUE.md` candidate aggregation so unresolved `/learn` candidates from completed plans' `LEARNING_SCAFFOLD.md` / retro logs surface instead of printing `- none`.
- [x] **frontier-architect/tests/test_plan_engine.py**: Add regression tests covering default `status` skipping `0/0` legacy plans and `LEARN_QUEUE.md` candidate rollup across completed plans.
- [x] **Workspace State Cleanup**: Run `plan_engine.py reconcile --apply` and `plan_engine.py digest --all --write-scaffold` on `skills/` and `intelligent_tracker/` so stale `0/0` plans are archived and `LEARN_QUEUE.md` refreshes.

## Milestone 2: P2 Direct-CLI Ergonomics & PATH Exposer *(Deferred to Next Turn / Milestone)*
- [ ] **system-diagnostics/scripts/pr_description.py & changelog_manager.py**: Add `--branch`/`--head` (target ref, default `HEAD`) and `--copy` (OS-agnostic clipboard copy) flags.
- [ ] **system-diagnostics/scripts/expose_cli.py**: Add `diagnose.py expose` command to inspect/install user-PATH shims (`diagnose`, `pr-desc`, `mini-ci`, `plan-status`, `arch-map`, `transcript-audit`) and optional `git pr-desc` alias safely without mutating repo files.
- [ ] **system-diagnostics/tests/**: Add unit tests for `pr_description` `--branch`/`--copy` and `expose_cli` shim generation in a temporary directory.
- [ ] **frontier-architect/SKILL.md & references/cli-cheatsheet.md**: Document `diagnose.py expose` and direct `pr-desc` invocation, instructing agents to offer PATH setup when users ask for `pr-description`.

## Milestone 3: P3 Tier 1 Native `arch_graph.py` Inside `system-diagnostics` *(Deferred to Next Turn / Milestone)*
- [ ] **system-diagnostics/scripts/arch_graph.py**: Build zero-dependency code graph (Python `ast` + lightweight JS/TS import/export/function/class scanner) cached in `.diagnostics/code_graph.json` with mtime incremental refresh.
- [ ] **system-diagnostics/scripts/arch_mapper.py & diagnose.py**: Wire `--symbol <name>` (exact `file:line`, signature, direct callers) and `--dependents <file>` (reverse imports) while keeping all scripts `< 350 L`.
- [ ] **system-diagnostics/tests/**: Add unit tests for Python + JS symbol lookup, caller edges, reverse dependents, and incremental cache refresh.
- [ ] **skills/AGENTS.md**: Document `--symbol` and `--dependents` quick-lookup commands so `research` subagents and planners use them before guessing paths/signatures.

## Milestone 4: A5 Continuous Retrospective History & Recipe Evolution *(Deferred to Next Turn / Milestone)*
- [ ] **frontier-architect/scripts/retro_history.py**: Implement append-only `.frontier/retro_history.jsonl` ledger (`record`, `show`, `trend`) tracking retro baseline CIDs, metrics, proposed vs landed fixes, and `>= 2` recurrence escalation.
- [ ] **frontier-architect/scripts/plan_engine.py & plan_cli_helpers.py**: Register `retro-history` CLI command (keeping `plan_engine.py` `< 350 L`).
- [ ] **frontier-architect/references/retrospective-recipe.md, retrospective-gemini.md & retrospective-claude.md**: Require reading `retro-history trend` at start of every retrospective, recording outcomes at end, and proposing recipe/prompt refinements when a defect recurs `>= 2` times.
- [ ] **Seed Continuous History**: Seed Dec 01 v1/v2/v3 retrospective entries into `skills/.frontier/retro_history.jsonl` (or verify CLI recording).
- [ ] **frontier-architect/tests/**: Add unit tests for `retro_history` recording, trend aggregation, and recurrence escalation.
