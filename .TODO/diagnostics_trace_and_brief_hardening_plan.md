# Diagnostics, Runtime Tracing & `brief` Hardening Plan

> **Target Scope**: `system-diagnostics`, `frontier-architect`, and app diagnostic bridges (`intelligent_tracker` bridge follow-up in Milestone 2).
> **Placement Convention**: Plans targeting skills improvements (`system-diagnostics`, `frontier-architect`, `app-debugger`, etc.) live in `<skills_root>/.TODO/` alongside `<skills_root>/.TODO/debug_hud_ux_refinements_backlog.md` (`OBS-051`–`054`), never inside the audited product repository's `.TODO/`.
> **Goal**: Restore high-signal runtime exception tracing and `diagnose.py brief` reporting so `defect_catalog.json`, `trace_catalog.json`, and `.diagnostics/traces/` surface actionable runtime bugs alongside HUD observations.

---

## Scenario Combinations Matrix

| Scenario | Trigger | Expected Outcome | Verification |
| :--- | :--- | :--- | :--- |
| **`brief` Trace Rendering** | Run `diagnose.py brief` with active entries in `trace_catalog.json` | Prints non-empty exception location, message/summary, occurrence count, `last_seen`, and `+N more` indicator when > 5 active traces exist | `test_brief_and_trace_recorder.py` |
| **Stale Catalog Warning** | `defect_catalog.json` or `trace_catalog.json` predates recent workspace commits / threshold | `brief` explicitly flags `(stale: last updated Xd ago)` instead of implying `0 open defects` is current | `test_brief_and_trace_recorder.py` |
| **Test vs. Live Trace Isolation** | Run `unittest` / `pytest` generating mock exceptions or `tempfile` `WinError 32` | Test exceptions are skipped or tagged `origin: "test"` so they never pollute live runtime `trace_catalog.json` | `test_brief_and_trace_recorder.py` |
| **Live Bridge Emission (`M2`)** | Run `intelligent_tracker` with `--debug-observations` (`FRONTIER_DEBUG_OBSERVATIONS=1`) and trigger `5xx`, `ERROR+` log, or WS exception | `.diagnostics/traces/trace_YYYYMMDD.jsonl` and `trace_catalog.json` record correlated trace entry | `intelligent_tracker` bridge probe / test |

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

## Milestone 2: Target App Bridge Restoration (`intelligent_tracker`) & Session 3 Guard Promotion *(Deferred to Next Turn / Milestone)*

- [ ] **Scope**:
  - Investigate why `intelligent_tracker/.diagnostics/traces/` stopped receiving events after `2026-11-21` (`dashboard/services/diagnostic_bridge.py`, `dashboard/services/diagnostic_log_handler.py`, `--local --debug --debug-observations` startup wiring).
  - Ensure handled `5xx` responses, logged `ERROR+` records, and WebSocket handler exceptions record correlated traces when `FRONTIER_DEBUG_OBSERVATIONS=1`.
  - Promote Session 3 bug-class guards (broken image/thumb decode, seek-after-load contract, Windows DirectShow vs. Registry camera enumeration parity check) into `system-diagnostics` rules or workspace probes once `intelligent_tracker` Steps 1–3 fixes land.
- [ ] **Target Files**: `intelligent_tracker/dashboard/services/diagnostic_bridge.py`, `intelligent_tracker/dashboard/services/diagnostic_log_handler.py`, `intelligent_tracker/dashboard/app.py`, `system-diagnostics/scripts/`.
