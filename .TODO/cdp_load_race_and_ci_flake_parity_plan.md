# Implementation Plan: CDP Load-Race Fix & Mini-CI Flake/Matrix Parity

## Goal
CI (`windows-latest`) failed `test_observation_hud_e2e.HudSpikeTests.test_spike_fixtures` on the `spa` fixture with `CDP error in Runtime.evaluate: Execution context was destroyed`. Fix the race in `cdp_inspect.py` (eval fires before the freshly created tab commits its navigation) and teach `diagnose.py ci` to expose timing flakes and to report CI-matrix coverage gaps.

## Architectural Pre-Flight
- **Root cause (hypothesis, UNVERIFIED on Windows)**: `pick_page_target` calls `Target.createTarget {url}`; `run_against_target` sleeps a fixed `--wait 1.5` then evaluates, never awaiting `Page.loadEventFired` / `readyState`. A slow runner commits the navigation around the eval, destroying the context.
- **Invariants**:
  - Observable CLI output unchanged (JSON on stdout, `[CDP]` lines on stderr); `--wait` keeps working as an extra settle delay.
  - Live-browser path (existing tab attach, no navigation) must not block waiting for a load event that never fires.
  - Stdlib only; `pathlib`; Windows/macOS/Linux.
  - Budgets: `cdp_inspect.py` is 335L (soft 350) so new logic goes in a new `cdp_navigation.py` (<= 120L); `mini_ci.py` is 342L so new logic goes in `mini_ci_flake.py` (<= 150L). Never append to either file beyond a few wiring lines.
  - SSOT: fixes live in `system-diagnostics/scripts/`; shims in other skills stay thin.
- **Flow**: created/navigated tab -> `Page.enable` + lifecycle -> await load (timeout 10s, non-fatal) -> `--wait` settle -> evaluate with one retry on `Execution context was destroyed`.
- **Verifier**: unit tests with a fake CDP + a delayed-commit HTTP fixture; full `system-diagnostics` suite.

---

## Milestone 1: Deterministic Load Wait & Eval Retry in `cdp_inspect` *(Active)*
- [x] **`system-diagnostics/scripts/cdp_navigation.py`**: new helpers `wait_for_load(cdp, session_id, timeout)` (non-fatal on timeout; uses `Page.loadEventFired` or `document.readyState` poll) and `evaluate_with_retry(evaluate_fn, cdp, session_id, expr, retries=1)` retrying only on `Execution context was destroyed` / `Cannot find context`.
- [x] **`system-diagnostics/scripts/cdp_inspect.py`**: wire both helpers into `run_against_target` for freshly created / `--navigate` targets only (<= +6 lines; stay < 350L).
- [x] **`system-diagnostics/tests/test_cdp_navigation.py`**: unit tests: retry succeeds on 2nd call; non-matching errors re-raise; wait times out without raising; wait returns when load fires.
- [x] **`system-diagnostics/tests/test_observation_hud_e2e.py`**: no change expected; re-run 3x as regression.
- [x] **Verification**:
  - [x] `python -m unittest discover -s system-diagnostics/tests -p "test_cdp*.py" -v`
  - [x] `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/cdp_inspect.py system-diagnostics/scripts/cdp_navigation.py`
  - [x] `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`

## Milestone 2: Mini-CI Flake Detection & CI-Matrix Gap Warning *(Deferred to Next Turn / Milestone 2)*
- [ ] **`system-diagnostics/scripts/mini_ci_flake.py`**: `parse_workflow_matrix(root)` (stdlib regex over `.github/workflows/*.yml` for `os: [..]`) and `matrix_gap_warning(host_os, backend, matrix)`; `stress_env(base)` that makes `--simulate-ci-chrome` effective (`CI_SIMULATE_CHROME` read by `cdp_inspect.find`/launch to add `--disable-extensions`, slow-start delay) and optional CPU-burner subprocess.
- [ ] **`system-diagnostics/scripts/mini_ci.py`**: add `--repeat N` and `--stress` flags (wiring only) and print the matrix-gap line before running.
- [ ] **`system-diagnostics/tests/test_mini_ci_flake.py`**: tests for matrix parsing, gap warning text (macOS host vs `[ubuntu, windows]`), `--repeat` loop stops on first failure, `--stress` env.
- [ ] **Docs**: `system-diagnostics/SKILL.md` + `frontier-architect/references/cli-cheatsheet.md` document `--repeat`, `--stress`, matrix warning.
- [ ] **Verification**:
  - [ ] `python -m unittest discover -s system-diagnostics/tests -p "test_mini_ci*.py" -v`
  - [ ] `python system-diagnostics/scripts/diagnose.py ci --path . --fast --dry-run --repeat 2`
  - [ ] Full suites: system-diagnostics, frontier-architect, refactor-monolith, app-debugger.

---

## Scenario Combinations Matrix

| Scenario | Expected |
|---|---|
| New tab, navigation commits late (slow runner) | `wait_for_load` blocks until load; eval succeeds |
| Context destroyed once mid-eval (redirect/reload) | one retry, then result |
| Attach to existing live tab (no navigation) | no load wait, behavior unchanged |
| Load event never fires | wait times out (10s), eval proceeds, warning on stderr |
| Persistent JS exception | not retried; `jsException` path unchanged |
| Mac host, CI matrix has windows | `ci` prints coverage-gap warning |
