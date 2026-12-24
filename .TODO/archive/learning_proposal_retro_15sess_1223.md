# Learning proposal: 15 sessions, 2026-12-22 to 2026-12-23

Scope: 15 Claude sessions, `b1dc1949` to `5c218939`, 2026-12-22 20:17Z to 2026-12-23 23:38Z.
Evidence: `transcript-audit` (table and `--json`), `retro-history`, digests of every user message, question, answer, error and closing note, git, `gh run`, and probes on the current code (`4d22cca`). `#n` is the message number in a session's digest; "step" is the audit's number. **Verified** means reproduced, or read in the code or git. **Reported** means a session said it and it was not checked again.

Status: decided on 2026-12-23. D1: all three milestones. D2: install `ruff` and `mypy` in `.venv`. D3: keep the rule as text. D4: add the recipe line, nothing else. The small follow-ups were not decided. No tool code was changed by this retrospective.

## Answer

The work landed: two plans finished, a third started and its first step completed, 7 audited fails in 15 sessions, and a commit for every milestone. `ci --fast` went from 146 s to 88 s. Five problems remain:

1. **A red branch did not stop the work.** GitHub failed on `bb28c43`. Three sessions reported it and asked "want me to fix it?" as closing text, and three more code commits went on top before the user asked for the fix.
2. **The count of commits GitHub has not checked was wrong on this new branch.** Sessions reported 155 to 164; the real number at the first report was 4. `compile-pending` errs the other way: it says 0 when 5 are unpushed.
3. **The tool ignores a plan's written order.** The plan said to do the faster verifiers (M6) before M3 to M5. The tool offered M3, M4 and M5 first, and M6 ran last.
4. **Lint and types never ran as part of the normal checks.** `ruff` and `mypy` are not installed for this repository, and most closing notes say so.
5. **Small tool messages mislead:** `relink` says "0 stored commit ids" when the ids are in the linked store, `ci` does not name the check that stopped it, and `commit-hint --title "fix(ci): ..."` gives `fix(x): fix(ci): ...`.

## Part 1. Chronology and closure

| cid | Role | Model | Steps | Fails | Cap |
|---|---|---|---:|---:|:-:|
| b1dc1949 | retrospective of 30 sessions, backlog | Opus, 10 Sonnet readers | 96 | 1 | B |
| 1f2be699 | retro M1, leak-scan merges | Opus | 16 | 0 | A |
| 03dc57e5 | layout M1, one milestone per item | Opus | 34 | 0 | A |
| 48c574bc | layout M2, status from checkboxes | Sonnet | 18 | 0 | A |
| ed3c7def | layout M3, init lint | Sonnet | 36 | 1 | A |
| 6e2b104d | layout M4, docs, then a rebase | Sonnet | 48 | 1 | A |
| 4f174637 | retro M2, parallel verification | Opus | 67 | 1 | B |
| e6bd8e52 | retro M3, hook and line endings | Opus | 60 | 0 | A |
| 376ba51b | retro M4, commit links, audit signals | Opus, 1 reviewer | 130 | 0 | B |
| 01ceb211 | retro M5, HUD badge, live checks | Opus | 53 | 0 | A |
| 64ac0dc6 | retro M6, speed | Opus | 172 | 1 | C |
| d98a49db | observation audit, new roadmap | Opus | 33 | 0 | A |
| ddc35994 | step 1 M1, import limits | Opus | 45 | 1 | A |
| 389c1b2a | step 1 M2, linked store | Opus | 84 | 0 | B |
| 5c218939 | step 1 M3, then the GitHub fixes | Opus | 112 | 1 | B |

Average: 66.9 steps and 0.47 fails (last retrospective: 58.3 and 0.4). Two of the 7 fails are not failures (finding 11).

**Push and CI (Verified).** The branch exists on GitHub at `bb28c43`, but has no upstream set here. 5 commits are not pushed: `ed20a0c`, `2f96da6`, `1f0d0be`, `b05314e`, `4d22cca`. The push run `51416096394` and the pull-request run `51416429170` on `bb28c43` both failed, so that commit is not flaky as a whole. Difference between the two: `test_plan_verify_limits` failed on Windows only in the pull-request run, which fits its cause (a very fast run rounded to 0 s). The three failing test files pass at `4d22cca` on this Mac; the last full run passed (2,391 passed, 0 failed). Linux and Windows are **not verified** for these 5 commits. The user chose not to push in `5c218939` #256.

**Earlier findings**

| Tag | Now | Evidence |
|---|---|---|
| `verify-timeout-orphan-run` | **Fixed here** | no timed-out or orphan run in the catalog; one run was lost when the session itself was killed (`376ba51b` #207) |
| `leak-scan-skips-merges` | **Fixed** in `ff0c3c9` | new tests fail on the old scanner |
| `hook-false-positive` | **Fixed** in `2e8eb13` | 8 sessions had a denial. Replayed on the current hook, 7 are still denied, and correctly: each holds a real piped verifier. The one false denial (`b1dc1949`) now passes |
| `masked-background-exit` | **Fixed, with a known gap** | `rc=$?; echo "exit $rc"` without `exit $rc` still reports success (Reported, `e6bd8e52`) |
| `orphan-commit-links` | **Mostly fixed** | 8 ids relinked; 7 remain (see "Small follow-ups") |
| `narrow-verifier-misses-breakage` | **Recurring** | `48c574bc`, `ed3c7def`, `6e2b104d`, `64ac0dc6`. Since `3c62b3c` Checks catch the doc-size case |
| `shell-edit-rule-not-followed` | **Better, recurring** | finding 6 |
| `user-correction-undercount` | **Recurring** | finding 10 |
| `proposal-extractor-noise` | **Recurring (ESCALATE)** | finding 12 |
| `unpushed-commits-hide-ci` | **Recurring (ESCALATE)** | findings 1 and 2 |
| `platform-only-test-failure` | **Recurring (ESCALATE)** | two causes on `bb28c43`: a real bug and a Windows-only fixture; both fixed in `4d22cca` |
| `single-session-bloat` | **Recurring** | `64ac0dc6` 172 steps, `376ba51b` 130 (its context ran out and was summarised) |
| `plan-header-ledger-drift` | **Fixed** | headers no longer count; `plan-doctor` shows 0 ledger drift |

## Part 2. What went well

- **Tests first, shown to fail on the old code**, in at least 8 sessions.
- **The live check found what the tests did not** (`01ceb211`): two reloads in a row lost the `off` badge. The user's note also led to the loading sign.
- **The independent review paid off** (`376ba51b`): it found a report and an undo record that could be lost. Both were fixed before the commit.
- **Measured before optimising** (`64ac0dc6`): same findings and same tests before and after. Its first five "full runs" were thrown out because no suite had started.
- **Asked when two plans disagreed** (`03dc57e5` #18), and kept another session's files out of its own commit (`64ac0dc6` #397).
- No duplicate reads of 3 or more, no parallel edits of one file, and a commit hint in all 15 sessions.

## Part 3. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | Work continued on a red branch. Three sessions ended with an offer to fix it in plain text; the next session started the next milestone. | agent mistake + tooling gap | Verified: `d98a49db`, `ddc35994` and `389c1b2a` finals; three commits (`2f96da6`, `1f0d0be`, `b05314e`) before the fix `4d22cca`. `push_status` is used by `advance` and `commit-hint` only, which is after the work | `plan_engine.py next` prints the last GitHub result when it is FAILED. The `continue` steps then ask with the question tool: fix first, or go on |
| 2 | The unchecked count is far too high on a new branch. | tooling bug | Verified: `push_status._unchecked` counts from `main` when the branch has no finished run. `03dc57e5` said 155; `69f3edc`, 4 commits back, had already been checked under the previous branch | Look for the newest finished run whose commit is an ancestor of HEAD, on any branch; use `main` only if there is none |
| 3 | `compile-pending` prints "0 unpushed" for a branch without an upstream. | tooling bug | Verified: `plan_pending_compiler._count_unpushed_commits` returns 0 with `no_upstream`; `git rev-list --count HEAD --not --remotes` gives 5 | Count commits on no remote branch when there is no upstream. With no remote at all, print "unknown", not 0 |
| 4 | A plan's `Order:` line has no effect. | tooling gap | Verified: no code reads it. `4f174637`, `e6bd8e52` and `376ba51b` each told the user to ask for M6 by hand; the user ran plain `continue` each time | `init` warns when an `Order:` line disagrees with the milestone numbers and asks to number them in the order they will run. No new order syntax |
| 5 | Lint and types are skipped in the normal checks. | environment gap | Verified: no `.venv`; neither tool runs with the project's Python. One session checked one behaviour with a real `mypy` | Decision D2 |
| 6 | Tracked files were still changed by script. | agent mistake | Verified. Before the rule was in `AGENTS.md`: `1f2be699` and `48c574bc` made all their edits that way, `03dc57e5`, `ed3c7def`, `6e2b104d` and `4f174637` some. After `2e8eb13`: small cases in `01ceb211`, `d98a49db`, `389c1b2a`, `5c218939`; none in `376ba51b`, `64ac0dc6`, `ddc35994` | Decision D3 |
| 7 | A commit with a failing size test reached GitHub. | tooling gap | Verified: `bb28c43` made the cheatsheet 225 bytes too long. Its session is not in this set, so how it was committed is UNVERIFIED. `commit-hint` runs `regress-audit` and the leak check, not the contract tests | `commit-hint` also runs the contract tests when skill docs or workflows changed (about 3 s) and shows a failure as a warning |
| 8 | `verify` takes the exit code of a run it did not start. | tooling bug | Verified in code: `_consume_run_state` merges every run folder created meanwhile. It happened in `1f2be699` | Mark the child's environment with an id, store it in the run's state, and merge only runs that carry it |
| 9 | Messages that mislead: `relink` without `--path` reports 0 ids and does not name the linked store; `ci` prints "[checks] failed" without a name; a `--title` with a type gets a second one. | tooling bug | Verified: `relink` gives 0 ids here and 21 with `--path`; `mini_ci_checks.run_steps`; `5c218939` #251. The user's own `relink --apply` failed (`376ba51b` #289); they had been given a command that is not on the PATH, and the exact error is unknown | Name the linked store and the full command; list the failed checks on the last line; drop a type prefix from `--title` |
| 10 | The audit missed user complaints. | tooling gap | Verified: it reported 3, and one of those (`b1dc1949` step 95) is an explanation. It missed `b1dc1949` #204 ("are these suggestions even presented for a reason?"), `01ceb211` #60 (the badge does not say "off") and #95 (it takes a while to appear) | Do not add more words. Print every typed answer and mid-session message in a short `USER SAID` list, and let the reader judge |
| 11 | Two non-failures are counted as fails. | tooling false positive | Verified: a call skipped by a pause (`ddc35994` step 87) and a safety denial (`64ac0dc6` step 248) | Count both as notes, as hook denials already are |
| 12 | Proposal noise: "Better approach" and "Options: /learn" lines are listed as proposals. | tooling false positive | Verified: 5 of the 6 extracted entries are such lines; one of the two "unadopted" ones was already built | Skip both labels |
| 13 | `LEARN_QUEUE.md` still lists gaps that are fixed. | tooling gap | Verified for two: the size test now names every oversized set (`3c62b3c`), and the extension now shows when a reload turned it off (`98c05ee`) | Let a gap be closed with the commit that fixed it, and hide closed ones |

**Token-waste ledger**

| Cost | Where | Avoidable? |
|---|---|---|
| Extra full runs: five in a stale clone, then a set stopped by two broken tests | `64ac0dc6` #360, #381 | Yes: run every test file that imports a changed helper first |
| Two extra verifier runs after doc trims removed required phrases | `5c218939` ledger; same in `6e2b104d` | Yes: run the size and eval tests together after a doc edit |
| One full run lost when the session was killed | `376ba51b` #207 | No |
| The same three failures described again by each session | `d98a49db`, `ddc35994`, `389c1b2a` | Yes: finding 1 |
| 43 M cached tokens in one session, 31 M in another | `64ac0dc6`, `376ba51b` | Partly: M6 had 8 tasks and M4 had 9; `init` now warns above 6 |

## Part 4. Telemetry sweep

- **Runs:** 421 in the catalog: 306 passed, 109 ended with exit 1 (this includes audits that found something), 6 killed, no timeout and nothing left running.
- **Traces:** 0. **Defects:** 0 active. **Working tree:** clean before this file.
- **Rules size:** `AGENTS.md` is 13,242 bytes of 24,000.
- **Plans:** no `ledger_lag`. 28 of 82 plans show drift, nearly all old commit ids; `plan-doctor` can repair 2 (`step_1_safety_net_and_baselines` M1, `step_3_structural_token_cuts` M3).
- **Roadmap:** `obs_projects_and_safe_data_master_roadmap` is at M2 of 6, which matches what was built.
- **Observations:** OBS-053 is resolved. 052, 054 and 056 are triaged and planned in the roadmap.
- **Hand-off:** 86 pending local items here, by the tool's count, exist only on this machine. `compile-pending --write --init` would save them in a plan. Many are likely stale (finding 13), so do that after the queue is cleaned.
- **`regress-audit --due`:** due. No full audit is recorded for this branch.

## Unadopted Agent Proposals (Not Yet in Any Plan)

| Proposal | From | Triage |
|---|---|---|
| `ci` names the check that stopped it | `64ac0dc6` | Promote: finding 9 |
| `verify` adopts only its own runs | `1f2be699` | Promote: finding 8 |
| Close a milestone cleanly while another session has uncommitted files in the folder | `64ac0dc6` | Add to `LEARN_QUEUE`: seen once; a separate worktree avoids it |
| Start the HUD before the page finishes loading | `01ceb211` | Add to `LEARN_QUEUE`: may clash with pages that load their own HUD |
| `ci --fast` reuse ignores a new Node version | `64ac0dc6` | Promote, small: add the Node version to the record |
| The line-ending check reads all tracked files | `e6bd8e52` | Dismiss: already built |

## What did we write down twice, and who reads each copy?

- **The GitHub failures:** three closing notes, one commit question and one scaffold. The user read them; the next session did not. `plan_engine.py next` should be the one place (finding 1).
- **Tool gaps:** in each plan's scaffold and again in `LEARN_QUEUE.md`. Only the queue is read later, and it is stale (finding 13).
- **Run order:** in two plan files as prose. Only people read it; the tool uses the numbers (finding 4).

## Proposed backlog (decision D1)

`.TODO/retro_15sess_1223_tooling_backlog.md`, three milestones, numbered in the order they run:

1. **Red branch first, and honest counts** (findings 1, 2, 3, 7).
2. **Clear tool messages and own runs only** (findings 4, 8, 9, and the Node version).
3. **Audit signals** (findings 10, 11, 12, 13).

Each fix starts with a failing test. The last milestone ends with `ci --fast`.

## Small follow-ups (each needs a yes)

- **5 ids in the linked store have two matches** (they cover OBS-001, 002, 005, 010, 011, 012, 013, 014 and 018). In each pair one match is on the current branch: `dcc3897`, `392bdb7`, `20e439d`, `648a83c`, `6a0865b`. Proposed: use those. OBS-017 and OBS-027 have no match and need a look by hand.
- **`plan-doctor --fix unreachable-sha`** for the 2 plans above.

## Decisions

- **D1.** Which part of the backlog to register.
- **D2.** Lint and types: install `ruff` and `mypy` in a git-ignored `.venv`, or leave them out.
- **D3.** Script edits of tracked files: keep the rule as text, block them with a hook, or relax the rule.
- **D4.** Coverage, recipe and open review. Proposed recipe change: read every user message in all audited sessions, since the audit's correction count was wrong again.
