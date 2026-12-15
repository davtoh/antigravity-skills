# Learning Proposal: `plan status` routing, cross-repo milestones, commit-hint quality (2026-12-03)

Source: one Claude session on `feature/skill-normalizations-strengthening-3` (portfolio status, `continue` of two plans). Findings come from what happened in the session, not from `transcript-audit`; the raw session log was not read. **No skill, rule or repo file has been edited; this is a proposal only.**

## 1. Chronology

1. `/frontier-architect plan status` printed only one plan (the first in the ledger). The user wanted the whole portfolio.
2. After a hint, `plan_engine.py plan-status --root .` printed the full portfolio (35 plans, 4 with drift).
3. `/frontier-architect continue diagnostics_trace_and_brief_hardening_plan` offered Milestone 2. The user rejected the clarification step because the work belongs to a project that is not in this repo.
4. `/frontier-architect continue formalized_spike_lifecycle_plan` completed Milestone 1 (`spike_engine.py`, 7 tests, audit and scan clean). `advance` printed a garbled Suggested Commit.

## 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | `plan status` with no slug shows one plan; user meant all plans | skill-doc / UX gap | **Verified**: first output listed a single plan; `status` takes an optional slug, `plan-status` is a different subcommand | A: SKILL.md Phase 0 and `cli-cheatsheet.md` route the phrase "plan status" (no slug) to `plan-status`. B: `cmd_status` with no slug and more than 1 discovered plan prints one hint line: `N plans in workspace; run plan-status for the portfolio` |
| 2 | `continue` offered a milestone whose target project is not in this repo | tooling gap + agent miss | **Verified**: `diagnostics_trace_and_brief_hardening_plan` M2 `next` output listed Windows camera and `dashboard/...` work; the user stopped it. Plan text has no target-repo field | A: plan header field `Target repo:` honored by `next`, which warns when none of a milestone's `Target Files` exist in the workspace. B: `plan-doctor` flags the same drift. C: the agent should check that target paths exist before asking scope questions |
| 3 | Milestone "tasks" that are scope notes, not tasks | parser gap | **Verified**: `next` listed `**Scope**:` and a "was split into its own plan" note as unchecked tasks; `plan-status` reported `uncheckboxed_bullets:2` | Parser or doctor should warn when a milestone mixes checkbox tasks with prose bullets; plan template should keep scope notes outside the checkbox list |
| 4 | Milestone marked "Deferred to Next Turn" yet it was the active next milestone | plan-text drift | **Verified**: `status` showed `[▶] ... *(Deferred to Next Turn / Milestone)*` | `advance` should rewrite the label to `*(Active)*` when it moves the pointer; `plan-doctor` should flag the mismatch |
| 5 | `advance` Suggested Commit is garbled and not in the AGENTS.md section 5 format | tooling bug | **Verified**: printed `core spike_enginepy frontierspikes ledger` for the title "Core `spike_engine.py` & `.frontier/spikes/` Ledger", on one line with no `Plan:`, `Milestone Status:` or `Verification:` trailers | Build the subject from the milestone title with punctuation replaced by spaces (not deleted); emit the structured block from AGENTS.md section 5. Exact producing line **UNVERIFIED** (likely `plan_cli_helpers.py` or `commit_hint.py`) |
| 6 | 6 unregistered plans (`unknown`) and 1 stale ledger entry never reconciled | housekeeping | **Verified**: `plan-status` output; `reconcile` / `plan-doctor` not run | Run `plan_engine.py reconcile` (dry run) and review before `plan-doctor --fix`. Not done this session |

## 3. Learning scaffold audit

- `LEARN_QUEUE.md` was not regenerated this session (`digest` not run); it still reports 33 plans while `plan-status` reports 35.
- `/learn` candidates: findings 1, 2 and 5 are skill-level; the rest are tooling.

## 4. Plan granularity

- `formalized_spike_lifecycle_plan` (3 milestones, 1-phase-per-turn) fit well; Milestone 1 closed in one turn.
- `diagnostics_trace_and_brief_hardening_plan` Milestone 2 was under-specified for execution (no spec for what a "rule or probe" checks) and belongs to another repo; recommend moving it to that repo's plan.

## 5. Decisions for the user (one at a time)

1. Apply fix 1 (routing hint) as doc-only, or doc plus the `cmd_status` hint?
2. Add `Target repo:` support (fix 2), or keep it as agent-side discipline only?
3. Fix the commit-hint generator (fix 5) now, as an in-flight tool elevation in `system-diagnostics/scripts/` with tests?
4. Run `reconcile` (dry run) for finding 6?
5. Any additional observations or corrections before we proceed?

After decisions are applied, record outcomes with `plan_engine.py retro-history record` (not yet recorded).

## 6. Applied (2026-12-03, user decisions)

| # | Decision | Outcome |
| :-- | :-- | :-- |
| 1 | Docs + hint in code; plural synonyms without collisions | `status` with no slug prints a portfolio hint when >1 plan exists (`plan_drift.portfolio_hint`); `plan-status` gained aliases `plans` and `portfolio` (no collision with the existing 15 subcommands, test-covered); SKILL.md and cli-cheatsheet state singular (slug) vs plural (none/`plans`/`portfolio`). `projects status` is documented as a phrase only, not a CLI alias, because "project" also means a product repo in this workspace |
| 2-4 | Warn in `next` + `plan-doctor` | New `plan_drift.py`: TARGET REPO WARNING (any target path whose top-level folder is absent; dot-folders skipped), PLAN FORMAT WARNING (prose bullets in a task list), PLAN LABEL WARNING (next milestone still "Deferred"). Warn-only; no `Target repo:` header, no auto-fix |
| 5 | Fix commit hint now | New `plan_commit_hint.py`: punctuation becomes spaces (`core spike_engine.py .frontier/spikes ledger`), plus AGENTS.md section 5 trailers under the hint; Verification stays a placeholder the agent must fill |
| 6 | Reconcile dry run only | `reconcile`: 8 issues (6 `legacy_no_milestones`, 2 `uncheckboxed_bullets`). Nothing applied. The "stale ledger" is `debug_observation_connector_adoption_plan` (ledger without plan file), which `reconcile` does not list but `plan-doctor --fix stale-ledger` would close |

Known limits: the label warning flags every plan whose next milestone was never relabeled `Active` (e.g. `formalized_spike_lifecycle_plan` M2), so it will fire until `advance` rewrites labels (not built). `retro-history record` not yet run (needs the conversation id).
