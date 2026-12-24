# Retro Tooling Backlog: red branch first, honest counts, clear messages, audit signals (2026-12-23)

Source: `learning_proposal_retro_15sess_1223.md` (in `.TODO/` or `.TODO/archive/`; "finding n" is its Part 3). Decided on 2026-12-23: all three milestones; `ruff` and `mypy` in a git-ignored `.venv`; the edit-tools rule stays as text, with no hook.

Rules: one milestone = one commit = one `plan_engine.py advance`. Milestones are numbered in the order they run. Shared diagnostic fixes live in `system-diagnostics/scripts/`. No script over 350 lines and no function over 40; `plan_engine.py` (346) and `plan_pending_compiler.py` (348) are at the limit, so extract before adding. Reproduce each bug with a failing test first. Tests never call GitHub: fake the `gh` answer. No client data in files, fixtures or messages.

## Milestone 1: a red branch is seen before work starts, and commit counts are right (findings 1, 2, 3, 7)

- [x] **system-diagnostics/scripts/push_status.py**: when the branch has no finished run, use the newest finished run of any branch whose commit is an ancestor of HEAD. Count from `main` only if there is none, and say so.
- [x] **frontier-architect/scripts/plan_pending_compiler.py**: without an upstream, count the commits that are on no remote branch. With no remote at all, print "unknown", never 0.
- [x] **frontier-architect/scripts/plan_checks.py**: `plan_engine.py next` prints the last GitHub result when it is FAILED, with the run id. It must not slow `next` down or fail it when `gh` is missing or offline.
- [x] **frontier-architect/references/phase-protocols.md**: on `continue` with a FAILED result, ask with the question tool whether to fix it first. Stay inside the `continue` size budget.
- [x] **system-diagnostics/scripts/commit_hint_gate.py**: when skill docs or workflows changed, also run the contract tests that Checks run, and show a failure as a warning.
- [x] **system-diagnostics/tests/test_push_status.py** and the tests of the other changed modules: a new branch on top of a checked one, no upstream, no remote, a FAILED run, and `gh` missing.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: clear tool messages, and verify reads only its own runs (findings 4, 8, 9)

- [x] **frontier-architect/scripts/plan_verify.py**: merge only the runs started by the verifier itself (an id in the child's environment, stored in the run's state). A run started beside it changes nothing.
- [x] **frontier-architect/scripts/plan_lint.py**: warn when an `Order:` line disagrees with the milestone numbers, and ask to number them in the order they will run.
- [x] **system-diagnostics/scripts/observation_relink.py**: without `--path`, name the linked store and print the full command for it, instead of only "0 stored commit ids". Writing still needs `--path`.
- [x] **system-diagnostics/scripts/mini_ci_checks.py**: when checks fail, the last line names each one that failed.
- [x] **system-diagnostics/scripts/commit_hint.py**: a `--title` that starts with `type:` or `type(scope):` does not get a second prefix.
- [x] **system-diagnostics/scripts/mini_ci_record.py**: the Node version is part of what must match before a full pass is reused. One test for each case of this milestone.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: audit signals (findings 10, 11, 12, 13)

- [ ] **system-diagnostics/scripts/transcript_claude_render.py**: print a short `USER SAID` list per session with typed answers and messages sent after the first prompt. Add no cue words.
- [ ] **system-diagnostics/scripts/transcript_claude.py**: a call skipped by a pause and a safety denial are notes, not fails.
- [ ] **system-diagnostics/scripts/transcript_proposals.py**: "Better approach" and "Options" lines are not proposals.
- [ ] **frontier-architect/scripts/plan_scaffold.py**: a tool gap can be closed with the commit that fixed it, and `LEARN_QUEUE.md` hides closed gaps. Close the two that finding 13 names.
- [ ] **system-diagnostics/tests/test_transcript_missed_complaints.py** and the tests of the other changed modules: one test for each case, with neutral wording in the fixtures.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
