# Debug Observation HUD UX Refinements Backlog (`system-diagnostics`)

> **Scope Note**: These `4` Session 3 observations target the **local DevTools Debug Observation HUD** (`system-diagnostics` skill assets), **not** `intelligent_tracker` application code. Execute in the skills repository / skill workspace rather than as part of `intelligent_tracker` product milestones, and resolve back on the Windows host after landing.

## Tracked Observations (`OBS-051`–`OBS-054`)

| ID | Kind | Page Logged | Requested UX Improvement |
| :--- | :--- | :--- | :--- |
| `OBS-051` | note | `/#videos` | **Preserve Dragged Pill/Panel Coordinates**: Closing the dragged `"Debug Observation"` panel via `<button class="fh-pill" data-a="toggle">Log Observation</button>` currently snaps the floating button position back to where the panel started instead of preserving the dragged coordinates. |
| `OBS-052` | note | `/#videos` | **Single Stateful Record/Stop Toggle**: Merge the separate `"Record"` and `"Stop"` HUD buttons into a single toggle button switching label/state (`Record` <-> `Stop`). |
| `OBS-053` | note | `/#videos` | **Toggle-Off Element Picker**: Allow clicking the active `"Pick"` button a second time to cancel element selection mode cleanly. |
| `OBS-054` | note | `/#videos` | **Action & Observation-Kind Tooltips**: Add descriptive hover tooltips on HUD controls (`Pick`, `Record`) and observation kinds (`note`, `element`, `idea`, `error`, `network`) so users understand their distinctions before logging. |

## Status (2026-12-01)

- [x] `OBS-051` pill stays put on open/close (`H.anchorPill` in `assets/hud_picker.js`, called from `hud_core.js` toggle).
- [x] `OBS-052` single `Record` <-> `Stop (n)` button (`data-a="rec"`; separate `stop` button removed).
- [x] `OBS-053` clicking active `Pick` cancels pick mode.
- [x] `OBS-054` `title` tooltips on `Pick`, `Record`, `History`, kind select and each kind option.
- Verified: `system-diagnostics/tests` 527 passed (new `TestObservationHudControlsUx` + `fixtures/hud/ux_controls_driver.js`). Live Chrome check on the Windows host: UNVERIFIED.
