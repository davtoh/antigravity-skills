# Learning Proposal: plan layout and marking (retro of 5 Claude sessions)

Sessions: 5dcf0483, 07c337fa, 992c601b, 8ffd3cf7, 3f681db1 (all Sonnet 5.5; audit grades A/A/A/B/A; 0 audit failures).
Status: PROPOSAL ONLY. No skill, rule, or repo edits have been made. Decisions below came from the user's answers.

## Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix | Decision |
| :-- | :-- | :-- | :-- | :-- | :-- |
| 1 | `obs_hud_capture_followups_backlog` shows `not_started 0/1` while commits `1576279`, `c5c7ae1`, `994b012` landed OBS-009/007/006 | Tooling bug (layout) | `plan-status`; `git log` | See F1, F3 | Approved |
| 2 | `--backlog` wraps N items into ONE catch-all milestone (`plan_backlog.py:42`), so `advance --milestone N` cannot close a subset | Tooling bug | `plan_backlog.py`; cli-reference.md advance section | F1 | Approved (revised): commit-sized milestones; group only items that ship in one commit |
| 3 | 9 of 51 plans drift because status lives in 3 places (prose header, ledger, checkboxes) | Tooling bug (marking) | `plan_status.py` `drift_reasons` | F2 | Approved: derive the header |
| 4 | Backlog carries two verifiers; one is bare `python -m unittest` (Rule 10) | Agent mistake | backlog file | F1 emits `py.sh` verifier per milestone | Folded into F1 |
| 5 | `hook_block` on `init ... \| tail -15` (8ffd3cf7 step 162) | Correct deny (Rule 12) | audit | none | Verified correct |
| 5b | `hook_block` on `advance --help \| head` (07c337fa step 48) | UNVERIFIED, likely false positive (help output, not a verifier) | audit | Check the hook rule in a follow-up | Open |
| 6 | Corrections at steps 115 and 120: "ask first" UI items built without approval | Agent mistake caused by a vague plan | audit; backlog "propose (ask first)" | F4 | Approved |
| 7 | Orphan commits: item work lands with no ledger trace | Tooling bug | git log vs plan-status | F3 | Approved |
| 8 | Prior open tags `ledger-lost-update`, `ledger-overwrite-corrupt-default`, `zsh-var-command` | Recurring or unverified | `retro-history issues` | Not touched here | Open |

Correction recorded: the earlier claim that the user advances manually was wrong. The agent runs `advance`; the missing piece was a valid target.

## Proposed diffs (to implement after sign-off, SSOT in `frontier-architect/scripts/`)

- **F1** `plan_backlog.py` `wrap_backlog`: emit one `## Milestone N` per top-level backlog item (one milestone = one commit = one advance), each with its own `py.sh` verifier; never a catch-all milestone. Backlogs are exempt from the >= 4 milestones master-roadmap threshold. Tests: a 5-item fixture yields 5 milestones; `advance --milestone 2` ticks only item 2.
- **F5** `plan_engine init` lint: ERROR on checkboxes outside any milestone, a milestone without a runnable verifier, or bare `python` in a verifier; WARN on more than 6 checkboxes per milestone or "ask first" without an `Approval` box. The messages link to a new "Plan anatomy" section with a template at the top of `references/plan-contracts.md`.
- **Applied 2026-12-14:** `.TODO/obs_hud_capture_followups_backlog.md` was rewritten into 8 commit-sized milestones; M1 to M4 were back-filled via `advance --commit` (1576279, c5c7ae1, 994b012, fb6e37d).
- **F2** `plan_status.py` / `plan_reconcile.py` / `advance`: treat the ledger and checkboxes as truth. `advance` and `plan-doctor --fix header-sync` rewrite the header status line. Nothing refuses. One-time `plan-doctor --fix header-sync` over the 9 drifting plans (dry run first).
- **F3** `commit-hint`: detect backlog item ids (for example `OBS-006`) in the title or diff, name the matching group milestone, and print `Next: advance <slug> --milestone N` when that group is fully done. It never ticks anything itself.
- **F4** plan format: a bullet containing `(ask first)` or `UI:approval` gets an inserted `- [ ] **Approval**: <question>` checkbox ahead of it. `advance` refuses to close the milestone while it is unticked, and the answer is recorded in the ledger note.

## Not verified

- No raw logs were read. Findings come from `transcript-audit`, `plan-status`, `git log` and the backlog file.
- F1 to F4 are untested designs. Whether the 9 drifting plans are all stale-header cases is unconfirmed (only the reason codes were read).
- Prior open tags (#8) and hook false positive (#5b) are unresolved.

## Recipe-evolution candidate

Add a retrospective check: flag any `not_started` or `in_progress` plan that has commits tagged `[<slug>]` after its creation date (ledger lag).
