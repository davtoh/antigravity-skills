# Diagnostics, Runtime Tracing & `brief` Hardening Plan

> **Target Scope**: `system-diagnostics` and `frontier-architect` (skills repository only).
> **Related Product Plan**: `diagnostic_bridge_restoration_plan` (lives in the `intelligent_tracker` repository's `.TODO/`; zero cross-repo paths).
> **Placement Convention**: Strict 1-Repo-Per-Plan Rule — plans targeting skills (`system-diagnostics`, `frontier-architect`, `app-debugger`, etc.) live in `<skills_root>/.TODO/`, while product-repo plans live in `<product_repo>/.TODO/`, linked only by slug name.
> **Goal**: Restore high-signal runtime exception tracing, change-aware `diagnose.py brief` reporting, and reusable Session 3 bug-class guards in `system-diagnostics`.

---

## Scenario Combinations Matrix

| Scenario | Trigger | Expected Outcome | Verification |
| :--- | :--- | :--- | :--- |
| **`brief` Trace Rendering** | Run `diagnose.py brief` with active entries in `trace_catalog.json` | Prints non-empty exception location, message/summary, occurrence count, `last_seen`, and `+N more` indicator when > 5 active traces exist | `test_brief_and_trace_recorder.py` |
| **Stale Catalog Warning** | `defect_catalog.json` or `trace_catalog.json` predates latest commit / uncommitted changes in Git repos (or `>= 7d` in non-Git workspaces); paused clean Git repos stay fresh | `brief` explicitly flags `(stale: last updated ...)` on real drift and stays quiet on paused clean repos | `test_brief_and_trace_recorder.py` |
| **Test vs. Live Trace Isolation** | Run `unittest` / `pytest` generating mock exceptions or `tempfile` `WinError 32` | Test exceptions are skipped or tagged `origin: "test"` so they never pollute live runtime `trace_catalog.json` | `test_brief_and_trace_recorder.py` |
| **Session 3 Bug-Class Guards (`M2`)** | Run `diagnose.py scan` / workspace probes against code with broken image/thumb decode, seek-after-load regressions, or DirectShow/Registry camera parity gaps | Static rules / reusable probes flag these defect classes automatically | `system-diagnostics/tests/` |

---

## Milestone 1: `system-diagnostics` `brief` Trace Rendering, Staleness Warnings & Test-Trace Isolation *(Active)*

- [x] **system-diagnostics/scripts/brief_sections.py**: Fix `traces()` (`lines 106-112`) to read the actual message, location (`file`/`line` or `location`), occurrence count, and `last_seen` fields stored in `trace_catalog.json` (instead of blank `i.get("message", "")`), show `+N more` when active traces exceed 5 (so `TRC-018` is never silently hidden), and emit staleness warnings when `defect_catalog.json` or `trace_catalog.json` is older than recent commits or `> N` days old.
- [x] **system-diagnostics/scripts/trace_recorder.py**: Detect `unittest`/`pytest` execution contexts (e.g., `sys.modules` check, `PYTEST_CURRENT_TEST`, or `IT_TRACE_TEST_MODE`) so synthetic test exceptions (`test_*.py`, `tempfile.py` cleanup errors) are skipped or tagged `origin: "test"` separately from live runtime traces in `trace_catalog.json`.
- [x] **frontier-architect/references/audit-recipe.md**: Document the **Skill Plan Placement Rule**: plans targeting skills (`system-diagnostics`, `frontier-architect`, `app-debugger`, etc.) MUST be written under `<skills_root>/.TODO/<slug>.md` (never inside the audited product repository's `.TODO/`), with cross-references using `<skills_root>/.TODO/<slug>.md`.
- [x] **system-diagnostics/tests/test_brief_and_trace_recorder.py**: Add unit tests verifying non-empty trace messages/locations and `+N more` summary in `brief`, staleness warnings for old catalogs, and test-vs-live trace isolation.
- [x] **Verifier (Milestone 1)**:
  - [x] `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
  - [x] `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/brief_sections.py system-diagnostics/scripts/trace_recorder.py --max-lines 350 --max-fn-lines 40`

---

## Milestone 2: Session 3 Bug-Class Guard Promotion (`system-diagnostics`) *(Deferred to Next Turn / Milestone)*

- [ ] **Scope**:
  - Promote Session 3 bug-class guards (broken image/thumb decode, seek-after-load contract, Windows DirectShow vs. Registry camera enumeration parity check) into `system-diagnostics` rules or reusable workspace probes.
  - Product-repo bridge restoration (`dashboard/services/diagnostic_bridge.py`, `diagnostic_log_handler.py`, `dashboard/app.py`) was split into its own repo-local plan (`diagnostic_bridge_restoration_plan`) under the 1-Repo-Per-Plan Rule.
- [ ] **Target Files**: `system-diagnostics/scripts/`, `system-diagnostics/tests/`.
