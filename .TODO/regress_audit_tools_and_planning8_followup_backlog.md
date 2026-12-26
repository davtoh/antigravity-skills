# Regress-audit follow-up backlog: tools-and-planning-8 (`8f9b227` vs `9fc022c`)

- **Goal:** fix the 7 verified doc-sweep, schema/contract, and launcher edge-case findings (D1-D7) from the `feature/tools-and-planning-8` regress-audit.
- **Engine baseline:** `8f9b227` vs merge-base `9fc022c` (`origin/main`, 217 commits ahead). Base: 1223 passed, 1 failed (`test_contract_snapshot.TestAuxiliaryInspectionTools.test_optional_tool_discovery_with_custom_env`), 3 skipped. HEAD: 2660 passed, 0 failed, 37 skipped (`+1471` added, `2` relocated, `5` removed, `skip_delta: +34`, `more_skips: false`).
- **Adjudicated engine findings:** `RA-WEAKENED-TESTS-030ae9` (5 tests removed) was verified intentional — all 5 were renamed/superseded with direct replacements in the same commits (`26784ee`, `300b82a`, `06bc04d`, `e945e59`, `b9fef04`). `RA-DESCRIPTION-DRIFT-c1c754` (`app-debugger/SKILL.md`) and `RA-DESCRIPTION-DRIFT-43032c` (`refactor-monolith/SKILL.md`) are info only.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Items

## Milestone 1: Fix regress-audit doc and schema mismatches (D1-D5, D7):

- [x] **Fix regress-audit doc and schema mismatches** (D1-D5, D7):
  - [x] `frontier-architect/references/retrospective-recipe.md`: replace or clarify the non-existent `TIMEOUT` marker at line 39 (point to `diagnose.py runs list` / exit `124` in `- FAIL` snippets).
  - [x] `frontier-architect/references/cli-cheatsheet.md`: change `PE advance` at line 15 so `--commit <sha>` is optional (`[--commit <sha>]`) and include `[--title "<t>"]` to match `plan_engine.py:300-302`.
  - [x] `frontier-architect/references/phase-protocols.md`: note at line 59 that `observations resolve` does not follow `.diagnostics/observation_store` and needs `--path <store>` when linked.
  - [x] `system-diagnostics/references/observation_contract.schema.json`: add `forbidden_target`, `fetch_failed`, and `fetch_timeout` to `error.properties.error.enum` (line 111), and add `"full": {"type": "boolean"}` to `record.window` (line 34).
  - [x] `system-diagnostics/references/observation-connector-contract.md`: list `forbidden_target`, `fetch_failed`, and `fetch_timeout` in the error codes rule (line 13), and mention `POST /observations/import` alongside `/observations/{id}/screenshot` for the `8 * 1024 * 1024 + 1` body cap (line 164).
  - [x] `app-debugger/SKILL.md`: fix Step 2 numbering order at lines 64-65 (`5.` before `6.`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 2: Check Windows python.exe in py.sh launchers (D6):

- [x] **Check Windows `.venv/Scripts/python.exe` in `py.sh` launchers** (D6):
  - [x] `frontier-architect/scripts/py.sh`, `system-diagnostics/scripts/py.sh`, `refactor-monolith/scripts/py.sh`, `app-debugger/scripts/py.sh`: check `$PWD/.venv/Scripts/python.exe` and `$VIRTUAL_ENV/Scripts/python.exe` after `bin/python` so Windows Git Bash / MSYS2 `sh .../py.sh` uses the workspace `.venv` (keeping all 4 copies byte-identical and LF-only).
  - [x] `frontier-architect/tests/test_py_launcher.py`: add coverage verifying `py.sh` resolves `.venv/Scripts/python.exe` when `bin/python` is absent and all 4 launchers remain identical.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
