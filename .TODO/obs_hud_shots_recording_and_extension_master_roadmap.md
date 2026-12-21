# Master Roadmap: Safe Shots, Recording Options, Performance Recording and the Browser Extension

> Origin: `/frontier-architect audit` of the observation sidecar store, 2026-12-18 (12 active observations; OBS-015, OBS-023, OBS-024 and OBS-026 resolved in the audit, awaiting the user's Confirm in the HUD). Use `plan_engine.py status|next`; only Milestone 1 is active, later ones are *Deferred to Next Turn / Milestone*.

Goal: stop the HUD from losing shots and adding duplicate ones, then let Record capture what the user chooses, including where the time goes after an action, and finally run the HUD on strict pages as a browser extension.

Related plan: `obs_hud_trust_and_agent_capture_master_roadmap` (completed; its Milestone 4 left OBS-025 half done).

## Decisions (user, 2026-12-18)

| ID | Decision |
| :--- | :--- |
| D1 | Scope: bugs (OBS-031, OBS-032, OBS-025, OBS-033, live proof of OBS-028), recording options (OBS-020), the browser extension (OBS-021 / OBS-016), and a new performance recording (OBS-034). |
| D2 | Removing a shot (drawer card or dialog) only marks it. Save deletes it, Cancel restores it. |
| D3 | Capture picked shoots only attached elements that have no shot yet, and says how many it will shoot. With none left it says so and shoots nothing. |
| D4 | Observations fixed by earlier plans are resolved by the agent with their commit; the user confirms each in the HUD. |

## Audit findings (Symptom-to-Root-Cause Matrix)

| P | ID | Symptom | Root cause | Missed by |
| :--- | :--- | :--- | :--- | :--- |
| P0 | OBS-031 | Removing a shot pill deletes the file; Cancel cannot restore it | `hud_capture.js` `removeShotAction` sends DELETE on the x click, from the drawer card and the dialog | tests, ui |
| P1 | OBS-032 | Capture picked adds duplicate shots | `hud_capture.js` `capPicked`/`capResolve` shoot every attached element on each click; shots do not record their selector, so there is nothing to compare against | tests, ui |
| P1 | OBS-025 | Card shows Attach ▾ > Trace and the old Attach Trace button | `hud_drawer_render.js` still renders `data-da="attach-trace"` after `fc97da9` | tests |
| P2 | OBS-033 | Tier 1 clone wraps the eye icon above "Hidden from students" | UNVERIFIED: not reproduced yet | ui |
| P2 | OBS-028 | Picked element without its own background is unreadable | Fix shipped (`hud_capture_look.js`) but the live check shot a button with its own background | ui |

## Milestone 1: Safe shots and honest capture (OBS-031, OBS-032, OBS-025, OBS-033, OBS-028)

- [x] **.TODO/step_1_safe_shots_and_honest_capture.md**: complete the child plan (delete on Save, capture only new picks, drop the leftover button, reproduce the eye-icon wrap, live check with the user present).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: Recording options in one trace (OBS-020)

*Deferred to Next Turn / Milestone.*

- [x] **Approval**: show the user where the Clicks / Network / Console / Navigation choices sit before Record starts (new control type needs approval).
- [x] **system-diagnostics/assets/hud_recorder.js** (and a new module if it passes 300 lines): per-type toggles and a limit per type so a chatty page cannot push a click out of the timeline; one ordered timeline kept; optional console warn/log; network adds method and failure reason, never bodies.
- [x] **system-diagnostics/scripts/observation_traces.py** and **references/observation-connector-contract.md**: additive event fields and the per-type limits; old traces still load.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Performance recording (OBS-034)

*Deferred to Next Turn / Milestone.* Depends on Milestone 2: performance is one more recording type in the same timeline.

- [ ] **SPIKE `obs_perf_record`** (`.frontier/scratch/obs_perf_record/`, track with `plan_engine.py spike init`). **Assumption:** a page script can tie each user action to its cost with `PerformanceObserver` alone (`event` timing for interaction-to-next-paint, `long-animation-frame` with script attribution, `longtask`, `resource` timing), without CDP and without slowing the page. **Metric:** for a synthetic click handler that blocks 300 ms and starts a 1 s request, whether the recorded entry names the click, the blocking script and the request; overhead of recording on a 10,000-node page. **Pass:** click, script and request are all attributed in Chrome and Edge, recording adds under 5% to the longest block. **Fail:** no script attribution without CDP, or over 15% overhead. Otherwise inconclusive. **Timebox:** 1 day. **Decision rule:** pass -> build it in the HUD as a Record type; fail -> offer it only through tier 4 (CDP `Tracing`) when a debug port exists.
- [ ] **system-diagnostics/assets/** (new module) and **observation_traces.py**: apply the SPIKE decision; per action show the slowest step (script, style and layout, request) in the trace chip.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status`

## Milestone 4: Browser extension for strict pages (OBS-021, OBS-016)

*Deferred to Next Turn / Milestone.* Depends on Milestones 2 and 3: Record needs a main-world script for network, console, navigation and performance. Evidence: SPIKE `obs_hud_strict_pages` (pass, 2026-12-16), prototype in `.frontier/scratch/obs_hud_strict_pages/`.

- [ ] **system-diagnostics/extension/** (new): unchanged HUD bundle as an isolated-world content script, service worker relays to the store and holds the token, main-world tap only while Record is on, toolbar activation, token setup, recording ID header.
- [ ] **system-diagnostics/scripts/skill_packager.py** or **diagnose.py expose**: a command that builds the unpacked extension from the HUD assets so it never forks them.
- [ ] **Live check (user present)**: Load unpacked, a real strict page, an https page reaching the local store, iframes; record what a managed browser policy blocks.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Out of scope

Observations logged on other machines (IDs clash across stores); merge them with `observations pull` first.
