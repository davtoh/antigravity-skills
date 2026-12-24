# Retro Tooling Backlog: fast and honest verification, true and cheap records (2026-12-24)

Source: `learning_proposal_retro_16sess_1224.md` (in `.TODO/` or `.TODO/archive/`; "finding n" is its Part 3). Decided on 2026-12-24: both milestones, plus the two additions of Part 5 D. The edit-tools rule was relaxed in `AGENTS.md` Rule 8, so no hook enforces it.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. No script over 350 lines and no function over 40; `plan_engine.py` (348), `plan_scaffold.py` (336), `transcript_checks.py` (329) and `plan_verify.py` (323) are near the limit, so extract before adding. Reproduce each bug with a failing test first. No client data in files, fixtures or messages.

## Milestone 1: fast and honest verification (findings 1, 2a, 2b)

*Active Execution Target.*

- [ ] **frontier-architect/scripts/plan_verify.py**: when the verifier is a `unittest discover` whose pattern matches several files, run it through `system-diagnostics/scripts/mini_ci_parallel.py` (its `expand` already splits such a step). Run the command as written when that script is missing, when the pattern cannot be split, or when the verifier chains other commands that cannot be split. The recorded command and the commit text stay the plan's own short command, and the output says that it ran in parallel parts.
- [ ] **.claude/hooks/block_piped_verifiers.py**: with `run_in_background`, deny a verifier when any later command can replace its exit code (`echo exit $?; tail ...`, `echo ...; grep ...`), not only a final `echo`. `rc=$?; ...; exit $rc` and `&&` chains stay allowed.
- [ ] **frontier-architect/scripts/plan_engine.py**: `advance` refuses, before it changes the plan or the ledger, when the last recorded verify of that milestone failed, and names the command to run. A milestone with no recorded verify keeps today's warning.
- [ ] **frontier-architect/tests/test_plan_verify.py**, **frontier-architect/tests/test_plan_milestone_verify.py** and **system-diagnostics/tests/test_block_piped_verifiers_hook.py**: one failing test first for each case above and for each row of the matrix.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: true and cheap records (findings 3, 4, 5, 7, 8, 10, and Part 5 D)

*Deferred to Next Turn / Milestone.*

- [ ] **.TODO/ledger/** and **frontier-architect/references/retrospective-recipe.md**: with `retrospective --close-gap`, close the gaps already fixed by `9ac797e` (an export reopens closed gaps; the hook note overstates the count; the timeout test) and `0ec7284` (titles cut mid-phrase). Confirm each fix in the code first. Close the two slow-verifier gaps with the Milestone 1 commit. In Part 3, the recipe says to check each open tool gap against the commits made since it was logged.
- [ ] **frontier-architect/scripts/plan_digest.py**: a queue rebuild reuses the result of each plan whose files did not change. It takes about 10 s today with 56 plans and starts 378 child processes; the target is under 2 s when one plan changed. The content of the queue stays the same. A backfill that changes a plan's step or retry counts also refreshes that plan's export (finding 10).
- [ ] **system-diagnostics/scripts/audit_stages.py** and **frontier-architect/scripts/plan_engine.py**: `audit` skips mypy when the target has no Python files, so such a folder is no longer `DEFECTS_FOUND`; `status` prints the baseline command on one short line.
- [ ] **system-diagnostics/scripts/transcript_claude_checks.py** and **system-diagnostics/scripts/transcript_claude_time.py**: list tracked files that a shell command edited, as information and not as a failure, and do not set `plan_only_edits` for such a session. Name a command that took over 2 minutes in more than one audited session.
- [ ] **system-diagnostics/tests/** and **frontier-architect/tests/**: one failing test first for each code change above, with neutral wording in the fixtures.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Wide verifier | `unittest discover` pattern matches several files | `plan_engine.py verify` | Runs in parallel parts, same number of tests, short recorded command | `test_plan_verify.py` |
| Wide verifier with a failure | One file fails | `plan_engine.py verify` | Exit is not 0 and the failure is shown | `test_plan_verify.py` |
| Skill installed alone | `mini_ci_parallel.py` is missing | `plan_engine.py verify` | Runs as written | `test_plan_verify.py` |
| Hidden background failure | `verify > f; echo exit $?; tail f` in the background | Hook | Denied, with the form that keeps the exit code | `test_block_piped_verifiers_hook.py` |
| Failed verify | Last recorded verify is not 0 | `plan_engine.py advance` | Refused; plan and ledger unchanged | `test_plan_milestone_verify.py` |
| Failed, then passed | A later verify passed | `plan_engine.py advance` | Advances as today | `test_plan_milestone_verify.py` |
| Unchanged plans | One plan changed since the last rebuild | `retrospective` | Same queue content, under 2 s | `test_plan_digest.py` |
