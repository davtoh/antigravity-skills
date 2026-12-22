# Faithful Shots: pseudo-elements, fonts, highlight, previews (OBS-045, OBS-046, OBS-048, OBS-037, OBS-043)

> Origin: `/frontier-architect audit` of the observation sidecar store, 2026-12-21. Related plan: `obs_hud_shots_recording_and_extension_master_roadmap` (completed).

Goal: a shot shows what the user saw or says what is missing, its preview survives a reload, and Record logs unhandled promise rejections.

## Decisions (user, 2026-12-21)

| ID | Decision |
| :--- | :--- |
| D1 | Scope: the four bugs plus OBS-043. OBS-035, OBS-036, OBS-044 and OBS-047 stay open as ideas. |
| D2 | OBS-038, OBS-039 and OBS-040 are the user's own checks on the host app: this plan does not touch them. |

## Audit findings (Symptom-to-Root-Cause Matrix)

| P | ID | Symptom | Root cause | Evidence |
| :--- | :--- | :--- | :--- | :--- |
| P0 | OBS-045 | Shot picked drops `::before` / `::after`, no failure reported | `hud_capture_diff.js` `capFilterSheet` keeps pseudo-element rules only from `<style>` tags inside the clone; linked sheets lose their `href` | Reproduced in headless Chrome: 0 red pixels in the element shot, 2400 in the full page |
| P1 | OBS-046 | With the extension, shots lose web fonts and blame the store address | `extension/prelude.js` sends every `win.fetch` to the service worker; `sw.js` `relay` refuses URLs outside the store | Code read, plus the failures stored on real shots; not reproduced in a test yet |
| P1 | OBS-048 | Full page while Pick is on includes the orange highlight | `hud_capture_steps.js` `capPairs` drops only `H.panelEl`, not `#__frontier_hud_box__` | Reproduced: 968 orange pixels while picking, 0 after |
| P2 | OBS-037 | Previews disappear after a reload | `H.capThumbs` is memory only; no GET route for a stored shot | Code read |
| P2 | OBS-043 | A rejected promise with no handler is not recorded | `hud_recorder.js` and `tap_main.js` listen only for `error` | Code read; checked in Chrome when logged |

## Architectural Pre-Flight

- **Invariants:** `H.capture` keeps its result shape and tiers; wire contract v1 changes are additive; `sw.js` keeps refusing URLs outside the store; the page never sees the token; ES5, no dependencies; HUD assets stay under 300 lines each. `hud_drawer_render.js` (297), `hud_core.js` (293) and `hud_capture.js` (283) are nearly full, so new logic goes in new modules registered in `observation_assets.py`.
- **Pseudo-elements (OBS-045):** for each cloned element read `getComputedStyle(src, '::before')` and `'::after'`. When `content` is not `none` or `normal`, give the clone a unique data attribute and emit one rule with the computed styles. This does not depend on where the sheet lives, so it also covers linked sheets in a full page. Emitted rules must win over the ones `capFilterSheet` still carries. An image in `content` or `background` that cannot load inside the SVG adds a failure note.
- **Cost:** this adds two style reads per element. Measure a 10,000-node full page before and after; over 25% slower means finding a cheaper first check before shipping.
- **Store fetches (OBS-046):** `prelude.js` keeps the browser's own `fetch` and relays only URLs under the store endpoint set by `sw.js` `configure`. The service worker does not change.
- **Previews (OBS-037):** `GET /observations/{id}/screenshot/{n}` answers JSON with the PNG in base64, not raw bytes: the extension relays bodies as text, which would corrupt a PNG, and an `<img src>` cannot send the token header. The path check reuses the "inside the screenshots folder" rule of `_unlink_inside_shots`. The HUD asks only for shots of an open card.

| Scenario | Expected |
| :--- | :--- |
| Element shot, `::before` rule in a `<head>` style tag | painted |
| Element shot or full page, `::after` rule in a linked sheet | painted |
| Pseudo-element with `content: none`, or none at all | nothing added to the clone |
| Pseudo-element with an image that cannot load | shot kept, failure note names it |
| Full page while Pick is on | no highlight in the shot; Pick stays on |
| Extension, page with a web font | font embedded, no failure note |
| Extension, store address changed after the page loaded | store requests still fail with the reload message |
| Reload, then open a card with stored shots | previews appear |
| Tier 5 placeholder, or a file missing on disk | `404`; the pill stays without a preview |
| Catalog path pointing outside the screenshots folder | `404`, nothing read |
| GET without the token when one is required | `401` |
| `Promise.reject(new Error('x'))` while recording, snippet or extension | exactly one `error` event |
| Rejection with a non-Error reason (undefined, object, Symbol) | one event, nothing thrown into the page |

## Milestone 1: Shots show what is on the page (OBS-045, OBS-048)

- [x] **system-diagnostics/tests/test_observation_hud_capture_pseudo.py** (new): Chrome-gated tests for the pseudo-element and highlight rows; they must fail before the fix.
- [x] **system-diagnostics/assets/hud_capture_pseudo.js** (new) and **system-diagnostics/scripts/observation_assets.py**: build the pseudo-element rules and register the module before `hud_capture_steps.js`.
- [x] **system-diagnostics/assets/hud_capture_steps.js** and **hud_capture.js**: call it for each pair, add its CSS to the SVG, and drop `#__frontier_hud_box__` from the clone. Record the 10,000-node timing in the commit reason.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud_capture*.py"`

## Milestone 2: Extension fonts and unhandled rejections (OBS-046, OBS-043)

- [x] **system-diagnostics/tests/test_observation_extension_e2e.py**, **test_observation_extension_record.py** and **test_observation_record_options.py**: the web font, changed store address and rejection rows; they must fail before the fix.
- [x] **system-diagnostics/extension/prelude.js**: relay only store URLs; everything else uses the browser's own `fetch`.
- [x] **system-diagnostics/assets/hud_recorder.js** and **system-diagnostics/extension/tap_main.js**: listen for `unhandledrejection` next to `error`, log one `error` event with a short text, remove the listener on Stop.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_[er]*.py"`

## Milestone 3: Previews survive a reload, then live check (OBS-037)

- [x] **system-diagnostics/tests/test_observation_screenshots.py**, **test_observation_extension_e2e.py** and **test_observation_hud_shot_list.py**: the GET and preview rows; the bytes that reach the HUD through the extension equal the stored file.
- [x] **system-diagnostics/scripts/observation_screenshots.py**, **observation_routes.py** and **references/observation-connector-contract.md**: the additive GET route.
- [x] **system-diagnostics/assets/hud_shot_thumbs.js** (new) and **system-diagnostics/scripts/observation_assets.py**: load previews for an open card into `H.capThumbs`, once per shot, dropped when the shot is deleted.
- [x] **Live check on the host app (user present)**: restart the sidecar, rebuild and reload the extension, then check the over-the-limit status bar with Shot picked, fonts, Full page while Pick is on, and previews after a reload. Resolve what passed with `diagnose.py observations resolve`; anything not run stays UNVERIFIED.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
