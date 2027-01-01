# Retro Tooling Backlog: Commit-Hint Contract & Multi-Hint, Parent-CWD & Venv Resolution, Auditor Accuracy, and Workflow Rules (2026-12-31)

Source: `learning_proposal_retro_84sess_1231.md` (84-session cross-repo retrospective, `2026-12-28` to `2026-12-31`, 1 prior-retro anchor excluded + 83 execution/audit sessions across 5 repos). Approved decisions D1–D6.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Enforce `< 350L` file, `<= 12` methods/class, and `<= 40L` function budgets. Reproduce each bug with a failing test first. Never include plaintext credentials, tokens, or client data in files, fixtures, or messages.

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected Outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Agent prints `Suggested Commit` after `advance` or `retrospective` | Active plan milestone modified | Follow `plan_cli_output.py` / `plan_cli_retro.py` / `AGENTS.md` §5 | Output includes `commit: <cli> --commit <id>` verbatim; `retrospective` refreshes `last_commit.json` after ledger export so `<id>` stays valid | `frontier-architect/tests/test_plan_commit_hint.py` |
| Multiple hints or cross-session partial staging | Hint A saved, then Hint B drafted or unrelated file staged | `commit-hint --commit <idA>` | Commits only Hint A's recorded paths when their blob hashes still match; refuses only if Hint A's own paths changed | `system-diagnostics/tests/test_commit_hint.py` |
| `plan_engine` invoked from parent directory holding both `skills/.git` and `rules/.git` | No `.git` in parent | `plan_state.get_repo_root()` | Resolves `skills/` instead of creating a stray `.frontier/` in parent | `frontier-architect/tests/test_plan_engine.py` |
| Target repo uses `venv/` instead of `.venv/` | `venv/` exists, `.venv/` absent | `py.cmd` / `py.sh` runs script | Selects `venv/` Python before `VIRTUAL_ENV` or system Python | `frontier-architect/tests/test_plan_engine.py` |
| Parallel `ci --fast` on Windows locks state JSON | Transient `PermissionError` on `O_CREAT|O_EXCL` | `plan_state_io.ledger_lock()` | Retries briefly with bounded backoff instead of failing immediately | `frontier-architect/tests/test_plan_state_io.py` |
| User asks `?`-terminated complaint (`why didn't I get commit hint hash?`, `slow tests?`) | Follow-up `USER_INPUT` | `transcript_checks.extract_user_correction()` | Captured as user correction instead of skipped by `is_plain_question()` | `system-diagnostics/tests/test_transcript_auditor.py` |
| Session emits `Transcript audit:`, `**Retrospective**:`, `**Root Cause Logged**:`, or `**Tool gap logged**:` | `transcript-audit` proposal scan | `transcript_proposals.extract_proposals_from_text()` | Self-echo and log lines dropped; real `/learn` candidates preserved | `system-diagnostics/tests/test_transcript_proposals.py` |
| Milestone closes an `OBS-*` observation or produces user-visible artifacts | `plan_engine.py advance` | Render advance summary | Prints `diagnose.py observations resolve OBS-NNN` hint when `OBS-*` appears; `phase-protocols.md` documents Deliverable Handoff Rule | `frontier-architect/tests/test_plan_engine.py` |
| Retrospective run with sibling `rules/.git` or stale `plan_ledger_export` | Dirty sibling repo or stale export | Follow `retrospective-recipe.md` | Recipe requires checking sibling `rules/.git` status and `plan_ledger_export.py --check` | `system-diagnostics/tests/test_token_baseline.py` |

## Milestone 1: Commit-hint hash contract, post-retrospective auto-refresh, and multi-hint path-scoped commits

- [x] **frontier-architect/scripts/plan_cli_output.py**: Tighten `HEADER` to explicitly require echoing the `commit: <cli> --commit <id>` line verbatim alongside the message and `files:` line.
- [x] **frontier-architect/scripts/plan_cli_retro.py**: Update the Commit Reminder to reference the refreshed `commit: <cli> --commit <id>` line and match `AGENTS.md` §5.
- [x] **AGENTS.md**: Align §5 Commit contract with `plan_cli_output.py` so agents always display `commit: <cli> --commit <id>` verbatim (also coordinate with `regress_audit_tools_and_planning6_followup_backlog` M5).
- [x] **frontier-architect/scripts/plan_telemetry.py**: At the end of `cmd_retrospective`, refresh `last_commit.json` after `plan_ledger_export` writes the ledger so the saved `advance` hint `<id>` does not go stale; print the fresh `files:` and `commit:` lines.
- [x] **system-diagnostics/scripts/commit_apply.py** and **system-diagnostics/scripts/commit_hint.py**: Store a ring buffer of the last 10 hints (`hints: {id: rec}`) and support path-scoped `--commit <id>` that commits only `<id>`'s recorded paths when their working-tree/index blob hashes match (preserving backward compatibility with legacy single-record `last_commit.json`).
- [x] **system-diagnostics/tests/test_commit_hint.py** and **frontier-architect/tests/test_plan_commit_hint.py**: Add unit tests for `HEADER` verbatim `--commit <id>` wording, post-`retrospective` auto-refresh keeping `Plan-Milestone:`, and multi-hint path-scoped `--commit <idA>` after a second hint or unrelated edit.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest system-diagnostics/tests/test_commit_hint.py frontier-architect/tests/test_plan_commit_hint.py -v`

## Milestone 2: Parent-CWD skills resolution, venv launcher support, Windows lock retry, and TestRules split

- [x] **frontier-architect/scripts/plan_state.py**: Update `_single_skills_repo()` to prefer `parent / "skills"` whenever `(parent / "skills" / ".git").exists()`, matching `transcript_list._resolve_git_root()`, so sibling `rules/.git` never causes a stray `.frontier/` in `config/`.
- [x] **frontier-architect/scripts/py.cmd** and **frontier-architect/scripts/py.sh**: Check `venv/` right after `.venv/` and before `VIRTUAL_ENV` or system Python.
- [x] **system-diagnostics/scripts/py.cmd** and **system-diagnostics/scripts/py.sh**: Mirror the `.venv` -> `venv` -> `VIRTUAL_ENV` lookup order to keep launchers consistent.
- [x] **frontier-architect/scripts/plan_state_io.py**: Add bounded retry/backoff for transient Windows `PermissionError` on `O_CREAT|O_EXCL` lock acquisition under parallel CI load.
- [x] **system-diagnostics/tests/test_retro_commit_check.py**: Split `TestRules` (currently 15 methods, over the `<= 12` class budget) into two cohesive `unittest.TestCase` classes.
- [x] **frontier-architect/tests/test_plan_state_io.py** and **frontier-architect/tests/test_plan_engine.py**: Add tests for sibling `rules/.git` + `skills/.git` resolution, `venv/` launcher fallback, and transient `PermissionError` lock retry.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest frontier-architect/tests/test_plan_state_io.py frontier-architect/tests/test_plan_engine.py system-diagnostics/tests/test_retro_commit_check.py -v`

## Milestone 3: Auditor complaint detection, proposal self-echo filtering, and subagent-overlap guidance

- [ ] **system-diagnostics/scripts/transcript_checks.py**: Exempt missing/forgotten/failure complaint questions (e.g., `didn't get`, `not getting`, `forgot`, `take so long`, `didn't see`) from `is_plain_question()` and extend `_CORRECTION_RE` so `?`-terminated complaints are counted.
- [ ] **system-diagnostics/scripts/transcript_proposals.py**: Strip markdown label prefixes before matching `Transcript audit:` and filter `Retrospective:`, `Root Cause Logged:`, and `Tool gap logged:` meta lines.
- [ ] **system-diagnostics/scripts/transcript_auditor.py**: Include top overlapped filenames in subagent-overlap notes so retros immediately surface which files caused re-reads.
- [ ] **frontier-architect/references/regress-audit-recipe.md**: Tighten subagent handoff phrasing to reinforce Axiom 4 verbatim line-numbered excerpts and zero parent re-reads of unedited swept files (respecting token baselines).
- [ ] **system-diagnostics/tests/test_transcript_auditor.py** and **system-diagnostics/tests/test_transcript_proposals.py**: Add regression tests for `?`-terminated missing-hash / deliverable / slow-test complaints, `Transcript audit:` / `Retrospective:` / `Root Cause Logged:` / `Tool gap logged:` filtering, and overlapped-filename reporting.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_transcript_*.py"`

## Milestone 4: Deliverable handoff rule, OBS closeout hint, and retrospective recipe evolutions

- [ ] **frontier-architect/references/phase-protocols.md**: Add the Deliverable Handoff Rule requiring creative/feature milestones to surface a user-visible deliverable (or preview/render path) and run check/smoke output before sign-off.
- [ ] **frontier-architect/scripts/plan_cli_output.py**: When a milestone text/note references `OBS-NNN`, print a copy-pasteable `diagnose.py observations resolve OBS-NNN` reminder hint alongside the advance summary.
- [ ] **frontier-architect/references/retrospective-recipe.md**: Add sibling `rules/.git` dirty-status check and `plan_ledger_export.py --check` staleness check to Part 1/Part 3 (trimming redundant wording as needed to stay within token baselines).
- [ ] **frontier-architect/tests/test_plan_commit_hint.py** and **system-diagnostics/tests/test_token_baseline.py**: Add unit test for `OBS-NNN` resolve hint and verify token/doc baselines remain green.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
