# Learning proposal: 19 sessions, 2026-12-17 (CI parity → observation trust roadmap → step 5)

Scope: 19 Claude sessions, 2026-12-17 14:52Z to 2026-12-18 00:20Z (`e80990da` … `e6f6f3df`; the last id was given as `…7aaw` and read as `e6f6f3df-cb69-40e9-80fc-dd772c78a7aa`).
Evidence: `diagnose.py transcript-audit --vendor claude` (table and `--json`), `retro-history trend|issues`, branch reflogs, `gh run list`, `gh run view 50198825441 --log-failed`. No session `.jsonl` was opened.

## Answer

The work itself went well: 2 plans and a 5-step master roadmap closed, every session echoed a commit hint, and the commit checks found nothing wrong. **There are three problems:**

1. **PR "part 3" is red on GitHub and no session saw it.** `test_pseudo_element_with_a_variable_is_painted_and_other_rules_are_not_carried` fails on ubuntu-latest. Local `ci --fast` passed on macOS (run `20261218-001706`, exit 0). The PR's CI ran at 01:15Z, after the last audited session ended.
2. **The ledger points at commits that no branch contains.** The 13 milestone commits were made on `feature/tools-and-planning-2` and then `-2` was reset to `origin`. `-3` was created from `origin/feature/tools-and-planning-3`, which holds the same changes under new SHAs. Every milestone SHA the ledger recorded (`152885b`, `c361f56`, `40a3da3`, …) is now dangling and `git gc` will prune it. `status`, `plan-status` and `reconcile` do not report this.
3. **The CI fixes live on the other branch.** `096886f` (pushed) and `46ca520` (**not pushed**, `-2` is ahead by 1) are not in `-3`, so part 3 does not have them.

## Part 1. Chronology and closure of earlier retros

| Start (Z) | cid | Role | Steps | Fails | Subagents | Notes |
|---|---|---|---:|---:|---:|---|
| 12-17 14:52 | e80990da | retrospective of PR 16 (previous retro) | 36 | 0 (+2 masked) | 0 | wrote `learning_proposal_retro_14sess_pr16_1217.md` |
| 15:19 | 85a44bc0 | continue ci_parity M1 | 20 | 0 | 0 | |
| 15:29 | 211b76a9 | continue ci_parity (Sonnet) | 19 | 0 | 0 | only Sonnet session |
| 15:35 | 485ad26b | direct command / ci_parity | 21 | 0 | 0 | CDP live→headless fallback |
| 15:49 | 26ad1aee | continue ci_parity | 19 | 0 | 0 | |
| 15:56 | 8834688a | continue ci_parity M4–M5 | 40 | 1 | 0 | 1 hook deny, 1 user rejection |
| 16:19 | 3a7650cf | `/frontier-architect audit` observations | 29 | 0 | 0 | 1 hook deny (piped) |
| 17:39 | d43ee00d | `/app-debugger` CI failures | 53 | 2 (+2 masked) | 0 | **no `debug-retro`** |
| 17:55 | 9ab2981e | continue step_1 identity | 22 | 0 | 0 | 1 hook deny |
| 18:14 | fb2809e3 | continue step_1 identity | **89** | 0 | 1 | 31 M cache read, 346 k output; 1 hook deny; CDP fallback |
| 19:54 | f7f12ce6 | continue master roadmap (step 3) | 28 | 1 | 0 | |
| 20:47 | 43af6c13 | continue master roadmap | 30 | 1 | 0 | 1 hook deny, TimeoutError |
| 21:13 | 8cef9242 | continue step_3 | 25 | 0 | 0 | 1 hook deny |
| 21:45 | 7aaf01a9 | continue step_3 (host-app live check) | 71 | 2 | 0 | 7 AskUserQuestion |
| 22:45 | 55333d1e | continue master roadmap M4 | 61 | 0 | 1 | |
| 23:14 | e8c6da09 | continue master roadmap → step 5 | 39 | 0 | 2 | |
| 23:30 | b8bd761f | continue step_5 M1 | 35 | 0 | 1 | |
| 23:40 | 498823a4 | continue step_5 M2–M3 | 78 | 0 | 1 | 18 edits, 12.7 M cache read |
| 23:57 | e6f6f3df | continue step_5 M4 (live check) | 48 | 0 | 0 | |

Models: Opus 5.5 in 18 sessions, Sonnet 5.5 in 1. Corrections: 0. Workflow redirects: 0. Parallel same-file edits: 0. Duplicate reads: 1 (498823a4).

**Push and CI state (Verified):** `-3` is level with origin, and its last PR run `50198825441` **failed**. `-2` is ahead by 1 (`46ca520` not pushed), and its last runs `50227522266` and `50227514907` **passed**. The CI fix commit `096886f` has the subject `fix: CI failing`, with no scope and no `Verification:` line. UNVERIFIED: whether an audited session wrote it; it was committed at 04:49Z, after they had all ended.

**Prior-retro closure** (`learning_proposal_retro_14sess_pr16_1217.md`, D1–D3):

| Prior finding | Status |
|---|---|
| `ci --fast` misses a GitHub step (`local-ci-missing-github-step`) | **Fixed** (ci_parity M3), but a new gap appeared: same steps, different Chrome (Problem 1) |
| audit vs regress-audit line counts (`budget-counter-mismatch`) | Fixed (ci_parity M1–M3). No recurrence in these sessions |
| gate findings never recorded (`gate-finding-not-recorded`) | Fixed (M5, "nothing piles up unseen"). No recurrence seen |
| 20 commits without a push (`unpushed-commits-hide-ci`) | **Recurring (ESCALATE)**: the branch was pushed, but no session ran or read GitHub CI after pushing; part 3 has been red since 01:15Z |
| `platform-only-test-failure` | **Recurring (ESCALATE)**: now Linux/Chrome-version only (Problem 1) |
| `piped-verifier` | **Recurring (ESCALATE)**: 4 masked pipes (e80990da ×2, d43ee00d ×2). e80990da step 46 is a plain `cat`, a likely tooling false positive |
| `plan-header-ledger-drift` (already 2×) | **Recurring (ESCALATE, 3rd)**: `plan-status` still shows 5 plans `header_completed_ledger_in_progress` |
| `debug-retro` missing after `/app-debugger` | Recurring: d43ee00d (53 steps) |

Next: /frontier-architect regress-audit

## Part 2. What went well

- **Plan-first discipline held**: 13 milestone commits, each tagged `[M<i>/<n>]`. `commit_check` found 0 problems in 16 sessions. Every session has `has_commit_hint` and `commit_hint_echoed` set.
- **Two live checks on the host app with the user present** (step 3 M3, step 5 M4) resolved observations OBS-017, OBS-027 and others against the real page, not mocks.
- **One milestone per session, mostly.** Sessions of 19–40 steps ran one milestone each, cleanly. Zero user corrections in 19 sessions.
- **Telemetry is clean**: 0 traces, 0 active defects, 0 active observations, no orphaned `running` runs.

## Part 2. What went wrong, and a better approach

| # | Finding | Class | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | Linux CI fails `test_pseudo_element_with_a_variable…`. The `<html>` clone carries the whole computed style, so newer Chrome's `background: none …` shorthand matches the assertion | real product bug or over-broad test (UNVERIFIED which) | run 50198825441, `test_observation_hud_capture_diff.py:76` | D1 |
| 2 | Local Full passed and GitHub failed: local Chrome ≠ runner Chrome | tooling gap | run `20261218-001706` exit 0 vs run 50198825441 | D1: `ci` records and prints the Chrome version; Chrome tests assert on the element under test, not on the whole document |
| 3 | Ledger milestone SHAs are dangling after the `-2` reset and the move to `-3` | tooling bug | reflog `-2`: `reset: moving to origin/feature/tools-and-planning-2`; `git branch --contains 152885b` is empty; `reconcile` reports nothing | D2 |
| 4 | CI fixes `096886f` and `46ca520` are not on `-3`, and `46ca520` is not pushed | process gap | `merge-base --is-ancestor` fails for both | D1 |
| 5 | 6 hook denials: the agent wrote files with `cat > … <<EOF` or `python3 -` edit scripts | agent mistake | 8834688a s34, 9ab2981e s28, fb2809e3 s25, 43af6c13 s40, 8cef9242 s39; 3a7650cf s20 (piped `\| head`) | D3. **All 6 were correct denials**, not false positives |
| 6 | A commit with the message `git commit -F - <<'EOF'`, later undone with `reset HEAD~1` | agent or user paste error (UNVERIFIED who) | reflog `-2`: `3bd9319` | D3: `commit-hint --copy` puts only the message on the clipboard |
| 7 | step_1 plan grew from 2 to 3 milestones mid-flight; M1–M3 all map to `5c50224` | agent mistake (plan drift) | subject `[M1/2]` on `3f840fa` vs plan `M3/3`; ledger shows `5c50224` ×3 | Accept: `advance` should refuse a milestone with no commit of its own (part of D2) |
| 8 | `/app-debugger` session closed without `debug-retro` | agent mistake | d43ee00d, 53 steps | Existing rule; no new prose. Tracked |
| 9 | Audit reports subagent type `None` for every Claude subagent | tooling bug | `--json` `subagents: [null]` in 5 sessions | D4 |
| 10 | `masked_failures` counts a plain `cat … \| head` read as a hidden verifier failure | tooling false positive | e80990da s46 | D4: count only test, audit, ci or verify commands |
| 11 | `plan-header-ledger-drift`, 3rd recurrence | tooling bug | `plan-status`: 5 plans flagged | D4: `plan-doctor --fix` on the 5 legacy plans, and add `ci --checks` failing on new drift |
| 12 | Small CLI slips: unquoted zsh glob, script run without `py.sh`, missing `pyflakes` | agent mistake | d43ee00d s5, s68; 7aaf01a9 s95 | Already AGENTS rules 8 and 10; tracked only |

### Token waste vs effective work

- **Effective**: 17 of 19 sessions were 19–78 steps and each produced exactly one commit.
- **Waste**: fb2809e3 used 89 steps, 31 M cache read and 346 k output, which is 2.5 to 4 times the others, for step_1. The cause was plan growth (#7) inside one session. 498823a4 (78 steps, 18 edits) ran 2 milestones.
- Each hook denial costs one round trip, so #5 cost about 6 turns. No repeated reads of 3 or more. No subagent overlap. No verifier timeouts except 43af6c13 s52, a scratch script.

## Part 3. Telemetry and learning scaffold

- `traces`: 0 events. `scan`: 0 active defects (6 resolved, 2 dismissed). `observations list`: none active.
- `runs list`: 4 `ci`/`audit` runs exited 1 (00:16, 00:15, 23:44, 23:38). Each was followed by a passing run within minutes, so each was a fix-and-rerun. None timed out and none is orphaned.
- `git status -s`: clean (`feature-CI-fix.patch` from the session start no longer exists).
- `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md`: neither exists in this repo. `AGENTS.md` is 11,180 B and `CLAUDE.md` is 11 B (the `@AGENTS.md` import), well under 24,000 B.
- `reconcile`: one pre-existing stale registry entry, `obs_hud_capture_hardening_backlog` (`stale_missing_plan`); its file was archived in `868b544`.

## Part 4. Plan granularity and signal probes

- Master roadmap: 5 milestones with 3 child plans, and only one milestone active at a time. ✓
- Child plans had 3–4 milestones each. One plan grew mid-flight (#7).
- No `CORRECTION`, no `has_commit_hint: false`, no `TIMEOUT` in a verifier.
- CDP `--live` fell back to headless in 485ad26b and fb2809e3. Both were followed by the user-present live checks, so the live state was confirmed later.
- Hook blocks: 6 of 6 were correct denials.

## Part 5. What did we write down twice, and who reads each copy?

| Copy 1 | Copy 2 | Who reads it | Finding |
|---|---|---|---|
| Milestone SHA in `.TODO/ledger/*.json` | the commit in git | `status`, `regress-audit`, `resolve_sha` | **The ledger copy went stale after a branch move, and nobody re-checks it** (#3) |
| Plan checkbox / header status | ledger `status` | `plan-status` | Drift on 5 plans (#11) |
| Master roadmap "docs" commit after each step | the step's own `[M<i>/<n>]` commit | humans in `git log` | Partly duplicate. The `docs(master)` commit also carries step 5 M4 with no `[M4/4]` tag, so the subject no longer finds it |

## Decisions

### D1. Turn part 3 green (recommended first)
Push `46ca520` on `-2`, then merge `-2` into `-3` (or cherry-pick `096886f` and `46ca520`). Reproduce the pseudo-element failure locally with the runner's Chrome version. Fix either the `<html>` clone writing the full computed style or the over-broad assertion. Permanent check: `ci` writes the Chrome version into `.diagnostics/ci_full.json`, and `commit-hint` warns when the last GitHub run on the branch failed.

### D2. Ledger SHAs survive branch rewrites
`plan-status`, `reconcile` and `plan-doctor` flag milestone SHAs that are not reachable from `HEAD`. `plan-doctor --fix` re-resolves them by subject through `resolve_sha` (the subjects are intact on `-3`). `advance` refuses a second milestone that would reuse the previous milestone's SHA.

### D3. Stop writing files through the shell
Extend memory `feedback-shell-edit-and-globs` to cover `cat > file <<EOF` and inline `python3 -` edit scripts: use `Write` and `Edit`. Make `commit-hint --copy` put only the message text on the clipboard (#6).

### D4. Transcript-audit and drift fixes
Parse the Claude subagent type. Count masked failures only for verifier commands. Run `plan-doctor --fix` on the 5 drifted plans and make new header/ledger drift a `ci --checks` finding.

### Finding 13 (raised by the user in open review): client data leaks into the public repo
Tracked files hold about 30 lines that name the client product, its routes, an internal host and user workspace paths. 7 commit messages on `main..HEAD` do the same (for example "live check on <host app>"). Class: **process gap plus tooling gap**. Nothing checks for this today. The ledger and other private data were already kept out of commits for the same reason. Fix: backlog M1 and M2 (a leak guard whose deny terms live only in local configuration, then a scrub). The user amends history themselves with `format-patch`.

## Outcome (user decisions, 2026-12-18)
- **D1**: done by the user. `-3` was rebased onto `096886f` and `6087659` (the re-pushed `46ca520`), both Verified in `HEAD`. CI runs 50320884474 (PR) and 50320968036 (push) both **passed** (Verified via `gh run list`), so the Linux pseudo-element failure did not come back on the rebased branch. Its root cause stays UNVERIFIED. The rebase moved every milestone SHA again.
- **D2**: Detect + re-resolve → backlog M3.
- **D3**: Memory + `--copy` fix. Memory applied now; `--copy` → backlog M5.
- **D4**: Fix all three → backlog M4.
- **Coverage**: both checks (red GitHub run warning, Chrome version record) → backlog M5.
- **Open review**: client-data leak guard and scrub → backlog M1 and M2, run first.
- Backlog: `.TODO/retro_19sess_tooling_backlog.md`.

## Verified
- Session metrics, hook denials and masked pipes, from `transcript-audit` table and `--json`.
- CI states, from `gh run list` and `gh run view 50198825441 --log-failed`.
- Dangling SHAs, from `git branch -a --contains` (empty) and both branch reflogs.
- `-2` ahead by 1, and `096886f`/`46ca520` absent from `-3`, from `merge-base --is-ancestor`.

## Not verified
- The root cause of the Linux failure: product code versus the test's assertion.
- Who made `096886f`, `46ca520` and `3bd9319` (no audited session ended after 00:20Z).
- Whether e80990da step 28 was a real masked failure.
