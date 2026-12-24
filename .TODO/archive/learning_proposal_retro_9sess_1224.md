# Learning Proposal: 9-session retrospective (2026-12-23 18:53 to 2026-12-24 10:43)

Nothing here is applied. Each proposal in Part 5 waits for a decision.

Method: `diagnose.py transcript-audit` (table and `--json`), plus a scratch script that listed typed text, question answers, timings, commands and trimmed output, to check what the audit does not show. "Step n" is a tool-call number within a session. Every finding is **Verified** unless it says otherwise.

## Summary

- The work was good: 9 sessions, 9 commits, 4 failed calls in 396 steps, no corrections from the user. All nine sessions ran on Opus 5.6, with one Sonnet subagent.
- **One earlier fix did not hold.** Commit subjects made from backlog items are still cut mid-phrase: 5 of 5 titles in the current backlog, after `615beb7` was meant to fix them.
- **The learning records are behind.** The learn queue misses 3 new gaps and still lists 2 fixed ones, and an export can reopen a closed gap.
- **Most avoidable cost was repetition:** four sessions studied the same red GitHub run, and three one-file doc edits each took a full session.

## Part 1. Chronology and earlier proposals

| # | Session | Start | Role | Steps | Fails | Agent work / waiting for an answer | Commit now on the branch |
| :-- | :-- | :-- | :-- | --: | --: | :-- | :-- |
| 1 | `2c097a2d` | 12-23 18:53 | retrospective of 15 sessions | 50 | 1 | 9 min / 12 min | `bf4b8fe` |
| 2 | `56b32a4f` | 12-23 19:15 | `retro_15sess_1223` M1 | 89 | 2 | 7 min / 3 min | `cb59f72` |
| 3 | `65041945` | 12-23 19:25 | `retro_15sess_1223` M2 | 81 | 1 | 7 min / 1 min | `776c25b` |
| 4 | `6ff2e8eb` | 12-23 19:34 | `retro_15sess_1223` M3 | 74 | 0 | 8 min / 17 min | `8b5f484` |
| 5 | `4c9e8cd7` | 12-24 09:52 | regress-audit and backlog | 26 | 0 | 4 min / 12 min | `bb2f7a2` |
| 6 | `a6a160c7` | 12-24 10:10 | follow-up M1 (doc) | 20 | 0 | 2 min / 2 min | `5127b1d` |
| 7 | `5e4866c8` | 12-24 10:20 | follow-up M2 (launchers) | 25 | 0 | 2 min / 2 min | `6089c2a` |
| 8 | `d3340f3f` | 12-24 10:27 | follow-up M3 (doc) | 16 | 0 | 1 min / 5 min | `4f44fdf` |
| 9 | `b727c8ff` | 12-24 10:33 | follow-up M4 (doc) | 15 | 0 | 1 min / 9 min | `9125ad0` |

Sessions 1 to 4 reported other commit ids (`d929539`, `107bd53`, `ed430a2`, `78a224d`). The branch was reset to a rewritten remote copy at 20:18 on 12-23, and the table shows the ids after that. The skills changed between sessions 4 and 5 (the regress-audit and 24-session backlogs landed), so sessions 5 to 9 ran on newer tools.

**Delivery:** 5 commits are unpushed. The last GitHub runs passed, on `624eeee` (push and pull request). The 5 unpushed commits, including the launcher change, are **UNVERIFIED** on Linux and Windows.

**Did earlier fixes hold?**

| Earlier issue | Result in these sessions |
| :-- | :-- |
| `backlog-commit-subject-mangled` | **Recurring (ESCALATE)**, finding 1 |
| `learn-queue-status-drift` | **Recurring (ESCALATE)**, findings 2 and 3 |
| `shell-edit-rule-not-followed` | **Recurring**, finding 7 |
| `commit-hint-auditor-fp` | **Recurring**, smaller: finding 8 |
| `proposal-extractor-noise` | **Recurring**, smaller: finding 8 |
| `unpushed-commits-hide-ci` | **Recurring**: 9 waiting on 12-23, 5 now. The tools report it correctly, and not pushing was the user's choice. |
| `commit-hint-title-drops-milestone` | Fixed: sessions 7, 8 and 9 replaced the title and kept `[M<i>/<n>]` and the trailer |
| `verify-adopts-foreign-run` | Fixed in session 3 with a test |
| `red-branch-work-continued` | Fixed: sessions 3 and 4 were warned by `next` before starting |
| `platform-only-test-failure` | Fixed on the pushed code (GitHub is green) |
| `user-correction-undercount` | No miss: every later user entry was a clicked option |
| `single-session-bloat`, `verify-timeout-orphan-run` | Clean: at most 89 steps, no timeouts |

## Part 2. What went well

- **Tests first:** sessions 2, 3, 4 and 7 saw their new tests fail before the fix.
- **Real data caught a bad limit:** session 4 ran the new audit on real sessions and found that its 160-character limit cut off a complaint it had to show.
- **A destructive shortcut was avoided:** in session 6 the suggested export would have erased `[fixed]` marks from another machine. The agent compared both sides first.
- **Code before docs:** sessions 6, 8 and 9 read the code first and found one more error or exception each than the backlog named.
- **Commit contract:** all nine commits were shown, asked about and approved. Both hook denials were correct (`audit | head`, `unittest | tail`).

## Part 3. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | Titles and commit subjects from backlog items are cut at 72 characters, mid-phrase, and lowercased (`$VIRTUAL_ENV` became `virtual_env`, `USER SAID` became `user said`). | tooling bug, recurring | All 5 titles reproduced on the current code (`plan_backlog._summary`, `plan_commit_hint.clean_subject`). Sessions 7, 8 and 9 had to pass `--title`. M5 is next and will end in "and that the commit line". | Cut at a clause boundary, keep the case of names, and have `init --backlog` list the titles it shortened |
| 2 | `LEARN_QUEUE.md` is refreshed only when a plan completes. It shows this backlog as 0/5 and misses the 3 gaps logged today. | tooling bug, recurring | `plan_telemetry.py`, `plan_engine.py`: refresh only on `status == completed` | Refresh it on every `retrospective` |
| 3 | Fixed gaps stay open in the queue: "verify adopts any diagnose run" (fixed by `776c25b`) and "regress-audit deletes the log" (fixed by `9b0bbdc`). | process gap | Queue compared with the commits | Close both with `--close-gap`, and have `advance` name open gaps that match the milestone |
| 4 | An export can reopen a gap that another machine closed. The local copy always wins, and the STALE message does not say which side is newer. | tooling bug | Session 6, steps 8 to 13; `build_plan_doc` merges as `{**shared, **local}` | A `[fixed]` mark always wins, and STALE names the side that is behind |
| 5 | Four sessions downloaded and studied the same red run, `51416429170`. A local commit already covered its causes, but nothing recorded that. | token waste | Session 1 step 7, session 2 step 10, session 3 step 3, session 4 step 2 | Record "run X is explained by commit Y", and let `next` print that in one line |
| 6 | Three one-file doc edits took three sessions: 51 steps and about 336,000 new and 3.7 million cached input tokens. `--backlog` always makes one milestone per item. | process gap | Sessions 6, 8, 9 | When registering a backlog, put doc-only items with the same verifier in one milestone |
| 7 | A tracked test file was edited with a script, against the edit-tools rule. | agent mistake, recurring | Session 4, step 18; its own retrospective admits it | No new rule. It is one session of nine, and the text rule was kept on purpose on 12-23. |
| 8 | Three small audit errors: `commit-hint --root . --commit` is not recognized as a commit hint; the hook note says all denials were counted when only some were; a "**Backlog:** ... is registered" line is listed as an unadopted proposal. | tooling false positive | Session 5 has `has_commit_hint: false`; the first two reproduced; session 1 step 108 | Fix the three patterns, one test each |
| 9 | `advance` tells the agent to pass `--cid <cid>`, although `retrospective` finds the session itself. Session 9 searched raw session logs to get its id. | misleading message | Session 9, steps 10 and 11; sessions 6 and 8 left it out and it was recorded | Drop `--cid <cid>` from the message under Claude, and from `phase-protocols.md` |
| 10 | zsh stopped three commands on a file pattern with no match, and read `$B:s` as a modifier in a fourth. | agent mistake | Session 2 steps 3 and 12, session 3 step 7, session 5 step 15 | Extend Rule 8 with one line: use `git ls-files '<pattern>'` for files that may not exist, and write `"${VAR}:path"` |
| 11 | Lint and type findings have no owner: 75 `ruff` and 32 `mypy` findings in the four `scripts/` folders, so `audit` says `DEFECTS_FOUND` on clean changes. | real debt | `audit` run today: 5, 41, 0, 29 and 4, 1, 0, 27. Session 1 reported about 75 and 34 and planned nothing. | Its own small backlog, separate from the tool fixes |

**Smaller notes, no action proposed**
- The milestone-size warning in session 5 counted `venv` as a module. This comes from that session's own report and is **UNVERIFIED** here.
- Sessions 4 and 7 piped tests into `grep`, which also hides the exit code and which the hook allows. The pass or fail line stayed visible, so nothing was hidden.

### Token ledger

All nine sessions together used 4.8 million new input, 58.0 million cached and 1.13 million output tokens.

| Kind | Where |
| :-- | :-- |
| Effective | Sessions 2 to 4: 17 plan tasks closed in about 22 minutes of agent work |
| Waste: repeated investigation | The same red run, four times (finding 5) |
| Waste: session overhead | Three doc edits in three sessions (finding 6) |
| Waste: detour | Session 6, steps 8 to 13, on stale exports (finding 4) |
| None seen | Subagent overlap, verifier timeouts, files read three or more times |

## Part 4. Telemetry sweep

- Defect scan: 0 active. Runtime traces: 0. Working tree clean before this file. `AGENTS.md`: 13,510 of 24,000 bytes.
- Recent runs: no timeouts or orphans. Three ended with exit 1: session 6's first verify (stale exports) and two audits.
- Plans: 87 known, 29 with drift. The entries checked are commit ids that the rewritten branch replaced. `plan_engine.py reconcile` lists fixes; it was not run.
- `regress-audit --due` says **due**: the launcher change in `6089c2a` came after the last full audit.
- Open backlog: `regress_audit_tools_and_planning6_followup_backlog`, 4 of 5 done.

**What did we write down twice, and who reads each copy?** A tool gap is stored in four places: the plan's local ledger, its export, the plan scaffold and the learn queue. The next agent reads the queue, which is the copy that goes stale. Findings 2, 3 and 4 are all this problem. The launchers also exist four times, but since session 7 a test checks that they are identical.

## Unadopted Agent Proposals (Not Yet in Any Plan)

| Source | Proposal | Suggested triage |
| :-- | :-- | :-- |
| `a6a160c7` step 42 | Compare a stale export with the local ledger before regenerating it | **Promote**: finding 4 does this in the tool |
| `2c097a2d` step 108 | "Backlog ... is registered" | **Dismiss**: not a proposal (finding 8) |
| `2c097a2d` final message | Clean up the lint and type findings | **Your decision**: finding 11 |
| `d3340f3f`, `b727c8ff` tool gaps | Title cut mid-phrase; hook note overstates | **Promote**: findings 1 and 8 |

## Part 5. Proposed changes

**A. Backlog `retro_9sess_1224_tooling_backlog`, three milestones**

1. **Commit subjects and messages (findings 1, 9):** `plan_backlog.py`, `plan_commit_hint.py`, `plan_cli_helpers.py`, `plan_engine.py`, `phase-protocols.md`.
2. **Learning records that stay true (findings 2, 3, 4, 8):** `plan_telemetry.py`, `plan_ledger_export.py`, `transcript_checks.py`, `transcript_proposals.py`, and closing the two fixed gaps.
3. **Less repeated work (findings 5, 6):** `push_status.py`, `plan_checks.py`, and the backlog guidance in `regress-audit-recipe.md` and `retrospective-recipe.md`.

**B. Rule 8 in `AGENTS.md` (finding 10):** add "For files that may not exist use `git ls-files '<pattern>'`, and write `"${VAR}:path"`, because zsh reads `$VAR:s` as a modifier."

**C. Lint and type findings (finding 11):** a separate backlog, or leave them.

**D. Recipe and coverage.** These checks missed two things that only the extra script showed: the same external log read by several sessions, and waiting time counted as session time. Proposal: `transcript-audit` prints agent time and waiting time per session, and names a GitHub run that more than one audited session opened.
