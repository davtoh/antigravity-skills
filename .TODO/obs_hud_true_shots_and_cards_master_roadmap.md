# Master Roadmap: True Screenshots and Better HUD Cards (OBS-035, OBS-036, OBS-044, OBS-047, OBS-050, OBS-051)

> Origin: `/frontier-architect audit`, 2026-12-24. Decision (user): plan all six ideas after `obs_projects_and_safe_data_master_roadmap`, and investigate a simple way to take screenshots that match what is rendered, because captures still miss things.

Every milestone is *Deferred to Next Turn / Milestone* until that roadmap is complete. The SPIKE changes no production file, so the user may ask for it earlier. Write a child plan before each milestone from 2 on. Every new control needs the user's approval first.

## Why captures still differ

Tier 1 and 2 do not take a picture. They copy the page's elements and styles into an SVG and draw it again, so each thing the copy does not know about is missing until someone adds it (pseudo-elements, fonts, overlays, layout differences: OBS-028, OBS-029, OBS-033, OBS-045, OBS-046, OBS-169). Closed shadow roots, frames from other sites and protected images cannot be copied at all.

| Option | Real pixels | Cost | Limits |
| :--- | :--- | :--- | :--- |
| A. Extension: `chrome.tabs.captureVisibleTab`, then crop | yes | small: the `activeTab` permission is already in the manifest | only what is visible in the tab; Chrome limits calls per second; not for the snippet |
| B. Element Capture (`getDisplayMedia` + `restrictTo`) | yes, one element without what covers it | medium | Chrome 132+; asks to share the tab; secure pages only; leaves out overlays, which is the opposite of OBS-169 |
| C. CDP (`observations capture`, exists today as tier 4) | yes, full page too | none | needs the browser's debug port |
| D. Keep improving the copy | no | grows with every case | never complete |

Proposal: A first in the extension, today's tiers as fallback, C for full pages. B only if A fails the SPIKE.

## Milestone 1: SPIKE, real pixels from the extension

- [ ] **.frontier/scratch/obs_true_pixel_shots/**: run the SPIKE below and record the verdict.

| SPIKE Spec | |
| :--- | :--- |
| Riskiest assumption | After one toolbar click, the service worker can call `captureVisibleTab` when the HUD asks, also after a reload on the same site, and the crop matches what the browser shows. |
| Metric | Per case: share of pixels that differ from a CDP `Page.captureScreenshot` of the same area; time per shot; whether the call is allowed after a reload. |
| Pass | 8 of 8 cases differ in at most 2% of pixels, each shot takes under 1 s, and the call works after a reload. |
| Fail | 6 or fewer cases, or the call is refused after a reload. 7 cases, or a shot of 1 s or more, is inconclusive. |
| Fixture and timebox | Local page at device pixel ratio 1 and 2 with: image from another origin, frame from another origin, closed shadow root, WebGL canvas, video, `backdrop-filter`, web font, element under a sibling overlay. One day. |
| Decision rule | Pass: Milestone 2 uses A. Fail: try B with the same fixture; if it fails too, improve how C is offered. |

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status obs_true_pixel_shots`

## Milestone 2: Shots show what is on screen

*Deferred to Next Turn / Milestone.* Depends on a SPIKE pass.

- [ ] **system-diagnostics/extension/**: the service worker captures the sender's tab only, and only while the HUD is on in it. The HUD and the Pick box are hidden for the capture and always restored.
- [ ] **system-diagnostics/assets/** (new module): scroll the element into view, wait for a paint, crop by device pixel ratio and zoom, restore the scroll position. An element larger than the window, a refused call or the snippet uses today's tiers, and the shot says which one and why.
- [ ] **system-diagnostics/scripts/observation_screenshots.py** and the contract: such a shot is tier 4 (rendered by the browser), with an additive field that says how it was taken.
- [ ] **Decision**: a real shot also shows what covers the element. Show the user one example of each kind and record the default.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Shots and the elements they belong to (OBS-035, OBS-036)

*Deferred to Next Turn / Milestone.*

- [ ] **Approval**: show the user the "shoot again" control and the grouped card.
- [ ] **system-diagnostics/assets/hud_capture_pick.js**: shoot an element again when the user asks; the limit of 5 shots still warns.
- [ ] **system-diagnostics/assets/** (new module; `hud_drawer_render.js` is at 298 lines): group shots under their element; shots without a selector get their own group.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 4: Read a trace, find an element (OBS-050, OBS-051)

*Deferred to Next Turn / Milestone.* Start after recordings continue in parts (OBS-052), so the dialog shows all parts.

- [ ] **Approval**: show the user the trace dialog and the find result.
- [ ] **system-diagnostics/assets/** (new modules): the trace dialog reads the full entry and shares the shot viewer's dialog; the element pill scrolls to the element, highlights it and says found, hidden, several matches, changed, or not on this page.
- [ ] **system-diagnostics/scripts/**: a command that asks the open page the same question, built like `request-capture`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 5: Freezes without a click (OBS-044)

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/assets/hud_record_perf.js** and **hud_record_opts.js**: with timing on, log long animation frames that no click caused, with a minimum length and their own limit so clicks are kept.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_record_*.py"`

## Milestone 6: Files from disk (OBS-047)

*Deferred to Next Turn / Milestone.*

- [ ] **Decision**: file types, size limit, and whether files count toward the 5 shots.
- [ ] **system-diagnostics/scripts/observation_screenshots.py** and **system-diagnostics/assets/**: add, paste and drop an image; a CLI command does the same. The type is checked from the file's bytes and SVG is refused.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
