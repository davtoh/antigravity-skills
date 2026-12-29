# Regress-audit follow-up backlog: tools-and-planning-9 (`178a517` vs `9fc022c`)

- **Goal:** fix the 4 verified sweep findings (`S1`–`S4`) from the `feature/tools-and-planning-9` regress-audit (`178a517` vs merge-base `9fc022c`).
- **Engine baseline:** `178a517` vs `9fc022c` (`merge-base:main`, 232 commits ahead, clean tree). Base: 1223 passed, 1 failed (`test_contract_snapshot.TestAuxiliaryInspectionTools.test_optional_tool_discovery_with_custom_env`), 3 skipped. HEAD: 2690 passed, 0 failed, 39 skipped (`+1503` added, `2` relocated, `5` removed, `skip_delta: +36`, `more_skips: false`, delta: `fixed`).
- **Adjudicated engine findings:** `RA-WEAKENED-TESTS-030ae9` (5 tests removed) was verified intentional — all 5 were renamed/superseded with direct replacements in the same commits (`26784ee`, `300b82a`, `06bc04d`, `e945e59`, `b9fef04`). `RA-DESCRIPTION-DRIFT-c1c754` (`app-debugger/SKILL.md`) and `RA-DESCRIPTION-DRIFT-43032c` (`refactor-monolith/SKILL.md`) are info only.
- **Rules:** one milestone = one `advance` = one commit, made only after user consent. No push without asking.

## Items

## Milestone 1: Fix observations.md session persistence doc drift (S3, S4):

- [x] **Fix `observations.md` session persistence doc drift** (`S3`, `S4`):
  - [x] `system-diagnostics/references/observations.md`: clarify at line 247 that Save clears `draft` and `record` slices, while a resumed Perf Monitor keeps the continuation badge (`Resumed: Perf`) visible until Perf is toggled off (`hud_session_state.js:151-156,169-174`).
  - [x] `system-diagnostics/references/observations.md`: clarify at line 237 that only `record` and `perf` register `pagehide`/`beforeunload` flushers (not `ui`/`draft`), and typing in `[data-a=msg]` or changing `[data-a=kind]` saves full composer text to `localStorage` rather than immediately updating `sessionStorage` draft metadata (`hud_core.js:293`, `hud_followup.js:244-246`, `hud_session_state.js:236-239`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 2: Rewire XMLHttpRequest.prototype.open/send cleanly when Record

- [x] **Rewire `XMLHttpRequest.prototype.open`/`send` cleanly when Record and Perf overlap** (`S1`):
  - [x] `system-diagnostics/assets/hud_recorder.js` and `system-diagnostics/assets/hud_perf.js`: track wrapped XHR `open`/`send` references and mirror `rewirePerfFetch`/`rewireRecFetch` for XHR so stopping Record or toggling Perf off (including after MPA reload hydration where Record hydrates before Perf) preserves the other layer's XHR wrapper.
  - [x] `system-diagnostics/tests/test_hud_mpa_session_persistence.py` (and HUD fixture driver if applicable): add regression coverage for overlapping Record + Perf XHR stop/toggle-off ordering.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`

## Milestone 3: Guard H.hydrateRecording() when navLog() stops a full 250-event…

- [x] **Guard `H.hydrateRecording()` when `navLog()` stops a full 250-event recording** (`S2`):
  - [x] `system-diagnostics/assets/hud_recorder.js`: after `navLog()` at line 120, return early if `!rec.on` (recording hit the 250-event cap and `H.stop()` already cleared state and showed the full-recording status) instead of calling `H.markSessionResumed()`, `H.persistRecording()`, and overwriting the status with `Resumed recording null (...)`.
  - [x] `system-diagnostics/tests/test_hud_mpa_session_persistence.py` (and HUD fixture driver if applicable): add regression coverage for hydrating a full 250-event recording across a path change.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks`
