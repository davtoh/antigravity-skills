# Learning proposal: 30 sessions, 2026-12-18 to 2026-12-22

Scope: 30 Claude sessions, `6740569d` to `f78d1588`, 2026-12-18 14:28Z to 2026-12-22 20:06Z. `hiatus` in the request was read as the break between 12-18 23:35Z and 12-21 14:50Z (12 sessions before it, 18 after).
Evidence: `transcript-audit` (table and `--json`), `retro-history`, clipped step digests read by ten Sonnet readers, git, `gh run`, and probes run on the current code. `#n` is the record number in a session's digest. **Verified** means it was reproduced or read in current code, git or CI. **Reported** means a reader saw it in the digest and it was not checked again.

Decided on 2026-12-22; see "Decisions" at the end. No tool code was changed by this retrospective.

## Answer

The work landed: 12 audited fails in 30 sessions, no session over 120 steps, a commit for every milestone. Five problems remain:

1. **A leak check says "clean" when it is not** (Verified). `leak-scan --range` skips merge commits. A private term added in a merge passed; `--net` found it.
2. **Local green did not mean green.** Three commits landed with broken tests that a narrow verifier did not run, and the branch failed on Windows twice.
3. **`verify` stops the observation suite at 180 s.** The suite takes 230 to 320 s one test after another, and about 95 s in parallel parts. Five sessions lost a run to this after the last timeout fix.
4. **Rewriting the branch breaks recorded links.** None of the 20 commit ids found in the observation store is on the current branch: 15 are on no branch and 5 only on older local branches.
5. **Saved shell rules are not followed.** Heredoc and `sed -i` edits appear in up to 22 of 30 sessions (text search, which also counts scratch files), and no hook stops them.

## Part 1. Chronology and closure

| Period | Sessions | Steps avg | Fails avg | Output tokens avg | Work |
|---|---:|---:|---:|---:|---|
| Before the break | 12 | 49.8 | 0.25 | 51 k | 19-session retro, leak guard, history rewrite, CDP sweep, HUD roadmap plan |
| After the break | 18 | 64.1 | 0.50 | 118 k | commit-hint rewrite, HUD roadmap M1 to M4, faithful shots, shot viewer, regress-audit |

Models: Opus 5.5 until 12-21 20:24Z, Opus 5.6 after; Sonnet 5.5 in `7ac91393`, `3d602f87`, `07cfdebe`. The rise in tokens comes with a harder kind of work (browser extension, live checks) and a model change, so no cause is claimed.

| cid | Role | Steps | Fails |
|---|---|---:|---:|
| 6740569d | retrospective of 19 sessions | 45 | 1 |
| 9d256a93 | 19sess M1, leak guard | 77 | 1 |
| 5db824fd | 19sess M2, scrub files | 111 | 0 |
| 8665490f | 19sess M3, SHAs after rewrites | 46 | 0 |
| df5c0763 | 19sess M4, honest audit counts | 48 | 0 |
| cf059d07 | 19sess M5, then a CDP backlog | 64 | 0 |
| 5a54f6bd | CDP sweep backlog | 42 | 0 |
| 985dd995 | rewrite of three PR branches | 42 | 0 |
| 7ac91393 / 3d602f87 / 07cfdebe | leak-scan M1 / M2 / M3 (Sonnet) | 17 / 32 / 41 | 0 / 0 / 1 |
| 093ae6c8 | observation audit, HUD roadmap plan | 32 | 0 |
| 496074b6 | diagnose and plan the commit hint | 23 | 0 |
| fcc0fedf / d7cd7784 / baa55b2f | commit-hint M1 / M2 / M3 | 60 / 66 / 112 | 0 / 0 / 1 |
| d64de8b7 / 0c2ce737 / 4e6b5081 | safe shots M1 / M2 / M3 | 63 / 81 / 104 | 0 |
| 81fe2ed5 / cd80e22a / 7314f7e7 | HUD roadmap M2 / M3 / M4 | 98 / 36 / 120 | 3 / 0 / 0 |
| 871d54f4 | observation audit, faithful shots plan | 42 | 2 |
| 37a61e23 / b72bf6ce / a0f926a7 | faithful shots M1 / M2 / M3 | 20 / 19 / 99 | 0 |
| 1e0d53f5 / 7389f5c5 / 8e8b39c9 | shot viewer M1 / M2 / M3 | 19 / 34 / 81 | 0 / 0 / 2 |
| f78d1588 | regress-audit, then its 3-milestone backlog | 76 | 1 |

**Push and CI (Verified).** `feature/tools-and-planning-6` has no upstream, but its head `69f3edc` is on GitHub as `-5`. On that same commit the push run `51157314236` failed on Windows and the pull-request run `51157329282` passed. The earlier head `07e1094` failed both runs. The store repository has 2 commits and no remote.

**Earlier findings**

| Tag | Now | Evidence |
|---|---|---|
| `single-session-bloat` | **Fixed here** | none above 120 steps; the largest is `7314f7e7` at exactly 120 |
| `commit-hint-paste-error` | **Fixed** after `9fe9aed` | last bad block: `3d602f87` #79, before the fix |
| `verify-timeout-orphan-run` | **Recurring (ESCALATE)** | `0c2ce737` #143, `4e6b5081` #66, `81fe2ed5` #203, `a0f926a7` #96, `7389f5c5` (ledger). The last fix covered `ci --fast` only |
| `proposal-extractor-noise` | **Recurring (ESCALATE)** | 5 of 11 "unadopted proposals" are "Went well" or "Went wrong" notes |
| `unpushed-commits-hide-ci` | **Recurring (ESCALATE)** | 9 to 15 unpushed commits were reported in `7314f7e7`, `871d54f4`, `a0f926a7`, `1e0d53f5`; Windows was red after the push |
| `debug-retro-missing`, `celery-bind-signature-fp` | No evidence | no `/app-debugger` session and no Celery code here |
| `parent-cwd-tooling-friction`, `retro-commit-cross-repo-misattribution`, `scan-timeout-slowness` | Not seen | |

Next: /frontier-architect regress-audit

## Part 2. What went well

- **An independent reviewer before the commit found real defects** in `d64de8b7` (3), `0c2ce737` (1), `81fe2ed5` (2) and `cd80e22a` (4, one a privacy leak), after hundreds of tests had passed. The later milestones of the same area ran without one.
- **Tests written first against unfixed code** in `37a61e23`, `b72bf6ce`, `1e0d53f5`, `7389f5c5`.
- **Reproducing before asking again:** `a0f926a7` #216 to #221 and `7389f5c5` #79.
- **Dry runs on real data:** `8665490f` #105 caught a repair that would have pointed three milestones at one commit.
- **Your question turned into tracked work:** `cf059d07` #139 found a recommendation that was in no plan, and registered it.

## Part 3. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | `leak-scan --range` misses text added in a merge commit | tooling bug | **Verified**, scratch repository: per-commit exit 0 "clean", `--net` exit 1. `leak_scan.py:118`; `leak_rewrite.py:56` has the same flag. From `7ac91393`, which claimed merges were covered (#43) | Scan what each merge itself changed; same in the rewrite kit; test with a term added in a merge |
| 2 | A commit landed with a failing eval test | agent mistake + tooling gap | Reported: eval added after `advance`, only Checks rerun (`9d256a93` #195 to #200), found by `5db824fd` #234 | Checks run the fast contract tests (evals, CI parity, token baseline) when their inputs change |
| 3 | `leak_identity.py` broke 4 tests in another skill | tooling gap | Reported: `3d602f87` #47, #64; fixed in `a7b7d53` | `verify` also names test files, in any skill, that mention a changed module |
| 4 | Contract failures found only by the long run | tooling gap | Reported: CI parity `cf059d07` #104, token baseline `baa55b2f` #203 and `f78d1588` #171 | Same as 2. The token test should list every oversized set, not stop at the first |
| 5 | Windows timing test is flaky | real bug, in the test | **Verified**: `test_observation_record_timing.py:152` expects the 150 ms script to be the slowest step; on Windows the request was. Same commit passed in the other run | Hold the fixture's request to a known short time, or assert the script entry without requiring it to be slowest |
| 6 | 180 s `verify` default | tooling bug | **Verified**: `plan_verify.py:264` | Take the limit from the last passing run of that verifier, with a floor of 600 s |
| 7 | Suites run one test after another | tooling gap | Reported: 95 s in parallel parts (`a0f926a7`), 2,216 tests in 99 s (`8e8b39c9` #141), against 7 to 8 min per full run (`f78d1588`). Four sessions wrote their own splitter | `ci --fast` and `verify` run test files in parallel parts and print one total |
| 8 | A failed background run is reported as exit 0 | agent mistake | Reported: a trailing `echo "exit $?"` in `cf059d07` #94, `81fe2ed5` #161, `baa55b2f` #188, `5db824fd` #185. In `81fe2ed5` #194 the agent said a timed-out run had passed | Hook denies it for background verifiers and suggests a form that keeps the exit code |
| 9 | The piped-verifier hook blocks harmless commands | tooling false positive | **Verified**: denies `verify --help \| tail` and a command that only has "unittest" inside a quoted argument. `cf059d07` #167, `cd80e22a` #72, `a0f926a7` #114, and once in this retrospective | Ignore `--help` and text inside quoted arguments |
| 10 | Observation links point to commits that are not on the current branch | tooling gap | **Verified**: 20 of 20 ids; 15 of them are on no branch | Repair by commit subject, as `plan-doctor --fix unreachable-sha` does for plans |
| 11 | Old ledger drift fails the next session's Checks | tooling bug | Reported: `5a54f6bd` #48 to #100 (3 full runs), `07cfdebe` #105, `d7cd7784` #153 then `baa55b2f` #192 | `plan_layout_and_marking_plan` M2 (renumbered on 2026-12-22) |
| 12 | Master ledger export goes stale after `retrospective` | tooling bug | Code read: `plan_cli_helpers.py:44` exports only the command's own plan. `4e6b5081` #282 | Export the parent plan as well |
| 13 | `commit-hint --verify` drops the message saved by `advance` and overwrites it | tooling bug | Code read: `commit_hint.py:192` to `202`. `a0f926a7` #169 to #181 rebuilt it with a script | With a saved plan message, `--verify` and `--why` change only their own lines |
| 14 | `AGENTS.md` §5 and the adapter tell Claude to add a trailer; you said no | documentation conflict | **Verified**: `AGENTS.md:111`, `claude-adapter.md:25`; your decision in `4e6b5081` #300 | Remove the trailer from both |
| 15 | Baseline shows "0 passed" after a full run | tooling bug | **Verified** in `.frontier/state.json`. The count parser itself works on normal output | Pass the total from `ci` to `verify` |
| 16 | `retrospective --tri` keeps only the last value | tooling bug | **Verified**: `plan_cli_retro.py:32`; `fcc0fedf` #167 | Accept it more than once |
| 17 | The audit says PASS while `ruff` and `mypy` never run | tooling gap | **Verified**: neither is installed. Reported as skipped in about 15 sessions (text search) | Say "PASS (lint and types not run)"; install both in a `.venv` |
| 18 | The transcript audit missed most of your complaints | tooling bug | 1 correction found. Readers found more: `5a54f6bd` #106, `0c2ce737` #208, `7314f7e7` #147, `7389f5c5` #70, `8e8b39c9` #117 | Add these as calibration cases in `transcript_cues.py` |
| 19 | The HUD goes off silently after an extension reload | real product bug | **Verified** in the printed steps: they do not say to click the icon again. `7389f5c5` #70 | Show a message or badge, and add the click to the steps |
| 20 | UI marked done without a look in a real browser | agent mistake | Reported: `81fe2ed5` #268, `cd80e22a` #87; the invisible checkboxes and lost web fonts were found by you | A plan that changes the UI has its live check in the same milestone |

### Where the time went

| Cost | Amount |
|---|---|
| Waiting for your answers | about 5.1 h in 30 sessions, mostly live checks and breaks |
| Tool time | about 2.7 h; long observation suites are the largest part |
| Runs lost to the 180 s limit | 6 sessions, 3 min each plus the rerun |
| Live checks that could not work | about 6 min (`7389f5c5`, missing click) and 27 min (`8e8b39c9`, wrong folder) |
| Finding failures again because the log was deleted | about 15 min (`f78d1588`); already fixed in `9b0bbdc` |

## Part 4. Telemetry sweep

- Runs: no orphans in the last 15. One `exit=143` was a run stopped on purpose, and two `exit=1` are ordinary failures.
- Runtime traces: 0. Defect scan: 1 active, `DEFECT-001`, a likely **false positive**: `read` in `commit_audience.py:66` is a parameter holding `input`, not the module's own function.
- Hook denials: 5. Correct: `093ae6c8` #48. False positives: `cf059d07`, `cd80e22a`, `a0f926a7`. `985dd995` #120 was reported as correct, but the current hook allows a piped `leak-scan`; the same command also ran a quoted `unittest`, so it is probably a fourth false positive.
- `AGENTS.md` is 12,711 bytes of the 24,000 allowed.
- Branches: `-strengthening-4` is 12 commits ahead of its remote and `-strengthening-5` is 23 ahead. UNVERIFIED whether that work reached GitHub under other commit ids.

## Unadopted Agent Proposals (Not Yet in Any Plan)

| Proposal | Source | Suggestion |
|---|---|---|
| Parallel test parts | `a0f926a7`, `1e0d53f5` | Promote (matrix 7) |
| `--tri` keeps the last value | `fcc0fedf` | Promote (matrix 16) |
| CI steps that read `.frontier/plans` must skip when it is absent | `df5c0763` | Dismiss: already done in the code that raised it |
| A per-type limit applies only when the shared limit is full | `81fe2ed5` | Dismiss: fixed and tested there |
| Clean a script address as a whole, not by matching full URLs | `cd80e22a` | Dismiss: fixed and tested there |
| Alternate old and new runs when timing | `37a61e23` | Add to `LEARN_QUEUE` |
| Backlog items are not ticked by `advance` | `5a54f6bd` #119 | Covered by `plan_layout_and_marking_plan` M1 (renumbered) |
| Missing M3 retrospective for the leak-scan plan | `07cfdebe` #102 | Dismiss: this document covers it |
| Click step after an extension reload | `7389f5c5` #98 | Promote (matrix 19) |
| Record drops events without saying so | `a0f926a7` #245 | Already OBS-052 |

The remaining audit entries are the 5 "Went well" and "Went wrong" notes.

**What did we write down twice, and who reads each copy?**
- The trailer rule: `AGENTS.md` and the adapter say yes, memory says no. Agents read all three.
- The shell-edit rule: memory only. It says the hooks enforce it, and they do not.
- Extension install steps: printed by the command and in the store README. Both leave out the click.

## Proposed plan: `retro_30sess_1222_tooling_backlog`

| Milestone | Matrix | Contents |
|---|---|---|
| M1 Safety and red CI | 1, 5 | merge commits in `leak-scan` and the rewrite kit; the Windows timing test |
| M2 Fast and honest verification | 2, 3, 4, 6, 7, 15 | time limit, parallel parts, contract tests in Checks, tests named by module, real counts |
| M3 Hook and commit hint | 8, 9, 13, 14 | hook precision, exit codes, saved message, trailer rule |
| M4 Links and audit signals | 10, 12, 16, 17, 18 | observation links, parent export, `--tri`, audit wording, correction cues, proposal noise |
| M5 HUD after a reload | 19 | visible message and complete steps, with a live check |

Parallel parts need care: browser tests can fail under load. The number of parts should be limited, and a failed part should run again alone and be reported as flaky, never hidden.

Matrix 11 stays in `plan_layout_and_marking_plan`. Matrix 20 is one line in `plan-contracts.md`, added in M5.

## Decisions

| # | Question | Decision |
|---|---|---|
| D1 | Which milestones to register | All five, M1 first: `.TODO/retro_30sess_1222_tooling_backlog.md` |
| D2 | The shell-edit rule | Relaxed with care, after weighing line endings and blank lines as the user asked. Scratch files are free; tracked files keep the edit tools. Checks will flag a changed file with the wrong line endings (backlog M3). Blank lines are safe: the budgets count code lines only |
| D3 | The older `plan_layout_and_marking_plan` (0/17) | Checked against the code and rewritten to 4 milestones. Its first two run right after M1 |
| D4 | What this retrospective's recipe missed | Both checks added to `retrospective-recipe.md`: read the user's messages, and compare push and pull-request CI on the same commit |

## Not verified

- Findings marked Reported come from clipped digests; long outputs were cut.
- The full test suites were not run. After the recipe edit only its own tests, the evals, the token baseline and `ci --checks` ran.
- The cause of the Windows failure is inferred from the assertion and the fixture, not reproduced on Windows.
- Whether the 20 stale commit ids can all be matched by subject was not tried.
