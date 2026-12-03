# Learning Proposal: Retrospective of 9 Claude sessions (2026-11-30 to 2026-12-02)

Scope: `c293c5aa 86bcc441 01124820 eb477d2b 70bc1474 690dee5e 807bfaf6 ceebaa77 dcba8f37` (branches `feature/skill-normalizations-strengthening` and `-2`).
Source: `diagnose.py transcript-audit --vendor claude --cids <8-char ids>` (no raw `.jsonl` read). Everything below is **Verified** from the audit unless marked UNVERIFIED.

## Part 1. Chronology

| # | Session | Start (UTC) | Role (from first prompt) | Steps | Fails (floor) | Grade cap | Commit hint | Learning block |
|---|---|---|---|---:|---:|:-:|:-:|:-:|
| 1 | c293c5aa | 11-30 15:51 | skill-creator pass on skills (stash/diff work) | 61 | 2 (+3 masked) | **B** | no | no |
| 2 | 86bcc441 | 11-30 18:35 | CI check (`mini_ci_*`, `cdp_load_race`) | 26 | 0 (+1) | A | no | no |
| 3 | 01124820 | 11-30 21:33 | continue `cdp_load_race_and_ci_flake_parity_plan` | 19 | 0 | A | no | no |
| 4 | eb477d2b | 12-01 15:04 | continue `debug_hud_ux_refinements_backlog` | 27 | 0 (+1) | A | no | no |
| 5 | 70bc1474 | 12-01 15:41 | retrospective of c293c5aa... | 44 | 0 | A | **yes** | no |
| 6 | 690dee5e | 12-02 13:34 | "do we know or have a..." (tooling question to plan) | 39 | 0 (+2) | A | **yes** | no |
| 7 | `LEARN_QUEUE.md` lists `learning_proposal*` files as plans (**FIXED**: filtered via `classify_kind` in `plan_scaffold.py`). The 1/4 vs 13/18 gap is milestones vs tasks, different units, so not a bug (earlier claim retracted) | tooling bug | `.frontier/LEARN_QUEUE.md` | Done; regression test `TestWorkspaceQueueSkipsArtifacts`. |
| 8 | ceebaa77 | 12-02 16:14 | continue implementing (retro v3 M2) | 32 | 0 (+1) | A | no | no |
| 9 | dcba8f37 | 12-02 16:43 | continue (retro v3 M3, `arch_graph.py`) | 21 | 0 | A | **yes** | no |

Single model tier per session (`models=1`), zero subagents, zero parallel same-file edits, zero user corrections or workflow redirects, zero plan-mode calls, zero duplicate reads. Heaviest session: c293c5aa (10.77M cached-read tokens, 61 steps).
Git (verified): `66908b8`, `f1b7024`, `f7c4b82` (12-01); `679db8e`, `1550ac4`, `b809bea`, `6e693aa`, `2a9514b` (12-02). Skill/rule changes were not diffed per session, so any "before/after skill evolution" claim is **UNVERIFIED**.

## Part 2. Root-cause matrix

| # | Finding | Class | Evidence | Proposed fix |
|---|---|---|---|---|
| 1 | `git stash show -p stash@{0} -- <paths>` fails ("Too many revisions") | agent mistake | c293c5aa step 8 | Rule: use `git diff stash@{0}^ stash@{0} -- <paths>` (stash show takes no pathspec). |
| 2 | `ModuleNotFoundError: No module named 'scripts'` when running a skill script from a tmp dir | agent mistake (probable) / tooling friction | c293c5aa step 117 | Always launch through `py.sh` from repo root; if a script needs `scripts` on `sys.path`, add a self-bootstrapping `sys.path.insert` in that script (SSOT fix). UNVERIFIED which script. |
| 3 | `--cids` given as one space-joined string (my shell did not word-split `$IDS`) returned `MISSING` for all but the first id, silently | tooling bug (minor) + agent mistake | this session | `transcript-audit` should split `--cids` values on whitespace and commas, and report each id. Add a unit test. |
| 4 | Piped `| head/tail` hid failing exit codes (8 commands over 6 sessions) | agent mistake (recurring) | c293c5aa, 86bcc441, eb477d2b, 690dee5e x2, 807bfaf6, ceebaa77 | Prefer `set -o pipefail` or write to a file then `head` it; never pipe a verifier. Add to AGENTS.md rule 9 neighbours (one line). |
| 5 | Commit hint "absent" in 6 of 9 sessions, including sessions that produced commits (807bfaf6, ceebaa77) | **tooling false positive** (mostly) + possible agent gap (UNVERIFIED) | `has_commit_hint=False`; `advance` already prints `Suggested Commit` (`plan_cli_helpers.py:253`), but the Claude detector only scans assistant text (`transcript_claude.py:143`) | Do NOT change `advance`. Make the auditor also credit `Suggested Commit` in tool-result output and report `echoed_by_assistant` separately, so the real gap (rule 7 echo) is measurable. |
| 6 | `has_learning_block` false in all 9, including completed plans (`plan_status_and_doctor_plan` 8/8) | tooling false positive / gate gap | audit flags | The block is only due at *final* sign-off; the audit cannot tell. Make the auditor report "n/a (plan not finished in this session)". |
| 7 | `LEARN_QUEUE.md` lists `learning_proposal*` files as plans and disagrees with `plan-status` (e.g. `plan_status_and_doctor_plan` ok, but `retro_v3...` shows 1/4 vs 13/18 in plan-status; `diagnostics_and_debugging_architecture_plan_refined` 2/5 vs 16/20) | tooling bug | `.frontier/LEARN_QUEUE.md` vs `plan-status` | Build the queue from the `plan-status` model: exclude `learning_proposal*`, `*_report`, and use the same milestone counting. |
| 8 | `plan-status` drift: 6 plans flagged, 6 `UNKNOWN`, 1 `STALE` (ledger without plan file) | real tooling debt | `plan-status` output | Run `plan-doctor` dry run, then `--fix` for the header/ledger mismatches. |
| 9 | Audit `fails` is a floor (masked failures 9 total) | tooling false positive (known) | NOTE lines | No fix; keep reporting `masked_failures`. |

No real product bugs surfaced in these sessions.

## Part 3. Learning scaffold and `/learn` audit

- `.frontier/LEARN_QUEUE.md`: all four candidate sections say `none`, so no `/learn` candidates are pending. The plan table is polluted (finding 7). `LEARNING_SCAFFOLD.md` is per plan under `.frontier/plans/<slug>/` and was not opened (UNVERIFIED).
- `.frontier/` is git-ignored (verified), so nothing here is committed.
- Size check: `CLAUDE.md` 11 B (the `@AGENTS.md` import), `AGENTS.md` 8,337 B, well under the 24,000 B limit. Adding the ~3 one-line rules above is safe.
- Candidate rules for the proposal only (not promoted): #1 stash diff, #4 no piped verifiers.

## Part 4. Plan granularity and master-roadmap alignment

- `retro_v3_tooling_cli_graph_and_history_plan`: in progress 13/18; commits `6e693aa` (M2) and `2a9514b` (M3) match two completed milestones; M4 appears to have landed as `66908b8` out of order (UNVERIFIED). Check that the ledger orders it correctly.
- `diagnostics_and_debugging_architecture_plan_refined` 16/20 with 20 un-checkboxed bullets and `diagnostics_trace_and_brief_hardening_plan` 7/9: either finish or split the leftovers into a backlog registered with `--backlog`.
- Sessions 6 to 9 stayed at 18 to 39 steps per milestone, well under the 120-step overload line. Pre-plan and execution sessions were separated cleanly (session 5 was retrospective only).

## Part 5. Decisions requested

1. Fix `transcript-audit --cids` whitespace/comma splitting (SSOT, with a test)?
2. Have `plan_engine.py advance` emit the `Suggested Commit` block?
3. Rebuild `LEARN_QUEUE` from the `plan-status` model (drop `learning_proposal*`)?
4. Run `plan-doctor` (`--fix`) for the 6 drifted plans?
5. Promote the two one-line rules (stash diff, no piped verifiers) to `AGENTS.md`?
6. Open review.

## Appendix: cross-machine check prompt

See the chat reply for the copy-paste prompt (kept out of the repo on purpose).

## Outcome (2026-12-02)
Applied: #1 cids split + test, #2 commit-hint auditor (`commit_hint_tool`, `commit_hint_echoed`) + test, #3 queue filter + test, #4 `plan-doctor --fix all` (undo id `20261202-124756-111000`), #5 AGENTS.md rule 12. system-diagnostics 580 OK, frontier-architect 204 OK (5 skipped). Not run: `diagnose.py audit`, refactor-monolith/app-debugger suites. Nothing committed.
