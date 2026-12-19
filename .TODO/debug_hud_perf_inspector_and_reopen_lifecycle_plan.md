# Debug HUD Performance Inspector, Reopen/Undo Lifecycle & `.venv` Resolution Plan

> **Repository Scope**: Skills repository only (Strict 1-Repo-Per-Plan Placement Rule).
> **Related Plan (`intelligent_tracker`)**: `Related plan: session7_perf_profiler_rbac_and_ux_master_roadmap`.
> **Observations Covered**: `OBS-111` (reopen/undo/follow-up lifecycle), `OBS-163` (HUD HTTP error surfacing + `X-Diagnostics-Client: hud` CSRF header), `OBS-166` (cross-app DevTools HUD Performance Inspector + `diagnose.py perf` empirical bottleneck recipe), plus `py.cmd`/`py.sh` workspace `.venv` auto-resolution.

---

## Pre-Flight Invariants
1. **Zero External Dependencies**: All Python helpers (`perf_profiler.py`, `observation_store.py`, `observation_routes.py`, `observation_cli.py`) use Python 3.10+ stdlib only.
2. **Loopback Privacy & Safety**: Perf snapshots, stack samples, and SQLite audit summaries stay strictly local inside `.diagnostics/` (never leaving the machine).
3. **Backward-Compatible Wire Contract v1**: Keep existing `/api/diagnostics/*` endpoints working without breaking apps that do not implement optional `/api/diagnostics/perf`.
4. **No Silent HUD Status Swallowing**: Every mutating HUD action (`confirm`, `reopen`, `dismiss`) must inspect HTTP status before updating the displayed message.

---

## Milestone 1: HUD Reopen/Undo Lifecycle, Error Surfacing, Custom CSRF Header & `.venv` Resolution (`OBS-111`, `OBS-163`)
- [ ] **system-diagnostics/assets/hud_core.js**: Attach `X-Diagnostics-Client: hud` header on all HUD requests (`H.req`) so host apps decoupling loopback `/api/diagnostics/*` from app RBAC can reject third-party cross-site browser requests cleanly.
- [ ] **system-diagnostics/assets/hud_drawer_actions.js**: Check `ok(res)` on `confirm`, `reopen`, and `dismiss` (display actual HTTP error status instead of false `"Confirmed"` success); populate `drawerState.lastUndo` and show an **Undo** banner after `reopen` and `confirm`.
- [ ] **system-diagnostics/assets/hud_drawer_render.js**: Add immutable-original-description / structured Follow-Up note affordance when reopening a previously resolved observation, and keep resolution/commit provenance visible during active follow-ups.
- [ ] **system-diagnostics/scripts/observation_store.py**: Support explicit Undo transition (`open -> resolved`/`confirmed` when prior resolution exists and `undo_reopen=True`) and preserve `original_message` alongside appended `followups[]` without losing initial context.
- [ ] **system-diagnostics/scripts/observation_routes.py**: Accept `undo_reopen` and structured follow-up append fields on `PATCH /api/diagnostics/observations/{id}` while maintaining Wire Contract v1 validation.
- [ ] **system-diagnostics/scripts/py.cmd**: Prefer active workspace `.venv\Scripts\python.exe` when present in `CWD` before falling back to system `py`/`python`, eliminating `audit-brief --run-probes` false probe failures.
- [ ] **system-diagnostics/scripts/py.sh**: Mirror workspace `.venv/bin/python` preference on POSIX before falling back to system `python3`.
- [ ] **system-diagnostics/tests/test_hud_reopen_undo_and_errors.py**: Add unit tests for Undo transitions, `original_message`/`followups[]` preservation, `X-Diagnostics-Client: hud` header, HUD error surfacing, and `.venv` resolution.

---

## Milestone 2: Cross-App DevTools HUD Performance Inspector & `diagnose.py perf` Bottleneck Recipe (`OBS-166`)
- [ ] **system-diagnostics/assets/hud_perf.js**: Create opt-in HUD **Perf Monitor** toggle collecting browser `rAF` FPS, Long Tasks (`PerformanceObserver('longtask')`), `fetch`/XHR p95 latency, WebSocket message rate, and optional host `GET /api/diagnostics/perf` JSON (Wire Contract v1 optional extension), with one-click attach (`perf_snapshot`) onto any observation.
- [ ] **system-diagnostics/assets/hud_core.js**: Register and mount optional `hud_perf.js` cleanly with zero overhead while disabled.
- [ ] **system-diagnostics/assets/hud_drawer_render.js**: Display attached `perf_snapshot` summary chips on observation cards and an attach button when the Perf Monitor is active.
- [ ] **system-diagnostics/scripts/perf_profiler.py**: Implement reusable stdlib empirical bottleneck profiler: (a) `sample-stacks` (`sys._current_frames()` thread-stack sampling grouped by thread + hot call chain), (b) `db-audit --db <path>` (SQLite table row counts + `EXPLAIN QUERY PLAN` full-table-scan detector), and (c) compact JSON report formatter.
- [ ] **system-diagnostics/scripts/diagnose.py**: Wire `diagnose.py perf` subcommand (`sample-stacks`, `db-audit`).
- [ ] **system-diagnostics/scripts/observation_cli.py**: Add `observations attach-perf --id <OBS-ID>` to attach a compact `perf_snapshot` JSON summary directly to any local observation.
- [ ] **system-diagnostics/references/observations.md**: Document `observations attach-perf`, `hud_perf.js`, and the `diagnose.py perf` empirical bottleneck recipe.
- [ ] **system-diagnostics/references/observation-connector-contract.md**: Document `X-Diagnostics-Client: hud` and optional `GET /api/diagnostics/perf` extension.
- [ ] **system-diagnostics/tests/test_perf_profiler_and_hud_perf.py**: Add unit tests for stack-sampler aggregation, SQLite `EXPLAIN QUERY PLAN` scan detector, and `attach-perf`.

---

## Scenario Combinations Matrix

| Scenario | Inputs / Trigger | Expected Outcome | Verification |
| :--- | :--- | :--- | :--- |
| **HUD Confirm Returns HTTP 403** | Click Confirm while backend returns `403` | HUD shows error status (`403`), does not print `"Confirmed"` | `test_hud_reopen_undo_and_errors.py` |
| **Undo Accidental Reopen** | Click Reopen on `resolved`/`confirmed` card, then Undo | Status reverts cleanly with `resolution`/`commit` intact | `test_hud_reopen_undo_and_errors.py` |
| **Workspace `.venv` Present** | Run `py.cmd diagnose.py audit-brief --run-probes` from repo root | Uses workspace `.venv` Python instead of system interpreter | `test_hud_reopen_undo_and_errors.py` |
| **Stack Sampling & SQLite Scan Audit** | Run `diagnose.py perf db-audit --db <tmp.db>` and `sample-stacks` | Flags unindexed `SCAN` tables & prints grouped hot stack frames | `test_perf_profiler_and_hud_perf.py` |
| **Attach Perf Snapshot to Observation** | Run `diagnose.py observations attach-perf --id OBS-166 --file <json>` | Persists compact `perf_snapshot` locally without external egress | `test_perf_profiler_and_hud_perf.py` |

---

## Verification Commands (OS-Agnostic)
```text
python -m unittest discover -s system-diagnostics/tests -p "test_*.py"
```

## Review Gate
Before marking completed, a fresh reviewer checks diff, verifies zero external dependencies, confirms all `system-diagnostics` tests pass, and confirms `OBS-111` is resolved with commit provenance.
