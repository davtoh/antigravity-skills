# Learning Proposal: 9-Session Retro (regress-audit origin) — 2026-12-04

Sessions (Claude, all grade cap A): `81ae8a87` (45 steps, retro), `ac1b5771` (25, manual branch-vs-PR audit), `8b7a3e1e` (23), `e74e9292` (47), plus 5 sessions in a **different repo** (`~/work/gh/gm`, branch `feature/recommended-and-automatic-checks`): `4076feb1`, `9056d8ec`, `07972c61`, `b5578b45`, `d31de58f`.

Evidence source: `diagnose.py transcript-audit --vendor claude --cids ... --no-snippet` (table + JSON for `ac1b5771`, `4076feb1`). No raw `.jsonl` was read. Plan/session timestamps come from `--list --since 14d`.

## Part 1. Chronology

- **Skills repo (4 sessions, branch `feature/skill-normalizations-strengthening-3`)**: 21:52Z retro (`81ae8a87`) -> 22:42Z `ac1b5771` runs the hand-typed audit prompt and its ledger shows it produced `pr11_post_session5_edge_case_hardening_plan` -> 23:02Z `8b7a3e1e` and 23:09Z `e74e9292` execute that plan (HEAD commits `94f0a46`, `d8242a8`, `226a082` = M1..M3). The manual audit is therefore a **proven plan generator**, not a one-off.
- **gm repo (5 sessions)**: the same skills are used on a non-skill project (`gm.py`, uv scripts). This is live evidence that the new mode must handle a repo with no `SKILL.md` (decision D5).

## Part 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | User re-types the branch-vs-base audit prompt by hand; wording varies, refs are implicit | missing capability | `ac1b5771` first prompt; `pr11_post_session5` plan header cites `b668e6b` vs `main d278abb` | `regress-audit` mode (`.TODO/regress_audit_mode_plan.md`) |
| 2 | `commit-hint-not-echoed` recurs (>= 2 in `retro-history trend`: ESCALATE) | agent mistake + tooling gap | `4076feb1`: `commit_hint_echoed: false`; `has_commit_hint: false` | Escalate to SSOT: make the recipe's final step print the block via the tool, and cover with an eval (M3 of the plan) |
| 3 | Piped verifiers still masked failures | agent mistake | `81ae8a87` step 77, `b5578b45` step 26 (`| head/tail` hid exit code) | Already covered by Rule 12 hook; the new engine must never pipe (Matrix row) |
| 4 | PreToolUse hook error blocked a heredoc `python3 -` command | tooling bug (hook) | `81ae8a87` step 23 | Hook heredoc stripping was fixed in `94f0a46`; verify no regression with the new engine's tests |
| 5 | `ls ~/.config/gm` failed; `sed -i` failed on macOS | agent mistake | `4076feb1` step 14, `b5578b45` step 33 | `sed -i` already in memory (use Edit); no new rule |
| 6 | Smoke-test generator printed a path in a FAIL sample | tooling false positive | `8b7a3e1e` step 34 (log line contains "FAIL"-like text, command succeeded) | Candidate cue-calibration check in `transcript_cues.py`; UNVERIFIED (needs the step body) |
| 7 | `grep ^FAIL` on test output counted as failure | tooling false positive | `e74e9292` step 82 (grep exit 1 = no match) | Same cue calibration as #6; UNVERIFIED |

## Part 3. Learning scaffold audit

Not run in depth: no `/learn` candidates were found in the audited sessions' JSON (`has_learning_block: false`). `LEARNING_SCAFFOLD.md` / `LEARN_QUEUE.md` size and staleness check is **Not verified**.

## Part 4. Plan granularity

`pr11_post_session5_edge_case_hardening_plan` (3 milestones, executed in 2 sessions of 23 and 47 steps) was right-sized (<= 60 steps per milestone). The new plan keeps 3 milestones, so no master roadmap is needed.

## Part 5. Decisions needed (nothing applied yet)

1. Approve `.TODO/regress_audit_mode_plan.md` for execution (registered, M1 active).
2. Escalate #2 (`commit-hint-not-echoed`) into the plan's M3 as an eval, or defer.
3. Keep #6/#7 as UNVERIFIED notes, or sweep the two step bodies now.

**Verified**: audit table figures, ledger/branch/plan associations, trend output. **Not verified**: #6/#7 causes, learning-scaffold health, whether `gm` sessions used the audit prompt.
