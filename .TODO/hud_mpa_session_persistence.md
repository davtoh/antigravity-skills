# HUD MPA Session Persistence (`OBS-010`)

Source: `enterprise_website` observation `OBS-010` (surfaced in session `5365dae5` and approved in `learning_proposal_retro_43sess_1227.md`). In Django/multi-page apps (MPA), full-page navigations wipe in-memory Debug HUD `Record` and `Perf Monitor` state, restarting the dialog and losing in-progress captures.

Constraints: keep `hud_*.js` ES5-compatible where existing token checks require it, respect existing `<= 300L` / `<= 350L` file budgets (add focused helpers registered in `system-diagnostics/scripts/observation_assets.py` before splitting bloat), and preserve zero regressions in SPA mode.

## Milestone 1: Session Persistence Contract, Storage Helper & Record/Perf State Hydration

*Active Execution Target.*

- [x] **system-diagnostics/assets/hud_core.js** and **system-diagnostics/assets/hud_session_state.js** (new helper registered in **system-diagnostics/scripts/observation_assets.py**): define a versioned `sessionStorage`-backed state envelope (keyed by origin/project, guarded for restricted storage contexts) storing dialog open state, active tab, `Record` active flag + pending draft metadata, and `Perf Monitor` toggle + rolling samples across MPA page loads, plus explicit reset on `Stop` / `Clear` / `Save`.
- [x] **system-diagnostics/assets/hud_recorder.js**, **system-diagnostics/assets/hud_record_parts.js**, **system-diagnostics/assets/hud_perf.js**, and **system-diagnostics/assets/hud_record_perf.js**: hydrate active `Record` and `Perf Monitor` sessions on page load, persist transitions immediately (plus `pagehide` / `beforeunload` flush), and avoid duplicating listeners or corrupting existing parts.
- [x] **system-diagnostics/tests/**: add unit/Node-VM tests covering cross-navigation persistence (simulated reload retaining open dialog, active recording state, and perf toggle/samples), explicit stop/clear clearing storage, SPA mode remaining unaffected, and safe fallback when `sessionStorage` throws.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: Drawer Reopen UX, Navigation Continuity & Extension Parity

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/assets/hud_drawer.js** and **system-diagnostics/assets/hud_attach.js**: reopen the HUD drawer seamlessly on the next page when a `Record` or `Perf` session is active, with a visible continuation indicator and zero flicker when idle.
- [ ] **system-diagnostics/tests/**: verify multi-page navigation sequence in headless HUD harness (page A start Record+Perf -> navigate to page B -> verify continuity and combined timeline -> Stop & Save).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 3: Docs Sync & `OBS-010` Cross-Repo Verification Sign-Off

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/references/observations.md**: document MPA session persistence behavior, storage bounds, and reset semantics.
- [ ] **system-diagnostics/tests/**: verify contract/doc tests and full `ci --fast`; note vendor re-sync step for downstream repos (`enterprise_website`).

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected Outcome | Verifier |
| :--- | :--- | :--- | :--- | :--- |
| Active `Record` across Django MPA navigation | HUD open on `/page-a`, `Record` started | Navigate to `/page-b` (full reload) | HUD reopens in active `Record` state with prior events/parts preserved | Milestone 1 & 2 HUD tests |
| Active `Perf Monitor` across MPA navigation | `Perf` toggled on with samples | Navigate to `/page-b` | `Perf` remains active and retains prior page samples without reset | Milestone 1 & 2 HUD tests |
| User stops/clears or saves recording | Active persisted session | Click `Stop` / `Clear` / `Save` and reload | Storage cleared; next page loads with HUD closed/idle | Milestone 1 tests |
| `sessionStorage` unavailable (privacy/sandbox) | Storage getter/setter throws | Open HUD, toggle `Record` / `Perf` | Graceful in-memory fallback with zero uncaught errors | Milestone 1 tests |
| SPA navigation (no full reload) | HUD active in SPA fixture | PushState route change | Existing SPA behavior preserved without duplicate hydration | Milestone 1 & 2 tests |
