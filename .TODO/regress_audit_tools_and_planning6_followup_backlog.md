# Regress-audit follow-up backlog: tools-and-planning-6 (`624eeee` vs `9fc022c`)

- **Goal:** bring the docs back in line with the code changed since `dd24e6b`, and make the POSIX and Windows launchers pick the same Python.
- **Engine baseline:** `624eeee` vs merge-base `9fc022c` (`origin/main`). Base: 1220 passed, 1 failed, 6 skipped. HEAD: 2463 passed, 0 failed, 8 skipped.
- **Adjudicated engine findings:** `RA-WEAKENED-TESTS-030ae9` is intentional (the 5 removed tests were compared with their replacements at both refs). `RA-DESCRIPTION-DRIFT-c1c754` and `RA-DESCRIPTION-DRIFT-43032c` are shortened descriptions that keep their use cases and exclusions.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Items

## Milestone 1: say that after advance, commit-hint --title replaces only the subject…

- [x] **system-diagnostics/references/cli-reference.md**: say that after `advance`, `commit-hint --title` replaces only the subject description and keeps `[M<i>/<n>]`, the body and `Plan-Milestone:`; only another `--plan` starts a new message (`commit_hint.py` `_saved_plan_message`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 2: try ./.venv/bin/python before $VIRTUAL_ENV, as their py.cmd and the…

- [x] **app-debugger/scripts/py.sh**, **refactor-monolith/scripts/py.sh**: try `./.venv/bin/python` before `$VIRTUAL_ENV`, as their `py.cmd` and the other two `py.sh` launchers do; cover it in `frontier-architect/tests/test_py_launcher.py` and correct the launcher order in the three `claude-adapter.md` / `cli-cheatsheet.md` descriptions.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 3: document the timeout delta and the test-timeout finding (with last…

- [x] **frontier-architect/references/regress-audit-recipe.md**, **system-diagnostics/references/cli-reference.md**: document the `timeout` delta and the `test-timeout` finding (with `last running`), and state that a timeout gives `Unverified`, never `Regressed`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 4: describe USER SAID for Gemini as well as Claude, and say when Gemini…

- [ ] **system-diagnostics/references/cli-reference.md**: describe `USER SAID` for Gemini as well as Claude, and say when Gemini hook denials are counted as `hook_fail`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 5: document plan_engine.py advance --title, and that the commit: line…

- [ ] **frontier-architect/references/cli-cheatsheet.md**, **system-diagnostics/references/run-state-and-guards.md**: document `plan_engine.py advance --title`, and that the `commit:` line prints `diagnose.py commit-hint` when the PATH shim is absent.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
