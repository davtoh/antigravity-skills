# Retrospective 15-session tooling backlog (2026-12-20 & 2026-12-29)

- **Goal:** Fix the verified Antigravity PTY interactive hang in `diagnose.py commit-hint` (D1 + D6), align bare `commit-hint` wording emitted by `plan_engine.py` (D2), and tighten `transcript-audit` proposal filtering, interactive-hang user-correction cues, and `commit-hint` hash/id verification (D3a + D3b + D3c).
- **Source:** 15-session retrospective (`be944fea`, `067340fb`, `cd39e02c`, `6d63edcf`, `9a34f665`, `3fa46270`, `ec083a76`, `d337ab04`, `9806c86a`, `eb2d073f`, `35a59ed6`, `54dbdd15`, `7c957783`, `9de4d1fb`, `1c1ed188`).
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Milestone 1: Fix Antigravity PTY interactive hang in commit-hint and add PTY-agent matrix test

- [x] **system-diagnostics/scripts/commit_audience.py**: In `detect()`, treat `ANTIGRAVITY_AGENT`, `ANTIGRAVITY_CONVERSATION_ID`, `CURSOR_AGENT`, and `CODEX_CI` as `"agent"` alongside `CLAUDECODE` and `FRONTIER_AGENT=1` so PTY-backed agent shells never block on `ask_human()`.
- [x] **system-diagnostics/scripts/commit_hint_gate.py**: In `_env_debug_session_missing_retro()`, check `ANTIGRAVITY_CONVERSATION_ID` with fallback to `AGY_CONVERSATION_ID`.
- [x] **system-diagnostics/tests/test_commit_hint.py**: Add a PTY-agent matrix test (`isatty() == True` with `ANTIGRAVITY_AGENT`, `ANTIGRAVITY_CONVERSATION_ID`, `CLAUDECODE`, `FRONTIER_AGENT=1`, and plain human TTY) verifying agents get non-interactive agent layout and humans get interactive prompt.
Verifier: `sh frontier-architect/scripts/py.sh -m unittest system-diagnostics/tests/test_commit_hint.py -v`

## Milestone 2: Fix bare commit-hint wording after advance and retrospective

- [x] **frontier-architect/scripts/plan_cli_output.py**: Update `REFRESH` (line 15) to use `commit_audience`'s CLI resolution (`commit-hint` if on `PATH`, else `diagnose.py commit-hint`) instead of hardcoding bare `commit-hint`.
- [x] **frontier-architect/scripts/plan_cli_retro.py**: Update the Commit Reminder (line 84) to reference `diagnose.py commit-hint --commit <id>` (or `commit_audience` CLI helper) so agents do not guess `plan_engine.py commit-hint`.
- [x] **frontier-architect/tests/test_plan_commit_hint.py**: Add unit tests verifying `REFRESH` and retro Commit Reminder emit `diagnose.py commit-hint` when `commit-hint` is not on `PATH`.
Verifier: `sh frontier-architect/scripts/py.sh -m unittest frontier-architect/tests/test_plan_commit_hint.py -v`

## Milestone 3: Tighten transcript-audit proposal filter, user-correction cues, and commit-hint hash check

- [ ] **system-diagnostics/scripts/transcript_checks.py**: Filter `New Conversation (+)` / `/compact` closing boilerplate in proposal extraction (`proposal-extractor-noise`); add hang/interactive/slow-task friction cues (`in interactive`, `not seem to be finishing`, `taking so much time`) to `extract_user_correction` (`user-correction-undercount`); add `has_commit_hint_id(text)` checking for `--commit <8-16 hex id>` and flag sessions with a commit-hint block that omitted the `--commit <id>` hash.
- [ ] **system-diagnostics/scripts/transcript_auditor.py**: Track and emit `has_commit_hint_id` in Gemini audit rows (and mirror in `transcript_claude.py` / `transcript_claude_checks.py` for parity).
- [ ] **system-diagnostics/tests/test_transcript_auditor.py**: Add unit tests covering `New Conversation (+)` filtering, interactive-hang user correction detection, and `has_commit_hint_id` flagging when `Suggested Commit` is printed without `--commit <hex-id>`.
Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_transcript_*.py"`
