# Learning Proposal: Retro of 4 Claude sessions (Status section, missing commit hint)

Sessions (all `feature/skill-normalizations-strengthening`, Claude runtime):

| cid | start (UTC) | role | steps | fails | cap |
| :-- | :-- | :-- | --: | --: | :-- |
| c293c5aa | 2026-11-30 15:51 | skill-creator / skill hardening | 61 | 2 (+masked) | B |
| 86bcc441 | 2026-11-30 18:35 | CI check (mini-ci) | 26 | 0 (+1 masked) | A |
| 01124820 | 2026-11-30 21:33 | `continue` cdp_load_race plan | 19 | 0 | A |
| eb477d2b | 2026-12-01 15:04 | HUD UX backlog (OBS-051..054) | 27 | 0 (+1 masked) | A |

## 1. Answers to the two questions

### Q1. Why a hand-written "Status" instead of the usual completion marking?

**Verified**
- `plan_engine.py status debug_hud_ux_refinements_backlog` → `IN_PROGRESS`, `0%`, "Milestone 1 of 0". The file is a **backlog table**, not a plan: no `- [ ] **<path>**: <action>` checkboxes, no milestones, not a Master Roadmap child.
- The usual "finished" marking is `plan_engine.py verify` → `advance` (patches checkboxes, records SHA, prints `Suggested Commit`). `advance` has nothing to act on for a 0-milestone file, so Claude improvised a `## Status (2026-12-01)` block with `[x]` items. Contrast: `cdp_load_race_and_ci_flake_parity_plan` is `COMPLETED 100%` because it was a real 2-milestone plan.
- **Not caused by OBS being absent in the sense of a missing feature**: `diagnose.py observations list --path .` → "No active observations". OBS-051..054 were logged on the Windows host (backlog scope note says "resolve back on the Windows host after landing"), so `observations resolve --id OBS-05x --commit <sha>` (Final Sign-Off step in `phase-protocols.md`) could not run locally. That removed the second normal completion signal, but the root cause is the missing plan registration.

**Is the improvised Status better?** Partly.
- Good: honest, per-OBS traceability, explicit `Live Chrome check: UNVERIFIED` (Axiom 9).
- Bad: manual checkboxes contradict "never manually edit checkboxes", `plan_engine status` stays `IN_PROGRESS 0%`, and no SHA is recorded, so nothing downstream (digest, LEARN_QUEUE, PR description) sees it as done.

### Q2. Why no commit suggestion in the last conversation?

**Verified**
- `Suggested Commit` is printed only by `plan_engine.py advance`/`retrospective` (`plan_cli_helpers.py:242,327`). In eb477d2b no plan was registered, so `advance` never ran; the hint had no producer.
- Git state at session start shows staged changes (`hud_core.js`, `hud_picker.js`, new driver, test) ready to commit. The AGENTS.md structured-commit convention would have applied.
- **Tooling false positive**: audit flag `has_commit_hint` is `False` for all four sessions, including 01124820, which completed a real plan. CORRECTION: the Claude reader (`transcript_claude.py`) did match the literal "git commit" in assistant text, but not the "Suggested Commit" wording, so it under-counts. Fixed (see Applied).

**Not supported**: "because the user added custom comments." No evidence in the audit; the cause above is mechanical. (I did not read the raw session text, per recipe, so a user-comment effect is **UNVERIFIED** but unnecessary to explain the gap.)

## 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
| :-- | :-- | :-- | :-- | :-- |
| 1 | Backlog doc is not plan-engine compatible; no completion path | agent mistake (skipped `init`) + tooling gap | status: 0 milestones | A: `plan_engine.py init` the backlog as a 1-milestone plan; B: add a first-class "backlog" mode |
| 2 | No `Suggested Commit` when work is outside a registered plan | tooling gap | `plan_cli_helpers.py:242` | Add fallback rule: any session with staged/modified tracked files and no `advance` echoes a structured commit hint using AGENTS.md §5 |
| 3 | `has_commit_hint` never true on Claude | tooling false positive | audit 4/4 False | Match Claude assistant text for `Suggested Commit` / `git commit` in `transcript_claude_checks.py` |
| 4 | OBS not resolvable locally (logged on another host) | product/workflow gap | `observations list` empty | Document in `observations.md`: record `OBS-NNN` as "resolve-on-host" in the Status block, never claim resolved |
| 5 | c293c5aa step 8 `git stash show` bad args; step 117 `ModuleNotFoundError: scripts` | agent mistake (minor) | audit FAIL lines | none (self-corrected) |
| 6 | Masked failures via `| head/tail` (3 + 1 + 1) | agent mistake (low) | audit notes | prefer `set -o pipefail` or avoid piping verifiers |

## 3. Learning scaffold / `/learn` candidates (proposal only, not promoted)

- L1: "Before editing a `.TODO/*.md` that has no checkboxes, run `plan_engine.py init` or state that it is a backlog; never hand-write `[x]` status."
- L2: "If code changed and no `advance` ran, still echo a structured `Suggested Commit` (AGENTS.md §5), and never commit without consent."
- `LEARN_QUEUE.md` not audited deeply here (UNVERIFIED); rules-file size check for CLAUDE.md deferred until a rule is accepted.

## 4. Plan granularity

Sessions 86bcc441/01124820 map cleanly to cdp_load_race M1/M2 (COMPLETED). eb477d2b was unplanned execution of a backlog; right-sized (4 small OBS) but should have been a 1-milestone plan.

## 5. Decisions requested

1. Fix for gap #1/#2: (a) skill rule only, (b) rule plus `plan_engine.py init --backlog` support (recommended), (c) none.
2. Fix #3: patch `transcript_claude_checks.py` + test (recommended).
3. Convert the current backlog into a registered plan and give it a retroactive commit hint now?

## Applied (2026-12-01)
- `transcript_claude.py`: `Suggested Commit` now sets `commit_hint`; test added.
- `plan_cli_helpers.py`: 0-milestone `init` prints a BACKLOG WARNING. `init --backlog` auto-wrap was **not** built (plan_engine.py is 347 lines); the warning gives the manual remedy.
- `phase-protocols.md`: Backlog / Unregistered-Work Rule.
- HUD backlog converted to a 1-milestone plan and advanced.
