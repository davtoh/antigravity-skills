# Learning Proposal: 5-session retrospective, Dec 3 (previous retro follow-through and PR #11 milestones 1 to 3)

Sources: `diagnose.py transcript-audit --vendor claude` (table, `--json`, `--list`) for the 5 session ids, `plan_engine.py retro-history trend`, `plan_engine.py plan-status`, `plan_engine.py status pr11_edge_case_hardening_and_evals_plan`, `.frontier/sessions.jsonl` (tail), `.frontier/LEARN_QUEUE.md`, `git log`. No session `.jsonl` was read. **No skill, rule or repo file has been edited; this is a proposal only.**

## 1. Chronology

| Start (UTC) | cid | Role (ledger = Verified) | Steps | Fails | Edits | Grade cap |
| :-- | :-- | :-- | --: | --: | --: | :-: |
| 12-03 16:47 | cf56a6f6 | previous retrospective: applied 4 decisions (4 `AskUserQuestion`), commit `2fd548e` | 53 | 1 | 16 | A |
| 12-03 19:31 | 3d2397d1 | PR #11 **M1** (ledger `advance` 19:41Z, commit `f3a8d66`) | 42 | 0 | 2 | A |
| 12-03 19:43 | 000c006a | PR #11 **M2** (ledger `advance` 19:54Z, commit `de96afa`) | 76 | 1 | 41 | B |
| 12-03 19:58 | 1ee8d798 | PR #11 **M3** implementation (commit `18e50f6` 20:05Z). No `advance` event (**UNVERIFIED** that it did the M3 edits; inferred from timing and 8 edits) | 32 | 0 | 8 | A |
| 12-03 20:05 | 2616c645 | PR #11 **M3** `advance` only (ledger 20:07Z, commit `e88647e`), commands only | 7 | 0 | 0 | A |

All 5 ran on `claude-sonnet-5-5`, 0 user corrections, 0 workflow redirects, 0 subagents, 0 parallel same-file edits, 0 piped-verifier notes (all **Verified**, audit). 000c006a read `observation_store.py` twice. Whether skill or rule files changed mid-stream per session was not diffed (**UNVERIFIED**).

## 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | Rule 11 echo missed again: 3d2397d1 and 2616c645 got a commit hint from a tool but never pasted `Suggested Commit` in the closing reply. This is the **second retro in a row** (last time 3 of 7) | agent mistake, recurring (`>= 2`) | **Verified**: audit `has_commit_hint=True`, `commit_hint_echoed=False` for both | Escalate to SSOT: `advance` and `commit-hint` print the block last under a "paste verbatim into the closing reply" line. Keep Rule 11 as is. No new hook (too heavy for a prose miss) |
| 2 | `LEARN_QUEUE.md` contradicts `plan-status`: queue shows `diagnostics_and_debugging_architecture_plan_refined` 3/5 in_progress and `frontier_architect_continue_implementation_plan` 1/3 in_progress, while `plan-status` shows 20/20 and 10/10 completed | tooling bug (two classifiers) | **Verified**: queue table vs `plan-status` output | Make `digest` reuse the `plan-status` classification; then re-run `digest --all --backfill --write-scaffold`. Whether `pr11_...` appears in the queue was not checked (**UNVERIFIED**) |
| 3 | Portfolio drift persists: 1 STALE (`debug_observation_connector_adoption_plan`, `ledger_without_plan_file`), 6 UNKNOWN (no milestones), 2 completed plans flagged (`uncheckboxed_bullets`, `header_completed_ledger_in_progress`). The last retro left the 6 as "dry run only" | tooling and hygiene gap, recurring | **Verified**: `plan-status` (37 plans, 3 with drift) | `plan_engine.py reconcile` dry run, then apply only the safe subset with `plan-doctor --fix` (it has `--undo`); archive or register the 6 legacy plans one at a time |
| 4 | Previous retro fixes held in the wild: M1 to M3 show `[✓]` without `*(Active)*`, M4 was relabelled `*(Active)*`, and the shas `[f3a8d66] [de96afa] [18e50f6]` resolved. Tags `stale-active-label`, `pending-commit-sha`, `piped-verifier` did **not** recur | confirmation | **Verified**: `status` output and audit notes. That the Rule 12 hook is what stopped piping is **UNVERIFIED** (no hook-deny log was read) | None. Record as resolved |
| 5 | 000c006a: 76 steps, 41 edits, 269,685 output tokens, cap B for one 8-task milestone, one no-op edit (`old_string == new_string`, `hud_followup.js`) and one repeated read | agent mistake, low impact | **Verified**: audit fail sample step 84 and `repeated_reads`. Why the cap is B (tokens vs fail) is **UNVERIFIED** | No rule. Within the 40 to 90 step band |
| 6 | cf56a6f6 `edit_fail` on `plan_parser.py` (`TASK_REGEX`, string not found after a prior edit) | agent mistake, low | **Verified**: failure sample step 60 | No rule. Retried in-session |
| 7 | `retro-history` had 1 record (4 tags, none recurring after this set). `empty-retro-history` is resolved | confirmation | **Verified**: `trend` output | Record this retro (decision 3) |
| 8 | Previous retro noted `diagnose.py ci --fast` exits 1 here because `yaml` is missing for `validate_skills.py` | tooling gap | **Not rechecked** (**UNVERIFIED** today) | Re-run `ci --fast` once at M4 sign-off; if still failing, make the validator skip with a clear message or document the dependency |

## 3. Learning scaffold audit

- `.frontier/LEARN_QUEUE.md`: 31 plans, `/learn` candidates 0, tooling gaps 0, escalated 0, SPIKE portfolio none. Nothing to promote, but the queue is stale (finding 2).
- `LEARNING_SCAFFOLD.md` is per plan under `.frontier/plans/<slug>/`; none at the repo root.
- Size check (D8, 24,000 bytes): `AGENTS.md` 8,790 bytes, `CLAUDE.md` 11 bytes (`@AGENTS.md` import). Room for a rule, but finding 1 goes to tooling first.
- Recurrence `>= 2`: **Rule 11 echo** (this retro and the last) and **plan portfolio drift** (this retro and the last). Both go to SSOT tooling fixes, not prose.

## 4. Plan granularity and master-roadmap alignment

- `pr11_edge_case_hardening_and_evals_plan`: 4 milestones (9, 8, 4, 4 tasks). M1 to M3 are complete and each has its commit; the status matches `git log`. M4 (`skill-creator` evals parity and full sign-off, 0/4) is the only open milestone, correctly `*(Active)*`.
- M3 was split across two sessions (implement, then `advance`). That is clean separation, not overload. No split or merge proposed.
- Sessions per milestone: 1 each for M1 and M2, 2 for M3. All inside the 40 to 90 step band.

## 5. Decisions for the user (one at a time)

1. Fix finding 1 at the SSOT (`advance` / `commit-hint` print the block last with a paste-verbatim line) with a test, or leave the rule as is?
2. Fix finding 2 (digest reuses `plan-status` classification) and run the `plan-doctor` dry run for finding 3 now, or defer both to after M4?
3. Record this retrospective in `retro-history` (tags `commit-hint-not-echoed`, `queue-status-mismatch`, `plan-portfolio-drift`) and refresh the digest?
4. Any additional observations, corrections to the learning proposal, or extra requests before we proceed?

After decisions are applied: `plan_engine.py retro-history record --root .`, then `diagnose.py commit-hint`.

## 6. Applied (2026-12-03, user decisions)

| # | Decision | Outcome |
| :-- | :-- | :-- |
| 1 | SSOT fix + test for the commit-hint echo | `print_advance_summary` (`plan_cli_helpers.py`) now ends with `PASTE VERBATIM into your closing reply (Rule 11):` plus the full hint whenever code changed. Assertion added to `test_cli_advance_and_completion` |
| 2 | Digest/portfolio fix now, `plan-doctor` dry run | New `plan_status.portfolio_overrides`, applied in `build_workspace_digest`: the queue takes the `plan-status` state and checkbox counts when it is `completed` or `in_progress`. New test `TestWorkspaceQueueMatchesPortfolio`. `digest --all --backfill --write-scaffold` re-run: `diagnostics_and_debugging_architecture_plan_refined` now `completed 20/20`, and `pr11_...` `3/4` is listed. `reconcile` dry run found 8 issues (6 `legacy_no_milestones`, 2 `uncheckboxed_bullets`); **nothing was applied** (`--apply` / `plan-doctor --fix` await your OK) |
| 3 | Record and refresh | `retro-history record` scope `retro_5sess_pr11_1203`, tags `commit-hint-not-echoed`, `queue-status-mismatch`, `plan-portfolio-drift`. `trend` counts each at 1: the tool matches exact tags, and the earlier retro used no tag for the echo miss, so the "recurring" call above rests on the two proposals, not the trend |
| 4 | User note: changes will be rebased on another machine | Shas stay advisory (the rebase-safe resolver from the last retro covers them). Keep the `[<Plan> - Milestone N]` subject format |

Verification: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"` -> `Ran 249 tests ... OK (skipped=5)`. Not run: the `system-diagnostics`, `refactor-monolith` and `app-debugger` suites, `diagnose.py ci --fast` and `diagnose.py audit` (**UNVERIFIED**). Not committed.
