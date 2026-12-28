# Learning Proposal: 16-session retrospective (2026-12-24, 11:05 to 15:30)

**Decisions (2026-12-24):** A, both milestones: registered as `retro_16sess_1224_tooling_backlog`. B, relaxed with conditions. C, added to Rule 8. D, both additions go into Milestone 2. The text below is the proposal as it was presented.

**Why B was relaxed:** the rule was added because scripts wrote Windows line endings, and the Checks step has flagged those since `2e8eb13`. The 5 commits with script edits touched 83 files with no wrong line ending and no whitespace error, and no failure in these sessions was traced to a script edit.

Method: `diagnose.py transcript-audit` (table and `--json`), plus scratch scripts that printed trimmed commands, timings and answers, to check what the audit does not show. "Call n" is a tool-call number within a session. Every finding is **Verified** unless it says otherwise.

## Summary

- The work was good: 16 sessions, 16 commits, the observation roadmap finished (6 of 6), and the last full run passed (2646 tests).
- **The largest avoidable cost was slow test runs.** The observation suite ran 8 times in one process, about 25 minutes in total. The same tests take 47 s in parallel parts. Four sessions noticed this, and later plans still used the slow command.
- **A failed test run can look like a pass.** One background run reported exit 0 after a failure, and `advance` ticked the milestone. Only the commit was refused.
- **The edit-tools rule was broken in 5 sessions, and the audit reported none of them.** One session changed 18 tracked files by script.
- **The learn queue lists 4 gaps that are already fixed**, and refreshing it takes about 10 s each time.

## Part 1. Chronology and earlier proposals

All sessions ran on Opus 5.6, without subagents. Times are local.

| # | Session | Start | Role | Steps | Fails | Agent work / waiting for an answer | Commit |
| :-- | :-- | :-- | :-- | --: | --: | :-- | :-- |
| 1 | `0b076a48` | 11:05 | retrospective of 9 sessions | 38 | 0 | 6 min / 41 min | `7fd31ae` |
| 2 | `6d92a16e` | 11:51 | `retro_9sess_1224` M1 | 79 | 1 | 7 min / 7 min | `0ec7284` |
| 3 | `3a185bc6` | 12:06 | `retro_9sess_1224` M2 | 100 | 0 | 14 min / 2 min | `9ac797e` |
| 4 | `6c310342` | 12:22 | `retro_9sess_1224` M3 | 50 | 0 | 8 min / 2 min | `a2fba3f` |
| 5 | `e1755a6d` | 12:35 | audit with the linked store | 33 | 0 | 5 min / 16 min | `efb9af7`, made after the session |
| 6 | `469076b7` | 13:02 | `audit_1224` M1 | 25 | 1 | 3 min / 2 min | `95fe54d` |
| 7 | `c82deb8f` | 13:08 | `audit_1224` M2 | 44 | 0 | 8 min / 5 s | `bf368ce` |
| 8 | `1d850975` | 13:17 | step 2 M1 | 74 | 1 | 9 min / 5 min | `f57e352` |
| 9 | `6691dc43` | 13:31 | step 2 M2 | 69 | 0 | 7 min / 2 min | `174426d` |
| 10 | `bdbaea37` | 13:40 | step 3 plan and M1 | 76 | 0 | 12 min / 3 min | `0ef07a7` |
| 11 | `a856e5fe` | 13:55 | step 3 M2 | 95 | 1 | 16 min / 2 min | `fc9e779` |
| 12 | `6a3f7431` | 14:16 | step 4 plan and M1 | 49 | 1 | 9 min / 5 min | `a44393e` |
| 13 | `08916838` | 14:30 | step 4 M2 | 51 | 0 | 11 min / 3 min | `53f79c9` |
| 14 | `50407319` | 14:46 | step 5 plan and M1 | 33 | 0 | 13 min / 10 min | `4a3db60` |
| 15 | `cf10f46f` | 15:09 | step 5 M2 | 59 | 1 | 8 min / 28 s | `9595674` |
| 16 | `bf78190b` | 15:17 | step 6 plan and M1 | 51 | 0 | 7 min / 6 min | `17689e3` |

- **Tools changed mid-stream:** sessions 2, 3, 4 and 6 changed the plan and audit tools, so later sessions ran on newer versions.
- **Declined commit:** in session 5 the commit question was answered "No", and the session ended with nothing committed. `efb9af7` appeared about 5 minutes later with a different message. Who ran it is **UNVERIFIED**.
- **Delivery:** 12 commits are unpushed. The last GitHub runs passed, on `a2fba3f` (push and pull request). The whole observation roadmap from step 2 on is **UNVERIFIED** on Linux and Windows.

**Did earlier fixes hold?**

| Earlier issue | Result in these sessions |
| :-- | :-- |
| `shell-edit-rule-not-followed` | **Recurring (ESCALATE)**, finding 3 |
| `learn-queue-status-drift` | **Recurring (ESCALATE)**: the plan rows are current now, but fixed gaps stay listed (finding 4) |
| `unpushed-commits-hide-ci` | **Recurring**: 12 waiting. The tools report it correctly. |
| `narrow-verifier-misses-breakage` | Contained: `advance` named related test files outside the verifier, and sessions 8, 10, 12 and 14 ran them |
| `zsh-glob-abort` | **Recurring**, once: session 15, call 12 |
| `backlog-commit-subject-mangled` | Fixed: every subject is a whole phrase |
| `commit-hint-auditor-fp`, `misleading-tool-message` | Fixed for the reported cases |
| `repeated-ci-investigation` | Fixed: no GitHub run was opened by two sessions |
| `ledger-export-reopens-gap` | Fixed in session 3, with tests |
| `doc-item-session-overhead` | Not tested: no doc-only milestone ran |
| `proposal-extractor-noise` | Small: 2 of 7 unadopted proposals are "run `/learn`" or a gap that was already fixed |
| `user-correction-undercount` | No miss: the only typed text was one answer in session 5, and the audit showed it |
| `verify-timeout-orphan-run`, `single-session-bloat` | Clean: no timeouts, at most 100 steps |

## Part 2. What went well

- **Tests first:** new tests were seen failing before the change in sessions 2, 3, 6, 7, 8, 9, 10, 11, 12 and 14.
- **A "flaky" test was a real bug.** Session 3 did not wave it off. `regress-audit` could report a timed-out suite as a failed one, which is a false regression.
- **Safe live checks:** sessions 13, 15 and 16 used a copy of the real store. Session 16 backed it up and restored the copy.
- **Data before design:** session 10 measured a real export and found that import would have refused it (70 KB against a 64 KB limit).
- **Rule followed under temptation:** session 3 drafted a script for its test edits, remembered the rule and made the edits by hand.
- **Commit contract:** every commit made in a session was shown and approved first, and the "No" was respected.
- **The hook worked:** all 5 denials were correct (4 piped test or audit commands, 1 hidden background exit code).

## Part 3. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | The observation suite runs in one process, 183 to 199 s each time. The same 700 tests took 47 s in parallel parts. | tooling gap | 8 runs: sessions 7, 8, 10 (twice), 11, 12, 13, 14. The step 3 and step 4 plans were written after session 8 logged the problem and still used the slow command. | `plan_engine.py verify` runs a wide `unittest discover` in parallel parts by itself |
| 2a | A background test run that fails can report exit 0. The hook only checks for a final `echo "exit $?"`; with `tail` or `grep` after it, the command is allowed. | tooling bug | Session 10, call 87: 1 test failed and the task said "exit code 0". Session 11, call 137 has the same form. Reproduced on the current hook. | Deny a background test command when anything after it can replace its exit code |
| 2b | `advance` ticks the milestone and moves on although the last verify failed. It only withholds the commit. | tooling bug | Session 10, call 96; `cmd_advance` never reads the verify result before it changes the plan | Refuse before any change when the last recorded verify failed |
| 3 | Tracked files were edited by script, against Rule 8. The audit does not show it, and even marked session 14 as `plan_only_edits`. | agent mistake, recurring, plus a tooling gap | Session 14: 18 files. Session 12: 5. Session 16: 3. Sessions 2 and 4: test files. Sessions 14 and 16 do not mention it in their own retrospectives. | Decision needed, see Part 5 B |
| 4 | The learn queue lists 4 gaps that are already fixed, and one lesson the tool already follows. Session 4 told the user the flaky timeout test was "still open" after session 3 had fixed it. | process gap, recurring | Fixed by `9ac797e` (reopened gaps, hook note, timeout race) and `0ec7284` (cut titles). `advance` only names gaps that mention a changed file. | Close the 4 gaps and drop the lesson. The retrospective recipe checks each open gap against the commits. |
| 5 | Every `retrospective` and `--close-gap` rebuilds the queue, which takes about 10 s. The fix from the last retrospective caused this. | tooling bug | Measured: 10.2 s. The rebuild starts 378 child processes and covers 56 plans, nearly all completed. | Reuse the result of plans whose files did not change |
| 6 | `cd` carries over to the next call, so relative paths broke. | agent mistake | Session 2 call 4, session 6 call 3, session 12 call 5, session 14 (its plan file was not written the first time) | One line in Rule 8, see Part 5 C |
| 7 | `audit` on a folder without Python files says `DEFECTS_FOUND`, because mypy finds nothing to check. | tooling false positive | Reproduced on `system-diagnostics/assets`: 0 findings, exit 1 | Skip mypy when the target has no Python files |
| 8 | `status` prints the whole baseline command. With 66 test paths it was most of the output. | tooling friction | Session 9; `plan_engine.py:151` prints it uncut | Shorten it to one line |
| 9 | OBS-059 is still open in the linked store, although `bf368ce` built it. | process gap | `observations list` today. OBS-052 and OBS-054 to OBS-058 were resolved by their sessions. | Resolve it after a check in your own browser, which session 7 left as not verified |
| 10 | A backfill updates step and retry counts in finished plans but not their exports, so the next Checks run fails with STALE. Found while applying the decisions. | tooling bug | Session 16, 15:23: Checks passed, then the backfill changed 5 plans. The exports differed only in those counts and were regenerated. | Refresh the export of each plan that a backfill changes |

**Smaller notes, no action proposed**
- A denied command is dropped whole. In session 11 the denied command also held two new files, so they had to be sent again.
- Session 14's first full check failed on 12 tests that expected exact answers from the changed routes. Its retrospective already records the lesson.
- Session 16 wrote the step 6 plan itself. Its two main choices, a separate `--replace` confirmation and keeping the replaced files, were reported but not reviewed by you.

### Token ledger

All 16 sessions together used 9.0 million new input, 146 million cached and 2.6 million output tokens. Agent work was about 144 minutes, and waiting for answers about 105.

| Kind | Where |
| :-- | :-- |
| Effective | 15 milestones or plans delivered |
| Waste: slow test runs | About 25 minutes in 8 runs; about 6 to 11 minutes in parallel parts (finding 1) |
| Waste: repeated runs | Session 10 repeated a 3-minute run after an outdated test failed; session 8 repeated one after a file reached 350 lines |
| Waste: queue rebuilds | About 10 s for each retrospective or closed gap (finding 5) |
| None seen | Subagent overlap, verifier timeouts, files read three or more times |

## Part 4. Telemetry sweep

- Defect scan: 0 active. Runtime traces: 0. Working tree clean before this file. `AGENTS.md`: 13,632 of 24,000 bytes.
- Recent runs: no timeouts or orphans.
- `regress-audit --due` says **due**: 63 skill code files changed since the last full audit.
- Plans: 96 known, 29 with drift, none with `ledger_lag`. The drift is mostly commit ids that a rewritten branch replaced.
- Open work: `regress_audit_tools_and_planning6_followup_backlog` (4 of 5), `lint_and_type_cleanup_backlog` (0 of 4), `obs_hud_true_shots_and_cards_master_roadmap` (0 of 14), `obs_hud_capture_hardening_backlog` (0 of 15), and 1 active SPIKE.

**What did we write down twice, and who reads each copy?** The slow test command is recorded as two tool gaps, one project lesson and two session proposals. The next session read none of them, because `next` does not show the queue. That is why finding 1 needs a tool fix and not another note.

## Unadopted Agent Proposals (Not Yet in Any Plan)

| Source | Proposal | Suggested triage |
| :-- | :-- | :-- |
| `c82deb8f` step 90, `1d850975` step 155 | Avoid the slow one-process test run | **Promote**: finding 1 |
| `1d850975` step 155 | Check file sizes before the tests | **Dismiss**: `AGENTS.md` §4 already says it for full runs |
| `6c310342` step 102 | Queue rebuild takes 9 s | **Promote**: finding 5 |
| `6c310342` step 102 | Flaky timeout test | **Dismiss**: fixed in `9ac797e` |
| `6691dc43` step 142 | When a plan adds a field to a record, list every place that copies the record | **Keep as it is**: already in the plan's notes under "Better" |
| `08916838` step 107 | The plan should say that resolving in a linked store needs `--path` | **Keep as it is**: already in the plan's notes under "Better" |
| `a856e5fe` step 197 | Pace the clicks of a live check like a person | **Keep as it is**: already in the plan's notes under "Better" |
| `6691dc43`, `bf78190b` | Run `/learn` on the plan notes | **Dismiss**: this retrospective covers them |

## Part 5. Proposed changes

**A. Backlog `retro_16sess_1224_tooling_backlog`, two milestones**

1. **Fast and honest verification (findings 1, 2a, 2b):** `plan_verify.py` sends a wide `unittest discover` to `mini_ci_parallel.py` and keeps the recorded command short; `block_piped_verifiers.py` closes the background gap; `advance` refuses after a failed verify. A milestone that was never verified keeps today's warning.
2. **True and cheap records (findings 4, 5, 7, 8, and the audit part of 3):** close the 4 fixed gaps, a faster queue rebuild, mypy skipped without Python files, a short baseline line, `transcript-audit` lists tracked files edited by script, and `plan_only_edits` is no longer set for such sessions.

**B. The edit-tools rule (finding 3).** It has now been broken in 4 retrospectives, so the text alone does not work. Two ways out:
- **Enforce it:** the hook denies `sed -i` and script writes that name a tracked file. A script that builds its paths indirectly can still get past it.
- **Relax it:** allow script edits with an exact match count and LF line endings, followed by a review of the diff. Sessions 12 and 14 worked roughly this way, and the full runs after them passed.

**C. Rule 8 in `AGENTS.md` (finding 6):** add "`cd` carries over to the next call: use paths from the repository root, or a subshell `(cd dir && ...)`."

**D. Recipe and coverage.** The checks missed two things that only the extra scripts showed: script edits, and the same slow command in many sessions. Proposal: `transcript-audit` also names a command that took over 2 minutes in more than one audited session, and the recipe adds "check each open tool gap against the commits since it was logged".
