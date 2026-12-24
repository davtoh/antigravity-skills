# Retro Tooling Backlog: whole commit subjects, true learning records, less repeated work (2026-12-24)

Source: `learning_proposal_retro_9sess_1224.md` (in `.TODO/` or `.TODO/archive/`; "finding n" is its Part 3). Decided on 2026-12-24: all three milestones, plus the two new `transcript-audit` lines in Milestone 2. The lint and type findings have their own plan, `lint_and_type_cleanup_backlog`.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. No script over 350 lines and no function over 40; `plan_engine.py` (345), `plan_cli_helpers.py` (331), `plan_telemetry.py` (329) and `transcript_checks.py` (327) are near the limit, so extract before adding. Reproduce each bug with a failing test first. Tests never call GitHub: fake the `gh` answer. No client data in files, fixtures or messages.

## Milestone 1: whole commit subjects, and no request for a known session id (findings 1, 9)

*Active Execution Target.*

- [x] **frontier-architect/scripts/plan_backlog.py**: when an item is longer than a title, cut it at the last clause boundary that fits (comma, semicolon, colon, opening parenthesis, or before "and"), never inside a clause. When no boundary fits, cut at a word as today. `init --backlog` lists each shortened title and says that the heading can be edited.
- [x] **frontier-architect/scripts/plan_commit_hint.py**: `clean_subject` keeps the case of the title, so `$VIRTUAL_ENV` and `USER SAID` stay readable. Only an ordinary capitalized first word is lowercased.
- [x] **frontier-architect/scripts/plan_cli_helpers.py** and **frontier-architect/scripts/plan_engine.py**: when the session id is known (`plan_sessions.current_session`), the `retrospective` command in the `advance` messages has no `--cid <cid>`. Without a known id the placeholder stays.
- [x] **frontier-architect/references/phase-protocols.md**: say that `--cid` is needed only when the tool cannot find the session itself. Stay inside the `continue` size budget.
- [x] **frontier-architect/tests/test_plan_backlog.py** and **frontier-architect/tests/test_plan_commit_hint.py**: the five items of `regress_audit_tools_and_planning6_followup_backlog` as cases, a title with no boundary, names in capitals, and the `advance` message with and without a known session.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: learning records that stay true, and a more exact audit (findings 2, 3, 4, 8, and Part 5 D)

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/scripts/plan_telemetry.py**: refresh `.frontier/LEARN_QUEUE.md` on every `retrospective`, not only when the plan is completed.
- [x] **frontier-architect/scripts/plan_ledger_export.py**: a `[fixed]` mark wins over an open copy of the same gap, whichever side has it, and nothing else in the merge changes. The STALE message says which side is behind and names the command for that case.
- [x] **frontier-architect/scripts/plan_gap_close.py**: `advance` names open tool gaps that mention a file changed in the milestone, with the `--close-gap` command. It never closes one itself. Then close the two gaps that are already fixed: "plan_engine verify adopts any diagnose run" (`776c25b`) and "regress-audit deletes the log" (`9b0bbdc`).
- [x] **system-diagnostics/scripts/transcript_checks.py** and **system-diagnostics/scripts/transcript_proposals.py**: recognize `commit-hint` with other flags before `--commit`. The hook note says how many denials were counted when only some were. A status line such as "**Backlog:** ... is registered" is not a proposal.
- [x] **system-diagnostics/scripts/transcript_claude_render.py**: print agent time and waiting time (from a question to its answer) for each session, and name each GitHub run that more than one audited session opened.
- [x] **system-diagnostics/tests/** and **frontier-architect/tests/**: one failing test first for each case above, with neutral wording in the fixtures.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: less repeated work (findings 5, 6)

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/scripts/push_status.py**: a command records that a failed GitHub run is explained by a commit. The record is local, belongs to that run id only, and is ignored when the commit is not an ancestor of HEAD. It never turns a failed run into a passed one.
- [x] **frontier-architect/scripts/plan_checks.py**: for a recorded run, `plan_engine.py next` prints one line with the run, the commit and "not confirmed until pushed", instead of the full warning. A newer failed run gets the full warning again.
- [x] **frontier-architect/references/phase-protocols.md**: after finding the cause of a red run, record it. Stay inside the `continue` size budget.
- [x] **frontier-architect/references/regress-audit-recipe.md** and **frontier-architect/references/retrospective-recipe.md**: when registering a backlog, put doc-only items with the same verifier in one milestone. Code changes keep one milestone each.
- [x] **system-diagnostics/tests/test_push_status.py** and **frontier-architect/tests/test_plan_checks.py**: a recorded run, a newer failed run, a commit that is no longer an ancestor, and `gh` missing.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Long backlog item with a clause boundary | Item over 72 characters | `init --backlog`, then `advance` | Title and subject end at the boundary, names keep their case | `test_plan_backlog.py`, `test_plan_commit_hint.py` |
| Gap closed on another machine | Export has `[fixed]`, local ledger has it open | Export the ledger | The mark survives | `test_plan_ledger_export.py` |
| Gap closed here | Local ledger has `[fixed]`, export has it open | Export the ledger | The mark is written | `test_plan_ledger_export.py` |
| Red run already explained | Record names an ancestor of HEAD | `plan_engine.py next` | One line, still marked as not confirmed | `test_plan_checks.py` |
| Red run explained, then history rewritten | Recorded commit is no longer an ancestor | `plan_engine.py next` | Full warning | `test_push_status.py` |
