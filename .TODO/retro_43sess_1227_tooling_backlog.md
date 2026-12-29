# Retro Tooling Backlog: Trace Credential Redaction, Commit-Scope & Master Sync, Proposal Dedup, and Recipe Evolutions (2026-12-27)

Source: `learning_proposal_retro_43sess_1227.md` (43-session cross-repo retrospective, `2026-12-24` to `2026-12-28`, 1 prior-retro anchor + 42 execution/audit sessions across 5 repos). Approved decisions A1–A6.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Enforce `< 350L` file and `<= 40L` function budgets. Reproduce each bug with a failing test first. Never include plaintext credentials, tokens, or client data in files, fixtures, or messages.

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected Outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Exception log contains `scheme://user:pass@host/path` or bearer token | Unhandled error / logger message | `trace_recorder` writes catalog & `trace_cli` renders | Credentials replaced with `<redacted>` both on disk and in stdout | `system-diagnostics/tests/test_trace_recorder.py` |
| `transcript-audit` invoked from parent `config/` containing both `rules/.git` and `skills/.git` | Session edited files in `skills/` | `transcript_list._resolve_git_root()` + `retro_commit_check.attach()` | Resolves `skills/` and attaches `COMMITS` checks instead of silently dropping them | `system-diagnostics/tests/test_retro_commit_check.py` |
| Master Roadmap milestone has `0` direct checkboxes and completed child plan | Child plan `status == "completed"` | `plan_engine.py advance` / `status` | Milestone and parent roadmap show `completed` consistently in `status`, `plan-status`, and `LEARN_QUEUE.md` | `frontier-architect/tests/test_plan_engine.py` |
| Session emits `**Next Milestone**:` or `Transcript audit:` bullet or already-queued `/learn` candidate | `transcript-audit` proposal extraction | `transcript_proposals.attach()` | Noise lines dropped; already-queued items not re-emitted as unadopted duplicates | `system-diagnostics/tests/test_transcript_proposals.py` |
| Truncated background `diagnose.py tests` exits 1, or user cancels `plan_only_edits` session | Transcript contains bg test fail or `CORRECTION` cancel | `diagnose.py transcript-audit` | Bg test fail counted as `audit_catch`; cancelled `plan_only_edits` session not flagged `without commit-hint block` | `system-diagnostics/tests/test_transcript_auditor.py` |
| Agent mistakenly invokes `plan_engine.py commit-hint` | CLI invocation | `plan_engine.py commit-hint` | Exits cleanly with non-zero code and prints redirect to `diagnose.py commit-hint` | `frontier-architect/tests/test_plan_engine.py` |
| Audit or regress-audit modifies files or delegates sweeps | Subagent returns findings; edits written | Follow updated recipes | Zero parent overlap reads on unedited swept files; `commit-hint` block emitted; `compile-pending` eval passes | `system-diagnostics/tests/test_token_baseline.py` |

## Milestone 1: scrub scheme://user:pass@, bearer tokens

- [x] **system-diagnostics/scripts/trace_recorder.py** and **system-diagnostics/scripts/trace_cli.py**: scrub `scheme://user:pass@`, bearer tokens, and secret query parameters on trace write (`trace_recorder.py`) and render (`trace_cli.py`), with failing-first unit tests covering RTSP/HTTP URIs, `Authorization: Bearer ...`, and query tokens (`token=`, `password=`, `api_key=`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: update _resolve_git_root() to prefer (root / "skills") whenever (root /…

- [x] **system-diagnostics/scripts/transcript_list.py** and **system-diagnostics/scripts/retro_commit_check.py**: update `_resolve_git_root()` to prefer `(root / "skills")` whenever `(root / "skills" / ".git").exists()` even when sibling git repos (e.g., `rules/.git`) coexist, and support optional `--repos` / multi-repo commit checks in `retro_commit_check.attach`, with unit tests.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: keep 0-task Master Roadmap milestones transitioned to

- [x] **frontier-architect/scripts/plan_state.py** and **frontier-architect/scripts/plan_engine_sync.py**: keep 0-task Master Roadmap milestones transitioned to and preserved as `completed` when their linked child plan has `status == "completed"` so `plan_engine.py status` agrees with `plan-status` and `LEARN_QUEUE.md`, with unit tests.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 4: filter Next Milestone headers

- [x] **system-diagnostics/scripts/transcript_proposals.py**: filter `**Next Milestone**` headers and `Transcript audit:` self-echoes from extracted proposals and deduplicate candidates against `.frontier/LEARN_QUEUE.md` (not only `.TODO/` plans), with unit tests.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 5: classify truncated background diagnose.py tests exit-1 failures as…

- [x] **system-diagnostics/scripts/transcript_checks.py** and **system-diagnostics/scripts/transcript_auditor.py**: classify truncated background `diagnose.py tests` exit-1 failures as `audit_catch` instead of `cmd_fail`, and skip `without commit-hint block` flags on user-cancelled `plan_only_edits` sessions with zero repo commits, with unit tests.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 6: print a concise redirect hint

- [x] **frontier-architect/scripts/plan_engine.py**: print a concise redirect hint (`use diagnose.py commit-hint`) when an unrecognized `commit-hint` subcommand is passed to `plan_engine.py`, with unit tests.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 7: audit-recipe.md, frontier-architect/references/regress-audit-recipe.md

- [x] **frontier-architect/references/audit-recipe.md**, **frontier-architect/references/regress-audit-recipe.md**, **frontier-architect/evals/evals.json**, and `rules/windows_shell_hygiene.md` (if in scope; note `rules/` is a sibling git repo outside `skills/.git`): require `diagnose.py commit-hint` at close of any audit/regress-audit that modifies files; tighten `regress-audit` subagent handoff to verbatim line-numbered excerpts with zero parent re-reads of unedited swept files; add a `compile-pending` eval entry to `frontier-architect/evals/evals.json` (`RA-UNCOVERED-MODE-e3bcff`); document `git grep -- <path>` and stripping `Command exited...` headers from `output.txt` before JSON parsing; keep doc/token baselines green.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
