# Step 3: Readable Captures Without the Freeze (OBS-015 A, OBS-027 to OBS-030)

Parent: `obs_hud_trust_and_agent_capture_master_roadmap`, Milestone 3. Evidence: SPIKE `obs_capture_paint_profile` (pass).

## Architectural Pre-Flight

- **Invariants:** `H.capture` keeps its result shape, steps and tiers; the live page is never changed, apart from one hidden iframe that is removed when the capture ends, also on failure; ES5, no dependencies.
- **Omit rule, changed from the SPIKE:** a style is left out only when its value equals both the browser default for that element and the parent's value. That is right whether or not the property is inherited, so the SPIKE's hand-written list of inherited properties (its main open risk) is not needed. Exceptions are in the table.
- **Page style sheets inside the clone:** a full-page clone carries the page's `<style>` elements. Today every property is written inline and wins; once some are left out, those rules would apply again without the linked sheets that override them. The clone keeps only what inline styles cannot express (pseudo-elements, custom properties, at-rules).
- **Fallback:** if the defaults cannot be read (blocked iframe, strict page policy), write every style as today: slower, same picture.
- **Budgets:** `hud_capture.js` is at 275 lines; new logic goes in new modules.

| Scenario | Expected |
| :--- | :--- |
| 10,000 nodes, full page | longest block at least 60% shorter than writing every style |
| `<style>` rule overridden by a linked sheet back to the default | the override is what is captured |
| `::before` / `::after` from a `<style>` element, also using `var()` | still painted |
| Button with `letter-spacing: inherit`, nested list, table cell, flex child with `min-width: 0` | same as writing every style |
| Color or border equal to the text color | same as writing every style |
| Inline SVG with `fill` attributes overridden by CSS | same as writing every style |
| Hidden iframe cannot be created or written | every style written, capture still tier 1 |
| Capture fails | no iframe left in the page |
| Picked element without its own background | nearest non-transparent ancestor background painted behind it |
| Page font readable / blocked by CORS / no web fonts | embedded / failure note, capture still works / nothing fetched |
| Tab open at a sub-route of the observation's page | error names that tab and the `--url` to use; nothing captured |

## Milestone 1: Write only the styles that matter (OBS-015 A, OBS-027)

- [x] **system-diagnostics/tests/test_observation_hud_capture_diff.py** (new): the style rows above, compared pixel by pixel with the write-everything fallback, and the longest main-thread block (long tasks less than 5 ms apart merged, tab in front).
- [x] **system-diagnostics/assets/hud_capture_diff.js** (new): defaults iframe, omit rule, style-sheet filter, fallback.
- [x] **system-diagnostics/assets/hud_capture_steps.js**, **hud_capture.js** and **system-diagnostics/scripts/observation_assets.py**: use it, remove the iframe at the end.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud*.py"`

## Milestone 2: Background and fonts (OBS-028, OBS-029)

- [x] **system-diagnostics/tests/test_observation_hud_capture_look.py** (new): background and font rows, including a web font whose captured text keeps its line count.
- [x] **system-diagnostics/assets/hud_capture_look.js** (new): ancestor background behind a picked element; embed the fonts the page really loaded as data URLs, cached per page, with a failure note for each one that cannot be read.
- [x] **system-diagnostics/assets/hud_capture.js** and **system-diagnostics/scripts/observation_assets.py**: use it.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud*.py"`

## Milestone 3: Name the closest tab, then check on the host app (OBS-030)

- [ ] **system-diagnostics/scripts/observation_cdp_capture.py** and **system-diagnostics/tests/test_observation_cdp_capture.py**: when no tab matches exactly, the error names the closest open tab of the same page path; never capture a guessed tab.
- [ ] **Live check on the host app (user present)**: full page, picked element and fonts, compared with a tier 4 capture; then resolve what passed with `diagnose.py observations resolve`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
