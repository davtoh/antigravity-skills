# Learning Proposal: 13-session retro, adaptive retros and HUD milestones 1 to 6 (2026-12-16)

Sessions: c43ae93f, aa741009, e2657870, 17e0c28c, 756d152a, 0b0d803e, 641ced98, af6e1dc0, d8c1872a, 36d3dfe5, 4f722c8a,
24afa899, 793ac464 (Claude, all Opus 5.5). Nothing below is applied yet.
Every finding is `Verified` (checked against code, git or the audit in this session) unless marked `UNVERIFIED`.

## 1. Chronology

No session used subagents, re-read the same file three times, or edited one file in parallel. The audit flagged no user corrections.

| Session | Role | Steps | Fails | Commit |
| :-- | :-- | --: | --: | :-- |
| c43ae93f | 6-session retro, then shared results M1 | 39 | 0 (1 masked) | `89dbda8`, `9e3e00b` |
| aa741009 | Shared results M2 | 17 | 0 | `4db0bf5` |
| e2657870 | Shared results M3, then archive history questions | 22 | 0 | `6d74621` |
| 17e0c28c | Shared results M4 | 23 | 0 | `5b07f09` |
| 756d152a | Shared results M5 (plan complete) | 22 | 0 | `70f9dbd` |
| 0b0d803e | Observation audit, wrote `obs_hud_any_page_backlog` | 37 | 2 | none |
| 641ced98 | `/app-debugger`: two Windows CI failures on PR #15 | 20 | 0 (1 masked) | `e209f34`, `1ade40e` |
| af6e1dc0 | HUD M1, restored the missing plan from a stash | 29 | 0 | `8a43e41` |
| d8c1872a | HUD M2, access token | 17 | 0 | `22c26e9` |
| 36d3dfe5 | HUD M3, strict X.509 | 12 | 0 | `e035206` |
| 4f722c8a | HUD M4, file split | 15 | 1 | `e527046` |
| 24afa899 | HUD M5, host CSS | 21 | 1 | `b5ba739` |
| 793ac464 | HUD M6, unsaved card | 30 | 0 | `86fa869` |

### Prior retro closure

| Prior item | State |
| :-- | :-- |
| `retro-no-went-wrong` | Fixed: all six HUD milestones logged what went wrong and a better approach |
| `commit-hint-wrong-plan`, `commit-hint-premature-milestone-trailer` | Fixed: no findings on commits after `9e3e00b` |
| `commit-body-repeats-git` | Fixed in bodies, but the file list moved into the subject (finding 5) |
| `ledger-duplicates-plan`, `archive-looks-like-deletion` | Fixed: only `89dbda8`, made before the fix, is flagged |
| `zsh-var-command` | No occurrence in these sessions |
| `commit-hint-not-echoed` | **Recurring (ESCALATE)**: 0b0d803e, and it cost a plan file (finding 3) |
| `piped-verifier` | **Recurring**, but the hook stopped all 3 attempts |
| `plan-header-ledger-drift` | Open: `plan-doctor` proposes 8 header or ledger syncs |
| `plan-catch-all-milestone` | Open: `plan_layout_and_marking_plan` is still at 0/17 |

## 2. What went well

- One milestone per session: 12 to 30 steps each, one commit per milestone, and every handoff said what was not verified.
- Tests were written first and caught more than the plan listed: a hidden Cancel button (M5) and a module that exits on import (M1).
- M4 proved "no behavior change" by diffing the generated bundle before and after.
- M3 noticed its own security check was invalid (connection errors, not certificate errors) and reran it with a control case.
- 641ced98 replaced five copies of a fragile loop with one helper instead of patching only the failing test.

## 3. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | `plan_engine verify <slug>` ignores the `Verifier:` lines in this plan. The parser's validator rejects commands that start with `sh .../py.sh`, the launcher our own rule 10 requires, so it returns none. `verify` then reruns **the last command anyone verified**, possibly from another plan. Even when commands are found, it always takes the first in the plan, not the active milestone's. | tooling bug | `plan_parser.py` `_is_valid_verifier`; `plan_verify.py:245-248`; d8c1872a step 23 | A |
| 2 | The commit line `Verification: plan_engine.py verify <slug> (exit 0)` is fixed text. `advance` prints it even if nothing ran. All 11 milestone commits carry it. The six HUD milestones did run the right command with `--command`, but the commit names a different one, and running what it names can test the wrong thing. c43ae93f reported this and it was not fixed. | tooling bug | `plan_commit_hint.py:41,72` | A |
| 3 | 0b0d803e wrote a 15-milestone plan and ended without a commit hint. The file was stashed before a branch switch, and the next session found only its ledger. `status` said "No active or discovered plan" instead of naming the missing file. | agent mistake + tooling bug | 0b0d803e `has_commit_hint: false`; `plan_engine.py:112` | D |
| 4 | 7 of the 9 failed local CI runs in this period stopped at stage 2, the generated block in `ARCHITECTURE.md`. The fix is always the same command. Agents wrote "run arch_block first" as a lesson in M2, M4 and M6, and it kept happening. | tooling bug | `.diagnostics/runs/`, 2026-12-15 19:19 to 2026-12-16 16:55 | B |
| 5 | `commit-hint` without `--title` builds the subject from file names: "update test_observation_cdp_capture, ... and 2 more". 641ced98 said a clearer subject existed, but the poor one was committed twice. | tooling bug | `e209f34`, `1ade40e`; `commit_hint.py:80` | D |
| 6 | All 7 active "HIGH" defects are false alarms. Three are methods inherited from a standard-library class, three are attributes set in a tuple assignment (`self.calls, self.box = ...`), and one was already called a false positive in the last retro. A list that is always wrong gets ignored. | tooling false positive | `cross_module_rules.py:66-92`; DEFECT-001, 003 to 008 | C |
| 7 | Flag names are looked up again every session: about 33 `--help` calls across 10 of the 13 sessions. All six HUD sessions ran `--help` before `verify`, `advance` or `retrospective`. | tooling friction | bounded scan of commands | A |
| 8 | `learning_proposal_claude_12sess_1211.md` was deleted in `78c36bc` and is still not in the archive. e2657870 found this and offered to restore it. | open loose end | `git log --all -- '*12sess_1211.md'` | D |
| 9 | M3 to M6 retros have no step count, so their grades cannot be checked. The session id is available in `$CLAUDE_CODE_SESSION_ID`. | tooling gap | `LEARNING_SCAFFOLD.md`, Retrospective integrity | A |

Hook denials: all 3 were correct. e2657870 piped `verify --help`; 0b0d803e and af6e1dc0 piped `diagnose.py audit` into `head`.
Blocking `--help` is harmless but stricter than the rule needs.

`UNVERIFIED`: whether the masked failures at c43ae93f step 79 and 641ced98 step 31 are real.

### Token-waste ledger

About 37M cached tokens read and 519k written across the 13 sessions.

| Where | Waste |
| :-- | :-- |
| Failed CI on the generated block | 7 runs, each followed by a regenerate and a rerun |
| CLI help lookups | about 33 calls |
| Outputs too large to show | 12, in 8 sessions; 793ac464 had to read the files again one by one |
| Recovering the stashed plan | part of af6e1dc0 |

## 4. Open risks outside the skills code

- **The sidecar is still open to any website.** `sidecar.py` echoes back whatever origin asks and has no token check, and
  `hud-loader.js` sends no token. HUD M2 only protects it once that separate repo is updated. Stop it when not in use.
- **M1 to M6 have never run on Windows or Linux.** The branch is 6 commits ahead of its remote. PR #15 is green, but only for
  `1ade40e`. The last unpushed stretch hid two Windows-visible failures until the push.
- **`ruff` and `mypy` have not run locally in any session**, because they are not installed for this Python.

## 5. What did we write down twice, and who reads each copy?

| Information | Copies | Readers |
| :-- | :-- | :-- |
| The verifier for a milestone | The plan's `Verifier:` line, `--command` typed by hand, the commit trailer | The plan line is read by no tool, and the trailer is wrong. Fix A leaves one source |
| "Run arch_block before CI" | Retros for M2, M4, M6 and the learn queue | Nobody acted on it. Fix B removes the need |
| Plan status | Plan header and local ledger | 8 plans disagree. `plan-doctor --fix header-sync` clears them |

## 6. Coverage: did the automated checks catch everything?

No. These are the gaps found by reading beyond the audit:

| Gap | Why it was missed | Proposed check |
| :-- | :-- | :-- |
| `/app-debugger` sessions with no `debug-retro` | For Claude, `has_debug_retro` is true in all 13 sessions, because the skill text itself mentions `/app-debugger`. 641ced98 logged none. `is_debug_session` is never set for Claude | Count only a real `debug-retro` command; set `is_debug_session` from the typed slash command |
| The commit of d8c1872a was not checked | It was made 39 minutes after the last step; the window is 30 | Also match commits through `Plan-Milestone` when the session advanced that milestone |
| Wrong verification text in commits | No rule reads the `Verification:` line | Flag a trailer whose command does not match a recorded run |
| File names used as a commit subject | Only body bullets are checked | Extend `file-list-body` to the subject |
| Unpushed work | Not in the recipe | Report commits ahead of the remote, and the last CI result |

## 7. Proposed changes

**A. One source for verification (findings 1, 2, 7, 9)**
- The parser accepts the `sh .../py.sh` launcher and keeps each milestone's `Verifier:` line. `verify <slug>` runs the active milestone's command. If there is none, it
  stops and asks for `--command` instead of reusing the last one.
- `verify` records the command and result for that milestone. `advance` writes that command into the commit, or
  `Verification: not run` when there is no passing record.
- `next` prints the ready-to-run `verify`, `advance` and `retrospective` commands for the milestone.
- `retrospective` fills in steps from `$CLAUDE_CODE_SESSION_ID` when `--steps` and `--cid` are missing.

**B. CI refreshes the generated block (finding 4)**
- Local `diagnose.py ci` rewrites the block when it is stale, says so, and continues. On GitHub it stays a strict check.

**C. Scanner false alarms (finding 6)**
- Recognise tuple assignments to `self`. Treat a class with a base that cannot be found in the scanned files as dynamic.
- Dismiss DEFECT-001 with its reason, and rescan.

**D. Small fixes (findings 3, 5, 8)**
- `status` names the missing plan path when only its ledger exists, and checks git stashes for it.
- `init` prints a commit hint for the new plan file, so it is committed before any branch switch.
- `commit-hint` asks for `--title` instead of building a subject from file names.
- Restore `learning_proposal_claude_12sess_1211.md` into `.TODO/archive/`, and run `plan-doctor --fix header-sync`.

**E. Retro checks** from section 6.

## 8. Order of work

A first, because HUD M7 to M15 depend on `verify` and on truthful commits, then B. C, D and E can follow. If approved, this
becomes one registered backlog, one commit per letter, done before HUD M7.

## 9. Decisions (2026-12-16)

1. **A and B:** before HUD M7.
2. **Small fixes (C and D):** all four.
3. **Retro checks (E):** all five.
4. **Stashed plan:** no recovery or amend needed. `8a43e41` already holds the full plan; against the stash it differs only by
   ticked boxes and two added notes (M1 scope, M8 "check first"). `stash@{0}` holds nothing else.
5. **M1 to M6 re-check:** the code for all 19 tasks was read against the plan wording, and both verifiers were rerun on `86fa869`
   (25 audit tests, 252 observation tests, none skipped, macOS). No missing task found. Still open: Windows, Linux, a live page
   and the sidecar change.
