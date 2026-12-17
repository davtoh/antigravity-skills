# CI parity and tiers: turn PR #16 green and stop surprise CI failures (2026-12-17)

Source: `.TODO/learning_proposal_retro_14sess_pr16_1217.md` (decisions D1 to D3).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes go in `system-diagnostics/scripts/`. Files stay under 350 lines and functions under 40. `mini_ci_detect.py` (325 lines) and `plan_engine.py` (317) are close to the limit: put new logic in new files.

Milestones 1 and 5 run 3 to 4 minutes of tests, close to or over the 180 s default of `verify`: pass `--timeout 600` there.

## Which checks run when

Times measured on macOS on 2026-12-17.

| Tier | Runs | When | Time |
| :-- | :-- | :-- | :-- |
| Checks | validator, record checks, `regress-audit --no-tests` | every milestone, inside `advance` | about 10 s |
| Milestone tests | the milestone's own `Verifier:` command | every milestone, through `verify` | depends on the milestone |
| Full | Checks plus all four test suites (`ci --fast`) | last milestone of a plan, before opening a PR, or on request | about 3.5 min |
| GitHub | Full on Linux and Windows | every push | outside the session |

The `system-diagnostics` suite takes 164 s of the full run, and 99 s of that is the `test_observation_*` files.

## Milestone 1: Turn PR #16 green

- [x] **system-diagnostics/scripts/static_auditor.py** and **regress_checks.py**: count function lines with one shared helper that skips blank and comment-only lines.
- [x] **system-diagnostics/tests/**: both tools give the same length for a function with comments and blank lines, and both flag a function with 41 code lines.
- [x] **system-diagnostics/tests/test_observation_hud_capture_xml.py**: start Chrome without `--hide-scrollbars`; check the other tests that use this class still pass.
- [x] **system-diagnostics/tests/test_observation_hud_capture_forms.py**: run the multiple select case with forced space-taking scrollbars too, so a Mac catches this failure.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*.py"`

Done when the user has pushed and the GitHub run is green on Linux and Windows. Until then the scrollbar fix is UNVERIFIED there.

## Milestone 2: Captured scroll boxes keep their size

- [x] **system-diagnostics/assets/hud_capture_steps.js**: a content-box element with a space-taking scrollbar keeps its real width and height in the capture (today a 60px box is drawn 45px wide).
- [x] **system-diagnostics/tests/**: vertical, horizontal and both scrollbars, content-box and border-box, with forced space-taking scrollbars.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud_capture*.py"`

## Milestone 3: A 10-second check that matches GitHub

- [x] **system-diagnostics/scripts/regress_audit.py** and **regress_checks.py**: add a mode that reads uncommitted files. Today only committed code is compared, so a check before the commit misses the current milestone.
- [x] **system-diagnostics/scripts/mini_ci.py** plus a new module: `ci --checks` runs the Checks tier; `ci --fast` runs Checks first, then the suites, so cheap failures show up early.
- [x] **.github/workflows/ci.yml**: run the pull_request job for every base branch, so stacked PRs get the regress check.
- [x] **system-diagnostics/tests/**: fail when `ci.yml` has a check that `ci --fast` lacks; cover the uncommitted-file mode.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*ci*.py"; sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_regress*.py"`

## Milestone 4: Run each tier at the right moment

- [x] **frontier-architect/scripts/**: `advance` runs the Checks tier and prints the findings. On the last milestone it asks for a full `ci --fast` result when none is recorded for the current code.
- [x] **AGENTS.md** section 4: replace "always run the full test suites before committing" with the tier table.
- [x] **frontier-architect/references/phase-protocols.md** and **cli-cheatsheet.md**: same rule, linking to `AGENTS.md` section 4 instead of copying it.
- [x] **frontier-architect/tests/**: Checks run on every `advance`; the full run is requested only on the last milestone; a repo without these tools still advances.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"`

## Milestone 5: Nothing piles up unseen

- [x] **system-diagnostics/scripts/regress_checks.py**: each finding names the commit that introduced it (commits may change on rebases or format-patches).
- [x] **system-diagnostics/scripts/commit_hint_gate.py**: print the findings themselves, and ask for a fix or a recorded defect for each one.
- [x] **system-diagnostics/scripts/** (new module): `advance` and `commit-hint` print how many commits GitHub has not checked and the last CI result, and suggest a push at 5 or more. They never push, and print `UNVERIFIED` when `gh` is missing or offline.
- [x] **system-diagnostics/tests/**: cover the above with a fake `gh`, so tests never use the network.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
