# Learning Proposal: 7-session retrospective, Dec 2 to Dec 3 (piped verifiers, stale plan labels, empty retro history)

Sources: `diagnose.py transcript-audit --vendor claude` (table, `--json`, `--list`) for the 7 session ids, `plan_engine.py retro-history trend`, `plan_engine.py status formalized_spike_lifecycle_plan`, `.frontier/LEARN_QUEUE.md`, and `git log`. No session `.jsonl` was read. **No skill, rule or repo file has been edited; this is a proposal only.**

## 1. Chronology

| Start (UTC) | cid | Branch | Role | Steps | Fails | Grade cap |
| :-- | :-- | :-- | :-- | --: | --: | :-: |
| 12-02 17:16 | 1894a8cb | skill-normalizations-2 | previous retrospective (9 `AskUserQuestion`, 20 edits) | 75 | 2 | B |
| 12-03 13:55 | 4b3cc3cb | skill-normalizations-3 | `plan status`, then `continue` (34 edits, 1 user rejection) | 88 | 1 | B |
| 12-03 14:36 | bcce7ecb | skill-normalizations-3 | `continue formalized_spike` (typo "cotinue"), no edits | 20 | 0 | A |
| 12-03 14:42 | 9b8f832d | skill-normalizations-3 | `continue formalized_spike`, commands only | 19 | 0 | A |
| 12-03 15:26 | af3e284d | ab-718787-rte-counter-modes | `continue` in another repo | 14 | 0 | A |
| 12-03 15:38 | 1a6739d8 | ab-718787-rte-counter-modes | `continue` in another repo (1 edit) | 13 | 0 | A |
| 12-03 15:47 | a5a72a90 | ab-718787-rte-counter-modes | `continue` in another repo | 35 | 1 | A |

All 7 ran on `claude-sonnet-5-5`. Across the set: 0 user corrections, 0 workflow redirects, 0 subagents, 0 duplicate reads, 0 parallel same-file edits (all **Verified**, audit). `git log` shows the Formalized SPIKE Lifecycle milestones landing as `f0b5534` (M1), `bc50eb3` (M2) and `8b9a276` (M3), and the plan-routing fixes as `dc93d61`. Whether skill or rule files changed mid-stream per session was not diffed (**UNVERIFIED**).

## 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | 8 test/audit/ls commands ended in `\| head` or `\| tail` across 3 sessions, hiding exit codes, even though AGENTS.md Rule 12 forbids it | agent mistake (rule not enforced mechanically) | **Verified**: audit notes: 1894a8cb 2, 4b3cc3cb 3, 9b8f832d 3 piped masked. Whether each was a verifier or a plain `ls` is **UNVERIFIED** | Narrow `PreToolUse` Bash hook: deny only when a command pipes to `head`/`tail` AND contains `unittest`, `diagnose.py ci`, `diagnose.py audit` or `plan_engine.py verify`. Plain reads stay allowed |
| 2 | Completed milestones keep their `*(Active)*` label (M1 of `formalized_spike_lifecycle_plan`) | tooling bug (known limit of the last retro, now confirmed) | **Verified**: `status` shows `[✓] Milestone 1 ... *(Active)*` | `advance` strips or rewrites the label on completion and sets `*(Active)*` on the next milestone; `plan-doctor` flags a completed milestone that is still labelled |
| 3 | M3 commit recorded as `[pending]` although `8b9a276` exists | tooling gap | **Verified**: `status` M3 `[pending]`; `git log` shows `8b9a276` | Run `digest --backfill --write-scaffold`; make `status` resolve `pending` from `git log` subject matches when cheap |
| 4 | `retro-history` has 0 records after 9 proposal files | process gap | **Verified**: `trend` printed "0/0 record(s)"; the last proposal said "not yet run" | Record this retro with tags (decision 3). Optional later: `record --from-proposal <file>` parsing the matrix |
| 5 | 3 of 7 sessions did not echo a commit hint (bcce7ecb, 1a6739d8, a5a72a90). Only 1a6739d8 had an edit through the edit tool | agent mistake (Rule 11), partly false positive | **Verified**: audit `commit_hint_echoed=False` for those 3. bcce7ecb made no edits, so no hint was owed. a5a72a90 used commands only; whether it changed files is **UNVERIFIED** | No new rule. Rule 11 already covers this; recheck after finding 1 is enforced |
| 6 | 3 consecutive `continue` sessions in 21 minutes in the other repo, 13 to 35 steps each | plan granularity (possible) | **Verified** timings (list). Reason for the restarts **UNVERIFIED** | Informational. If the milestone was split by restarts, it was too large for one turn; check that repo's plan |
| 7 | `LEARN_QUEUE.md` reports 30 plans; the scaffold for `formalized_spike_lifecycle_plan` shows "retro entries: 0" and "What Went Well: none" | stale artifact | **Verified**: `.frontier/LEARN_QUEUE.md` header and scaffold | Re-run `digest --backfill --write-scaffold` after decisions are applied |
| 8 | 1894a8cb had 2 `edit_fail` (stale `old_string`) on `AGENTS.md` and a proposal file | agent mistake, low impact | **Verified**: failure samples at steps 103 and 112 | No rule. Retried and resolved in-session |
| 9 | 4b3cc3cb "step 167" `cmd_fail` was `ls -la frontier-a...` with exit 3; a5a72a90 step 64 was a `python3` heredoc `AssertionError` | likely tooling false positive / expected check failure | Exit 3 on `ls` and the heredoc assertion's intent are **UNVERIFIED** | Do not blame the agent. A deliberate assertion failing is not a defect |

## 3. Learning scaffold audit

- `LEARNING_SCAFFOLD.md` lives per plan under `.frontier/plans/<slug>/`; `LEARN_QUEUE.md` is in `.frontier/`. Neither exists at the repo root.
- `/learn` candidates: project 0, skill/tooling 0, gaps 0. Nothing pending, but the queue is stale (finding 7).
- `AGENTS.md` is 8,790 bytes and `CLAUDE.md` is an 11-byte `@AGENTS.md` import, well under the D8 limit of 24,000 bytes. No size risk for a new rule.
- Finding 2 and the earlier plan-routing retro both point at `advance` label handling. It is now a recurring tool gap, so it goes to an SSOT fix, not prose.

## 4. Plan granularity and master-roadmap alignment

- `formalized_spike_lifecycle_plan`: 3 milestones, all completed and committed, and the status matches `git log`. Right-sized.
- Plans with `0/0` milestones (6 `legacy_no_milestones`) remain unregistered; the last retro chose dry-run only. No change proposed here.

## 5. Decisions for the user (one at a time)

1. Enforce Rule 12 with a narrow `PreToolUse` hook (finding 1), keep it as a rule only, or extend the transcript audit to flag it earlier?
2. Fix `advance` label handling and commit-sha backfill (findings 2 and 3) as an in-flight tool elevation in `frontier-architect/scripts/` with tests?
3. Record this retrospective in `retro-history` with tags (finding 4) and refresh the digest/scaffold (finding 7)?
4. Any additional observations, corrections to the learning proposal, or extra requests before we proceed?

After decisions are applied: `plan_engine.py retro-history record --root .`, then `diagnose.py commit-hint`.

## 6. Applied (2026-12-03, user decisions)

| # | Decision | Outcome |
| :-- | :-- | :-- |
| 1 | Narrow hook for Rule 12 | `.claude/hooks/block_piped_verifiers.py` denies (exit 2) only a verifier piped into `head`/`tail` without `pipefail`; wired in `.claude/settings.json`; `.gitignore` now whitelists `/.claude/`. Tests: `system-diagnostics/tests/test_block_piped_verifiers_hook.py`. Live stdin check: deny exit 2, `ls \| head` exit 0. The hook takes effect after the session reloads settings (**UNVERIFIED** inside Claude Code itself) |
| 2 | Fix advance labels and shas, tests | Root cause of finding 2: `STATUS_TAG_REGEX` had no `Active` alternative, so `*(Active)*` was never stripped. Added a guarded `Active` alternative; `advance` now also relabels the next `Deferred` milestone `*(Active)*` in the plan markdown. New `plan_commit_resolve.py` resolves bare `pending` and stale shas by commit subject `[<Plan> - Milestone N]` |
| 3 | Record and refresh | `retro-history record` scope `retro_7sess_1203` with 4 tags; `digest --all --backfill --write-scaffold` ran; M3 of `formalized_spike_lifecycle_plan` now shows `[8b9a276]` |
| 4 | User note: commits may change after a rebase on another machine | Shas are treated as advisory: a stored sha that no longer exists in the clone is re-derived from `git log` subjects instead of being trusted. Consequence: keep the `[<Plan Name> - Milestone N]` subject format, and a squash that drops it leaves the sha unresolved |

Known limits: the historical M1 heading in `.TODO/formalized_spike_lifecycle_plan.md` and its stored state title still carry `*(Active)*` (not rewritten retroactively). `diagnose.py ci --fast` exits 1 on this machine because `yaml` is missing for `.github/scripts/validate_skills.py`; the same failure occurs without these changes. The four suites were run individually instead.
