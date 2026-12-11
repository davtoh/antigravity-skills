# Debug Observation HUD: Page Filter Clamp, Multi-Trace Append, Quick Link-New & Draft Persistence

> **Scope**: Shared `system-diagnostics` skill (`system-diagnostics/`) — separate from the `intelligent_tracker` Master Roadmap per Strict 1-Repo-Per-Plan Placement (`OBS-151`, `OBS-153`, `OBS-154`, `OBS-160`).
> **Cross-Reference**: `Related plan: session6_rbac_multiview_dvr_studio_and_perf_master_roadmap`
> **Architecture & Privacy Contract**: Preserve Wire Contract v1 (`X-Diagnostics-Contract: 1`), loopback-only enforcement (`127.0.0.1` / `::1`, `403` otherwise), 64 KB payload cap, and recursive redaction of `value`/`password`/`authorization`/`cookie`. Observations never leave the machine.
> **Goal**: Clamp and truncate long URL options in `select[data-da="page"]` (`OBS-153`), expose `Link New` beside `Copy` in collapsed cards (`OBS-151`), accumulate consecutive `Record -> Stop` sessions into `pendingTraces[]` instead of overwriting scalar `H.finished` (`OBS-154`), and persist dirty card/composer drafts in `localStorage` across page reloads (`OBS-160`).

---

## Public Surface, Modularity Budgets & Scenario Matrix

### 1. Target Files (`system-diagnostics/`)
- `system-diagnostics/assets/hud_drawer.js`
- `system-diagnostics/assets/hud_drawer_render.js`
- `system-diagnostics/assets/hud_recorder.js`
- `system-diagnostics/assets/hud_core.js`
- `system-diagnostics/tests/test_observation_hud_session6.py`

### 2. Scenario Combinations Matrix
| Scenario | Input / Trigger | Expected Outcome | Verification |
| :--- | :--- | :--- | :--- |
| **Page Filter Width & Option Truncation (`OBS-153`)** | Populate drawer with 120-char `#videos?...` URL in `Resolved` filter | `select[data-da="page"]` respects drawer max-width and truncates `<option>` label cleanly inside the `360px` drawer | `test_observation_hud_session6.py` |
| **Collapsed Card `Link New` Action (`OBS-151`)** | Render collapsed observation card in drawer | `Link New` button (`data-da="link-new"`) renders beside `Copy` in `.fh-item-head` and opens follow-up composer without expanding card | `test_observation_hud_session6.py` |
| **Consecutive Trace Recording Append (`OBS-154`)** | Click `Record -> Stop` twice before saving observation | Both traces accumulate in `pendingTraces[]` and persist via `traces[]` / `add_trace` without overwriting the first trace | `test_observation_hud_session6.py` |
| **Dirty Draft Persistence Across Reload (`OBS-160`)** | Modify card fields / composer draft / pending traces, then reload page | `localStorage`-backed drafts restore dirty badge, edits, and composer state automatically on HUD init | `test_observation_hud_session6.py` |

---

## Milestone 1: Page Filter Clamp, Collapsed `Link New` & Multi-Trace Append (`OBS-151`, `OBS-153`, `OBS-154`)

- [x] **system-diagnostics/assets/hud_drawer.js**: Replace inline `style="width:auto"` on `select[data-da="page"]` with CSS `max-width` / `min-width: 0` containment and truncate long page option labels cleanly in `system-diagnostics/assets/hud_drawer_render.js` (`OBS-153`).
- [x] **system-diagnostics/assets/hud_drawer_render.js**: Render `<button type="button" class="fh-btn" data-da="link-new" data-id="...">Link New</button>` inside `.fh-item-head` beside `Copy` (`data-da="copy-id"`) so follow-up linking works directly from collapsed cards (`OBS-151`).
- [x] **system-diagnostics/assets/hud_recorder.js**: Replace scalar `H.finished` reset/overwrite with append-only `H.pendingTraces[]` in `hud_recorder.js` and `system-diagnostics/assets/hud_core.js`, serializing all pending traces on save/create and appending via `PATCH` `add_trace` (`OBS-154`).
- [x] **system-diagnostics/tests/test_observation_hud_session6.py**: Add Node VM unit tests covering 120-char URL option clamping/truncation, collapsed `Link New` button dispatch, and consecutive `Record -> Stop` multi-trace accumulation.
- [x] **Verifier (HUD Milestone 1)**: Run `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"` and `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/assets/hud_drawer.js system-diagnostics/assets/hud_drawer_render.js system-diagnostics/assets/hud_recorder.js system-diagnostics/assets/hud_core.js --max-lines 350 --max-fn-lines 40`.

---

## Milestone 2: Dirty Card & Composer Draft Persistence Across Reloads (`OBS-160`)

- [x] **system-diagnostics/assets/hud_drawer.js**: Persist `drawerState.drafts` (keyed by origin/observation ID) in `localStorage` on every edit, clear entries on save/discard/delete, and rehydrate dirty card badges/inputs on drawer boot (`OBS-160`).
- [x] **system-diagnostics/assets/hud_core.js**: Persist active composer dirty state (note text, kind, picked selector, `editingId`, `parentId`, `pendingTraces`) in `localStorage` and restore on HUD initialization (`OBS-160`).
- [x] **system-diagnostics/tests/test_observation_hud_session6.py**: Add round-trip reload tests verifying `drawerState.drafts` and composer dirty state survive simulated page reloads and clear cleanly on save; verify `OBS-151`, `OBS-153`, `OBS-154`, `OBS-160` inside the `intelligent_tracker` workspace after HUD changes land.
- [x] **Verifier (HUD Milestone 2)**: Run `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"` and `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/assets/hud_drawer.js system-diagnostics/assets/hud_core.js --max-lines 350 --max-fn-lines 40`.
