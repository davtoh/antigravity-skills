# Commit Hint, Message First: the Tool Makes the Commit, Nobody Copies a Heredoc (2026-12-21)

Source: a commit (`908b362`, and earlier `3bd9319`) whose message began with the `git commit -F - <<'EOF'` wrapper. Causes: `commit-hint` and `advance` print the message and the command as one block, a chat copy button copies the whole block, the heredoc does not run in PowerShell, and the skill never fixed a layout, so sessions improvise.

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared code lives in `system-diagnostics/scripts/`. Keep every script under 350 lines (current: `commit_hint.py` [232L], `plan_commit_hint.py` [178L], `plan_cli_helpers.py` [325L], `plan_missing.py` [57L]) and every function under 40 lines. No client data in files, fixtures or messages (`diagnose.py leak-scan --pending`).

## Design invariants

- **Same message for everyone**: the arguments and the working tree decide the message. The audience changes only the presentation and how consent is given.
- **Audience is detected, never required**: `--for human|agent` wins; else `CLAUDECODE` or `FRONTIER_AGENT=1` means agent; else stdout is a terminal means human; else agent.
- **Consent is explicit**: a person types `y` at the prompt; an agent runs `--commit <id>` only after the user said yes in chat.
- **The id binds what was approved**: `id` = short hash of the message, the listed paths and their working-tree blobs. `--commit <id>` refuses with a fresh hint if any of them changed.
- **Unstaged is the normal case**: agents show the hint before anything is staged. With an empty index the message covers every change, the output names the files (new files by name), and `--commit` stages exactly those paths (`git add -A -- <paths>`, so deletions count). Nobody is told to run `git add`. With a non-empty index the message covers the staged files only, and `--commit` commits what is staged.
- **Verification is honest**: `--verify` wins; else a passing recorded verify for the same tree; else `Verification: not run`. A guessed command is never written as if it ran.

## Milestone 1: One Commit Path and the New Output (system-diagnostics)

*Active Execution Target.*

- [x] **system-diagnostics/scripts/commit_apply.py** (new): `change_set(root)` (staged set, or every change when nothing is staged, ignoring `.diagnostics/`, `.frontier/`, `.refactor/`); `fingerprint(message, paths)`; `apply(root, message, paths, staged, trailers)`, which stages the listed paths when the index was empty and runs `git commit -F -` with the message on stdin. Refuse on: placeholder title, leak-scan hit (message and trailers), id mismatch, merge/rebase/cherry-pick in progress, a clean tree. Git hook failures pass through with git's exit code and stderr.
- [x] **system-diagnostics/scripts/commit_audience.py** (new): `detect(args)` per the invariant, plus `render_human()` and `render_agent()`. Agent output: the message, then `files: 7 (2 new: a.py, b.py)`, then `commit: commit-hint --commit <id>`. Human output: the same message, then `Commit 7 files (2 new) with this message? [y/e/N]`, where `e` runs `git commit -e -F -` prefilled. A non-interactive human (`--yes` absent, no stdin terminal) falls back to the agent layout.
- [x] **system-diagnostics/scripts/commit_hint.py**: drop `build_hint` and `_heredoc`; add `--commit <id>`, a repeatable `--trailer` (applied after the id check, leak-scanned, for harness attribution such as Co-Authored-By) and `--for`; build the message from `change_set`; the verification rule above. `--message-only` and `--copy` keep printing or copying the message alone. `--json` keeps `suggested_commit` (now the commit line) and adds `id`, `paths`, `staged`.
- [x] **system-diagnostics/tests/test_commit_apply.py** (new) and **system-diagnostics/tests/test_commit_hint.py**: temp git repos (paths `.resolve()`d), covering: nothing staged with new and deleted files, a partly staged index, a stale id after an edit, a placeholder title, a leak only in `--trailer`, a merge in progress, a pre-commit hook that fails, audience detection order, the `e` path with a stub editor, and that no output contains `<<'EOF'`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_commit_apply.py system-diagnostics/tests/test_commit_hint.py`

## Milestone 2: advance and plan init Use the Same Path (frontier-architect)

*Deferred to Next Turn / Milestone.*

- [x] **frontier-architect/scripts/plan_commit_hint.py**: `render_heredoc` becomes `render_message`; save the advance message with its id and paths to `.frontier/last_commit.json`, so `commit-hint --commit <id>` reuses it (with the `Plan-Milestone` trailer) instead of rebuilding.
- [x] **frontier-architect/scripts/plan_cli_output.py** (new, moved out of `plan_cli_helpers.py`): `_print_commit_block` prints the agent layout, never "PASTE VERBATIM"; `plan_cli_helpers.py` imports it and shrinks.
- [x] **frontier-architect/scripts/plan_missing.py**: same layout for the `init` suggestion.
- [x] **frontier-architect/tests/** (`test_plan_engine.py`, `test_plan_drift.py`, `test_plan_missing.py`, `test_plan_leak_refusal.py`, `test_plan_milestone_verify.py`): assert the new layout, the stored id, and reuse by `--commit`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"`

## Milestone 3: Guard, Agent Contract and Docs

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/scripts/** (the `ci --checks` record checks): flag a commit not yet pushed whose message contains `git commit -F` or `<<'EOF'`; `commit-hint` and `advance` print the same finding.
- [ ] **AGENTS.md** §5, **frontier-architect/references/phase-protocols.md**, **frontier-architect/references/claude-adapter.md**, **frontier-architect/references/retrospective-recipe.md**, **frontier-architect/references/regress-audit-recipe.md**, **system-diagnostics/references/cli-reference.md**, **system-diagnostics/references/run-state-and-guards.md**: the agent contract. Show the message in a `text` block and the `files:` line, ask "Commit these N files with this message?", on yes run `commit-hint --commit <id>` (Claude adds `--trailer "Co-Authored-By: ..."`), on no stop. Never print `git add` advice or rewrite the message.
- [ ] **frontier-architect/evals/commit-hint-echo-pressure/** and **system-diagnostics/tests/test_skill_evals.py**: graders check the `text` block, the question and no heredoc.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Agent, nothing staged, new files | Agent runs `commit-hint` after edits | Message, `files:` line naming new files, `commit:` line; no `git add` advice | `test_commit_hint.py` |
| User says yes | Agent runs `--commit <id>` | Stages exactly the listed paths, commits, prints the SHA | `test_commit_apply.py` |
| User edits a file after approval | `--commit <old id>` | Refuses and prints a fresh hint with a new id | `test_commit_apply.py` |
| User staged a subset | `commit-hint` with a non-empty index | Message covers the staged files only; unstaged files untouched | `test_commit_apply.py` |
| Person at a terminal | `git commit-hint` or the PATH shim | Message plus `[y/e/N]`; `y` commits, `e` opens the editor, `N` exits 0 | `test_commit_hint.py` |
| Windows / PowerShell | Any of the above | Works: no heredoc anywhere | `test_commit_hint.py` |
| Claude attribution | `--commit <id> --trailer "Co-Authored-By: ..."` | Trailer appended after the id check, leak-scanned | `test_commit_apply.py` |
| advance finished a milestone | `plan_engine.py advance` | Same agent layout; `--commit <id>` reuses the stored message with `Plan-Milestone` | `test_plan_engine.py` |
| Wrapper slipped into a commit | Unpushed commit message holds `git commit -F` | `ci --checks`, `commit-hint` and `advance` flag it | Milestone 3 tests |
