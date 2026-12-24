# Retro Tooling Backlog: commit-hint reliability, Gemini auditor parity, and regress-audit hygiene (2026-12-24)

Source: `learning_proposal_retro_24sess_1224.md` (24-session retrospective, `2026-12-21` to `2026-12-24`). Approved decisions A1–A6: register all 5 `commit-hint` / `plan_backlog` / `plan_verify` / `transcript_auditor` SSOT fixes, Gemini auditor parity, and regress-audit recipe evolution. All 3 repos pushed and CI green as of `2026-12-24T04:54Z` (`skills` `51f599a` run `51513015422`, `intelligent_tracker` `50a8fa2`, `enterprise_website` `90a6d67`).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Enforce `< 350L` file and `<= 40L` function budgets. Reproduce each bug with a failing test first. No client data in files, fixtures, or messages.

## Milestone 1: Commit-hint subjects, milestone-preserving title overrides, Windows verify, and CLI hint

*Active Execution Target.*

- [x] **frontier-architect/scripts/plan_backlog.py**: strip leading bold file paths (`**path**:`) in `_summary()` before truncating so milestone titles start with the action verb rather than filenames or mid-sentence chops.
- [x] **frontier-architect/scripts/plan_commit_hint.py**: strip full `dir/file` path tokens (not just basenames) in `_strip_filenames()` so generated subjects never leave dangling directory prefixes.
- [x] **system-diagnostics/scripts/commit_hint.py** and **frontier-architect/scripts/plan_engine.py**: preserve `[M<i>/<n>]` and `Plan-Milestone:` when `--title` revises a saved `advance` message in `_saved_plan_message()`, add `--title` to `plan_engine.py advance`, and warn on `commit-hint --commit` when a `Plan-Milestone` message still carries `Verification: not run`.
- [x] **frontier-architect/scripts/plan_verify.py**: rewrite leading `sh <path>/py.sh` to `<path>\py.cmd` on Windows (`os.name == "nt"`) in `_normalize_verify_cmd()` so portable plans verify natively on Windows PowerShell without manual `--command` overrides.
- [x] **system-diagnostics/scripts/commit_audience.py**: print `diagnose.py commit-hint --commit <id>` when the bare `commit-hint` shim is not on `PATH` so agents never misroute to `plan_engine.py commit-hint`.
- [x] **frontier-architect/tests/** and **system-diagnostics/tests/**: add failing-first unit tests for backlog action-first summaries, path-token stripping, title override preserving milestone tags/trailers, Windows `sh py.sh` normalization, and `diagnose.py commit-hint` fallback output.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: Message-first commit-hint auditor detection and Gemini transcript/commit parity

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/scripts/transcript_auditor.py** and **system-diagnostics/scripts/transcript_claude.py**: share message-first `has_commit_hint` detection (`commit-hint --commit`, `files:` + `Verification:`, `Suggested Commit` / `commit:` markers) so compliant message-first sessions are not falsely flagged `without commit-hint block`.
- [x] **system-diagnostics/scripts/retro_commit_scope.py**: parse stringified JSON tool `args` via `transcript_io._tool_args` and recognize child `skills/` repos under a non-git parent cwd (`config/` -> `config/skills/`) so `COMMITS` checks run on Gemini sessions.
- [x] **system-diagnostics/scripts/transcript_auditor.py** and **system-diagnostics/scripts/transcript_checks.py**: add `user_messages` (`USER SAID`) and `hook_blocks` extraction and rendering for Gemini sessions (parity with `transcript_claude*`).
- [x] **system-diagnostics/tests/**: add unit/contract tests in `test_transcript_auditor.py`, `test_retro_commit_check.py`, and `test_transcript_missed_complaints.py` covering message-first `has_commit_hint`, Gemini `COMMITS` checks, Gemini `USER SAID`, and Gemini `hook_blocks`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: Recipe evolution for regress-audit parent-cwd and subagent overlap

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/references/regress-audit-recipe.md**: add a pre-flight step to resolve a child `skills/` git repo before reading `AGENTS.md` or running `git rev-parse`, and require subagents to return exact line quotes/snippets with zero parent re-reads of unedited swept files.
- [x] **frontier-architect/references/retrospective-recipe.md**: add the same child `skills/` pre-flight check before reading scaffolds or retro history.
- [x] **system-diagnostics/tests/test_token_baseline.py** and skill eval/contract tests: verify doc budgets and contract assertions remain green.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected Outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Backlog item starts with `**dir/file.py**: verb ...` | 0-milestone backlog file | `plan_engine.py init --backlog` + `advance` | Milestone title & subject start with action verb; no dangling `dir/` path tokens | `test_plan_backlog.py`, `test_plan_commit_hint.py` |
| Override commit subject on advanced milestone | `advance` saved `.frontier/last_commit.json` | `commit-hint --title "<imperative>"` (or `advance --title`) | Keeps `[M<i>/<n>]` tag and `Plan-Milestone:` trailer | `test_commit_hint.py`, `test_plan_engine.py` |
| Windows verify on `sh .../py.sh` plan | `os.name == "nt"`, no `sh` on `PATH` | `plan_engine.py verify` | Rewrites leading `sh <path>/py.sh` to `<path>\py.cmd` and executes | `test_plan_verify.py` |
| `commit-hint` shim absent from `PATH` | Agent runs `commit-hint` via `diagnose.py` | Print agent layout | Prints `diagnose.py commit-hint --commit <id>` | `test_commit_hint.py` |
| Message-first commit hint in Gemini/Claude log | Session echoes `files:` + `Verification:` + `commit:` | `diagnose.py transcript-audit` | Reports `has_commit_hint: true` with no false flag | `test_transcript_auditor.py` |
| Gemini session with stringified JSON `args` or parent cwd | Log references `config/skills/` edits | `retro_commit_check.attach` | Attaches `commit_check` (`COMMITS` lines) | `test_retro_commit_check.py` |
| Gemini session with follow-up complaint or hook deny | Multi-turn Gemini transcript | `diagnose.py transcript-audit` | Emits `USER SAID` and `hook_blocks` notes | `test_transcript_missed_complaints.py` |
| `regress-audit` / `retrospective` started in `config/` | Non-git parent dir with `skills/.git` | Follow recipe pre-flight | Resolves `skills/` before reading `AGENTS.md` or running `git rev-parse`; zero subagent overlap reads | `test_token_baseline.py` + contract tests |
