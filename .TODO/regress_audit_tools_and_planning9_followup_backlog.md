# Regress-audit & CI follow-up backlog: tools-and-planning-9 (`2576b65` vs `9fc022c`)

- **Goal:** fix the deterministic CI/regress-audit failure (`RA-STILL-FAILING-6e4e7d`, GitHub Actions runs `52479795706` PR & `52479783468` push on `ubuntu-latest`), tighten `regress-audit` failure classification when base also fails an unrelated test, and close the 3 verified doc/schema contradictions (`Sweep-1`–`Sweep-3`).
- **Baseline:** `2576b65` vs `9fc022c` (`merge-base:origin/main`, clean tree). Base: 1220 passed, 1 failed (`test_contract_snapshot.TestAuxiliaryInspectionTools.test_optional_tool_discovery_with_custom_env` — fixed at HEAD), 6 skipped. HEAD: 2715 passed, 2 failed, 12 skipped (`+1503` added, `2` relocated, `5` removed). Isolated re-run reproduced `ExtensionHudTests.test_reload_keeps_it_on_and_a_second_click_hides_it` deterministically (`AttributeError: 'ExtensionHudTests' object has no attribute 'reload'`, matching GitHub Actions `ubuntu-latest`: 2708 passed, 1 failed, 12 skipped); `test_record_twice_and_options_reach_the_tap` passed in isolation and on CI.
- **Adjudicated engine findings:** `RA-WEAKENED-TESTS-030ae9` (5 removed test names) verified intentional replacements (`26784ee`, `300b82a`, `06bc04d`, `e945e59`, `b9fef04`). `RA-DESCRIPTION-DRIFT-c1c754` and `RA-DESCRIPTION-DRIFT-43032c` are info-only.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Items

## Milestone 1: Fix ExtensionHudTests missing reload helper causing CI failure

- [x] **Fix `ExtensionHudTests` missing `reload` helper causing CI failure (`RA-STILL-FAILING-6e4e7d`, runs `52479795706`/`52479783468`)**:
  - [x] `system-diagnostics/tests/_extension_page.py`: move `reload(self, page, tab)` from `ExtensionShotTests` onto `ExtensionCase` (which already owns `HUD`, `self.browser`, `self.badge`, and `wait_for`), so `ExtensionHudTests`, `ExtensionReloadTests`, and `ExtensionShotTests` all inherit it.
  - [x] `system-diagnostics/tests/test_observation_extension_e2e.py`: remove the duplicate `reload` method on `ExtensionShotTests` (line 214) and verify `ExtensionHudTests.test_reload_keeps_it_on_and_a_second_click_hides_it` (line 73) passes.
  Verifier: `sh frontier-architect/scripts/py.sh -m unittest system-diagnostics/tests/test_observation_extension_e2e.py system-diagnostics/tests/test_observation_extension_record.py -v`

## Milestone 2: Classify new HEAD test failures as new failure

- [x] **Classify new HEAD test failures as `new failure` (`high`) even when base fails an unrelated test**:
  - [x] `system-diagnostics/scripts/regress_worktree.py`: in `classify_delta(base, head)` (lines 99–110), when both `base` and `head` fail, return `"new failure"` whenever `set(head.get("failed_tests", [])) - set(base.get("failed_tests", []))` is non-empty (keeping `"still failing"` when HEAD fails with the same/subset of base's failing tests or when test names are unavailable).
  - [x] `system-diagnostics/scripts/regress_audit.py`: in `_test_findings` (lines 246–257), keep `"tests pass at base but fail at head"` when `base["status"] == "pass"` and use `"new test failure(s) at head"` when `base["status"] != "pass"` (stay under the 350L file budget — currently 345L).
  - [x] `system-diagnostics/tests/test_regress_audit_tests.py`: add unit tests for `classify_delta` and `_test_findings` covering disjoint base/head failures (`new failure`, `high`, names only head's new failure) and identical base/head failures (`still failing`, `medium`).
  Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_regress_audit_*.py"`

## Milestone 3: Fix verified schema and doc contradictions (Sweep-1, Sweep-2, Sweep-3):

- [x] **Fix verified schema and doc contradictions (`Sweep-1`, `Sweep-2`, `Sweep-3`)**:
  - [x] `system-diagnostics/references/observation_contract.schema.json`: add additive `perf_snapshot` property (`["object", "null"]`, documenting `ALLOWED_PERF_KEYS` from `observation_perf.py` and `observation-connector-contract.md:52`) under `$defs.record.properties`.
  - [x] `system-diagnostics/references/cli-reference.md`: update line 32 (`diagnose.py ui --strict`) to match `cdp_viewport.py:75-86`, `cdp_args.py:38`, `diagnose_cli.py:38`, and `cdp_inspect.py:127-132` (exits `1` on layout overflow/jitter/horizontal scroll; uncaught JS exceptions exit `3` when `--capture-runtime` or `--eval`/`--eval-file` is active).
  - [x] `frontier-architect/references/phase-protocols.md`: update line 58 (`check observations list --path .`) to `check observations list --path <store>` (or omit `--path` to follow `.diagnostics/observation_store`) to match `observation_cli.py:104-109`, `plan-contracts.md`, and `observations.md`.
  Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
