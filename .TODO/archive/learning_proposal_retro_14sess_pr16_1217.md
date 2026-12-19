# Learning proposal: why PR #16's red CI was not caught (14 sessions, 2026-12-17)

Scope: 14 Claude sessions of 2026-12-16, 20 commits (`868b544..085a526`), PR #16. Nothing here is applied; every fix waits for a decision.

## Answer

CI was red for two unrelated reasons. One was seen locally and passed over; the other could not show up on this Mac.

| # | Failing job | Cause | Introduced | Could we have seen it locally? |
| :-- | :-- | :-- | :-- | :-- |
| A | Integrity (Linux + Windows), pull_request run `49944156550` | `cmd_status()` and `cmd_next()` in `plan_engine.py` are 41 lines, limit 40 | `453c63c` (`cmd_next`), `dbf1185` (`cmd_status`) | Yes. `regress-audit` printed both in 3 sessions |
| B | Unit tests (Linux + Windows), push run `49943923185` | `test_live_state_renders_like_static_markup`, case "multiple select" | `0a9a1ef` (the test is new there) | No. It passes on macOS |

Five gaps let them through:

1. **Local CI is not GitHub CI.** `diagnose.py ci --fast` runs the validator, two record checks and the tests. It never runs the `regress-audit` step that GitHub runs, so "ci exit 0" was true and still not enough.
2. **Two rulers for one rule.** `audit` ignores blank and comment lines; `regress-audit` counts every line. At 41 raw lines `audit` says PASS and CI says fail. Session 0007070b ran `audit` on that very file and got PASS.
3. **The warning came at the wrong moment and was easy to dismiss.** Only `commit-hint` runs the gate; `advance`, which produces milestone commits, does not. So it first appeared on plan-only commits, where ae272cd7, adb5085c and 6cb35ddf each said correctly that it was not from their milestone. Each told the user to look before merging; none fixed it or recorded it as a defect.
4. **No push for 20 commits.** The previous push was `1ade40e` (2026-12-15 23:20 UTC); the next was 2026-12-17 00:42 UTC, after all the work. GitHub never saw the commits one by one.
5. **No local Linux or Windows check for browser tests.** `ci --linux` uses `python:3.12-slim` with no Chrome configured, so these tests would skip there. Docker was also not running.

## Part 1. Chronology and closure of earlier retros

- Retro 13sess_1216 already recorded that an unpushed stretch "hid two Windows-visible failures until the push". Its fix was a reporting rule for retrospectives, which runs too late. **Recurring (ESCALATE).**
- The regress gate has failed PR runs before: branch -4 (`48134186096`, `48140868293`) and branch -5 (`48916578000`, `48925231237`), each after a green push run for the same commit. **Recurring (ESCALATE).**
- Windows-only browser test failures also hit `49662262048` and `49668668385`. **Recurring (ESCALATE).**
- Unpushed now: 0 commits. Last CI result: failure.
- Sessions: 4 on Sonnet (dd983e0e, a81e4bd4, 0007070b, 10260b12), 10 on Opus; 345 audited steps, 5 command failures, 0 subagents, 0 duplicate reads, 1 user correction (6cb35ddf, about a live check).
- Commit records: 20 checked, 0 problems.

## Part 2. What went well

- Full local CI runs ended green, so the red result came from what local CI does not cover, not from skipped tests.
- The new form test has a guard, "the case must be visible, or it proves nothing". That guard is what caught problem B.
- All 5 hook denials were correct: 4 piped commands (10260b12, 2890c660, 084791f4, d47515df) and 1 command kept in a shell variable (a81e4bd4).
- Commit records are clean after the 13-session fixes.

## Part 2. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | `ci --fast` omits a step GitHub runs | tooling bug | `mini_ci_detect.py:271-275` vs `ci.yml` | D2 |
| 2 | `audit` and `regress-audit` count function lines differently | tooling bug | `static_auditor.py:203-211`, `regress_checks.py:178` | D1 |
| 3 | Gate findings reported but never fixed or recorded | agent mistake, helped by tooling | ae272cd7, adb5085c, 6cb35ddf closing messages | D3 |
| 4 | `advance` never runs the gate | tooling bug | no `regress-audit` call in `frontier-architect/scripts/` | D2 |
| 5 | 20 commits without a push | process gap | run list: none between `1ade40e` and `085a526` | D3 |
| 6 | Form test starts Chrome with `--hide-scrollbars` | tooling bug (test setup) | `test_observation_hud_capture_xml.py:49`; experiment below | D1 |
| 7 | A captured scroll box shrinks by its scrollbar width | real product bug | experiment below | D1 |
| 8 | PRs not based on `main` skip the regress gate | tooling bug | `ci.yml`: `pull_request: branches: [main]`; #16 now targets `feature/tools-and-planning` | D2 |

### Problem B, tested on this Mac

`--hide-scrollbars` hides scrollbars in the page, but the capture is drawn as an SVG image that still draws them. The list is measured without a scrollbar and drawn with one, so only the scrollbar fits and both images come out the same. The PNGs in the CI log show exactly that. Space-taking scrollbars were simulated with CSS:

| Scrollbars | `--hide-scrollbars` | List width | "a" and "c" images differ |
| :-- | :-- | :-- | :-- |
| macOS default | yes | 13px | yes (why it passes here) |
| space-taking | yes | 13px | **no** (same as CI) |
| space-taking | no | 28px | yes |

Finding 7 came from the same run without the flag: a 60px `overflow-y: scroll` box has a computed width of 45px, is drawn 45px wide and clips its text. Real pages on Windows, Linux, or a Mac set to always show scrollbars should be affected.

### Token waste vs effective work

Waste was low inside the sessions. The avoidable cost is this follow-up and the three `regress-audit` runs whose findings led to no action.

## Part 3. Telemetry

- Traces: 0. Active observations in this repo: 0. Uncommitted files before this proposal: none.
- Recent runs: the failed ones were followed by passing runs; no timeouts in the last 15.
- `AGENTS.md`: 10,059 of 24,000 bytes, so there is room for a rule.

## Part 4. Plan granularity

Sessions were small (12 to 46 steps), mostly one milestone each. Splitting is not the problem. The gap is that no milestone owns the health of the whole branch.

## Part 5. What did we write down twice, and who reads each copy?

- **The CI step list**, in `ci.yml` and `mini_ci_detect.py`. GitHub reads one, agents read the other, and they differ. This caused gap 1.
- **The 40-line rule**, in two counters. This caused gap 2.

## Decisions

### D1. Turn this PR green

- Make `regress-audit` use the `audit` counter (blank and comment lines are free). Both functions then pass without edits. This loosens the CI rule slightly; the alternative is to keep the strict count everywhere and trim both functions.
- Remove `--hide-scrollbars` from the form test's Chrome, and add a test with forced space-taking scrollbars so a Mac catches this class too.
- Fix finding 7 in the capture code, with its own test.

### D2. Make local CI match GitHub (the permanent check)

- `ci --fast` runs `regress-audit --no-tests` whenever `ci.yml` does, plus a test that fails if `ci.yml` gains a step local CI lacks.
- `advance` runs the same gate and prints the findings themselves.
- `ci.yml`: run the pull_request job for every base branch, not only `main`.

### D3. Stop findings and commits from piling up unseen

- Gate output names the commit that introduced each finding. "Not from this milestone" then needs a fix or a recorded defect.
- `advance` and `commit-hint` print how many commits GitHub has not checked and the last CI result, and suggest a push at 5 or more. They never push.

## Outcome (user decisions, 2026-12-17)

- **D1:** share one counter; fix the form test and the scroll box bug.
- **D2:** full parity, but the slow run is kept for stable points such as finishing a plan. Each milestone gets only the checks of about 10 seconds.
- **D3:** both reminders.
- **Open review:** plan first. Work is in `.TODO/ci_parity_and_tiers_backlog.md`; no code was changed.

## Verified

- Both CI failures, read from the GitHub logs; failure A reproduced locally with CI's own command (exit 1), also against the PR's current base.
- The commit that introduced each failure; the scrollbar experiment; the form tests passing on this Mac.
- The "1 test removed" finding is harmless: `e945e59` merged the two recipes and replaced `test_both_recipes_have_five_parts` with a test of the merged file.

## Not verified

- The test fix on real Linux or Windows: scrollbars were simulated, so only a CI run proves it.
- Finding 7 on a real Windows or Linux page.
- The "more skips than main" half of the full `regress-audit` finding (GitHub does not run that part).
