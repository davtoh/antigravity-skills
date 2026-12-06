# Learning Proposal: Retro of 4 Claude sessions (tooling_task_state_and_quiet_logs_plan, 2026-12-04)

Scope: `83913ad6` (retro of deed0b17 trio), `77e088c9`, `93e3c572`, `be87b735` (M1 to M3 execution). Evidence: `transcript-audit --vendor claude --cids ...` (table + `--json`), `retro-history trend`, `git log`, `plan_engine status`. No raw `.jsonl` read. Nothing here is applied yet.

## Part 1. Chronology

| Start (UTC) | Session | Role | Steps | Fails (masked) | Grade cap | Commit produced |
| :-- | :-- | :-- | --: | :-- | :-: | :-- |
| 15:03 | 83913ad6 | retrospective (earlier trio) | 40 | 0 (3) | A | n/a (hint echoed) |
| 20:12 | 77e088c9 | continue, M1 | 18 | 0 (0) | A | `a4087f3` |
| 20:44 | 93e3c572 | continue, M2 | 16 | 0 (0) | A | `6d99306` |
| 21:32 | be87b735 | continue, M3 | 24 | 2 (1) | B | `b45a1fb` |

All sessions ran on `claude-sonnet-5-5` (Executor tier), 0 subagents, 0 duplicate reads, 0 user corrections, 0 parallel same-file edits. Every execution session echoed `Suggested Commit` (`commit_hint_echoed: true`). That breaks the `commit-hint-not-echoed` streak: it was recorded twice (ESCALATE) and the SSOT fix landed in `60e1ed4`. The three milestone sessions were Verified clean on that axis. Skill/rule changes mid-stream: only `60e1ed4` precedes these sessions; no per-session diff of skills was done, so effects beyond that are **UNVERIFIED**.

## Part 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | `block_piped_verifiers.py` flags text inside a heredoc body (e.g. test source containing `unittest ... \| tail`) as a piped verifier; `cat > test_x.py <<'EOF'` was blocked | tooling false positive (Verified: reproduced; my own repro command was also blocked) | be87b735 step 41 | Make `split_segments` heredoc-aware: skip lines between `<<'TAG'` / `<<TAG` and the closing `TAG`. Add a unit test next to the hook. |
| 2 | `grep -n ... \| head` on a plan file counted as `cmd_fail` ("460 total" output) | tooling false positive in the audit (a grep reading a file is not a verifier; the output is not an error) | be87b735 step 9 | `transcript_checks.py`: do not count head/tail-truncated non-verifier reads as failures; keep `masked_failures` only for verifier commands. |
| 3 | 3 piped head/tail commands "hid a failing exit code" in 83913ad6 | UNVERIFIED (could be reads, same class as #2); the audit cannot tell which | 83913ad6 note | Resolve with #2: report which command text was masked so the class is checkable. |
| 4 | Retro-history `fails_avg`/`steps_avg` were `null` in the last record | tooling bug (minor) | retro_history.jsonl line 3 | `retro-history record` should fill averages from the audit JSON when `--cids` are given. |
| 5 | No agent mistakes found: 0 corrections, 0 redirects, 0 duplicate reads, M1 to M3 each one session | n/a | audit table | none |

No real product bugs surfaced in these sessions.

## Part 3. Learning scaffold and `/learn` audit

- `LEARN_QUEUE.md` lives at `.frontier/LEARN_QUEUE.md` (not repo root; `LEARNING_SCAFFOLD.md` is per-plan under `.frontier/plans/<slug>/`). It lists `tooling_task_state_and_quiet_logs_plan` as completed 3/3, which matches `plan_engine status` (Verified). All `/learn` candidate sections are `none`, so there is nothing to promote.
- Stale: 6 plans show `in_progress` with 0/0 milestones (e.g. `step_3_session_discovery_ledger`, `unified_changelog_and_archiving_plan`). That is pre-existing portfolio drift (`plan-portfolio-drift` was recorded once), not caused by these sessions. Suggest `plan_engine.py plan-doctor` on a separate pass; not bundled here.
- Rules-file size: `CLAUDE.md` is 11 bytes (`@AGENTS.md` import); `AGENTS.md` is 9,543 bytes against the 24,000 D8 limit. Room for rule additions, but the proposal adds none (fixes go to SSOT code first).

## Part 4. Plan granularity and master-roadmap alignment

The plan registered 3 milestones with 3, 4 and 2 tasks; each ran in one session of 16 to 24 steps, far under the 40 to 90 target and nowhere near the `> 120` overload threshold. Each commit matches its milestone (`[M1/3]`, `[M2/3]`, `[M3/3]`) and `plan_engine status` shows 100%. Pre-plan was separated (`705218f doc: add ...` precedes execution). Milestones were slightly under-sized: M3 (2 tasks) could have merged with M2 without risk. Not worth a diff; keep as a sizing note. The plan is not a master roadmap (3 milestones, below the 4-milestone threshold), so no alignment change is needed.

## Part 5. Proposed changes (all pending your decision)

1. **Hook heredoc-awareness (finding 1)**: edit `.claude/hooks/block_piped_verifiers.py` and add `test` coverage. High value: it blocked normal test-file authoring and will recur on every new test written with a heredoc.
2. **Audit false-positive on non-verifier piped reads (findings 2, 3)**: edit `system-diagnostics/scripts/transcript_checks.py` / `transcript_cues.py` and add a unit test, then run `system-diagnostics/tests`.
3. **`retro-history record` averages (finding 4)**: small fix in `plan_engine.py` retro-history recorder (check the 350-line budget before editing).
4. **Record this retro** in `.frontier/retro_history.jsonl` with findings `hook-heredoc-false-positive`, `audit-piped-read-false-fail`, `retro-history-null-averages`. No tag has recurrence `>= 2`, so no escalation is triggered.

Not proposed: new prose rules in `AGENTS.md` or memory (all findings are tooling code, which the retro recipe says to fix at the SSOT first).

## Verified / Not verified

- Verified: audit numbers and plan status (commands run); hook false positive (reproduced from a file with `python3 -I`); commit-hint echoed in all execution sessions (audit field).
- UNVERIFIED: root cause of the 3 masked failures in 83913ad6 (finding 3); whether skill changes between sessions affected behavior; the exact failing text in step 9 beyond the `460 total` sample.
- Risks: hook change must still block real violations (test both directions); the audit change could hide true failures if the verifier regex is too narrow.
