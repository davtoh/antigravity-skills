# Master Roadmap: Trustworthy Observations and Agent-Requested Captures

> Origin: `/frontier-architect audit` of the host-app observation sidecar store, 2026-12-17 (15 active observations). Use `plan_engine.py status|next`; only Milestone 1 is active, later ones are *Deferred to Next Turn / Milestone*.

Goal: stop imports from destroying observations, make captures readable without freezing the tab, tidy the HUD controls, then let an agent ask for a capture with the user in control.

## Decisions (user, 2026-12-17)

| ID | Decision |
| :--- | :--- |
| D1 | Scope: data loss, capture quality, HUD buttons and agent captures, plus a profiling SPIKE before the freeze is fixed. |
| D2 | Approval: the user picks when a request arrives: Allow once, Allow for this session, or Deny. If nothing was chosen, every request needs its own approval. If the user cannot be asked, nothing is captured and the request expires. Session approval ends on page reload. |
| D3 | Selector not on the page: name the page to open, keep the request pending until the user gets there or it expires (2 minutes). The HUD never navigates. |
| D4 | Limit: 1 pending request, 5 per minute. An agent request is refused when the observation already has 5 shots. |
| D5 | The 5-shot cap stays, but the HUD discourages reaching it and suggests a separate linked observation. No reason for the number 5 is recorded in `obs_screenshot_capture_plan` or the code. Confirmed 2026-12-17: advice from the 4th shot with a one-click linked observation; a capture that would delete the oldest shot needs a second click. |
| D6 | HUD layout (approved 2026-12-17): History is removed (Observations opens the same drawer). The dialog row is flat: Pick, Record, Shot picked, Full page, with no menu. In the drawer card, Attach ▾ gains Trace, which replaces the Attach Trace button. While the dialog is open the pill says Close Observation. Observations, the toggle and Log get titles. |

## Working assumptions (not yet confirmed by the user)

- Observation IDs keep the `OBS-NNN` format. OBS-019 also proposed a machine tag (`OBS-MAC-021`); a hidden permanent uid fixes the overwrite without changing every ID parser.

## Milestone 1: Observation identity and linked store (OBS-019, OBS-022)

- [x] **.TODO/step_1_observation_identity_and_linked_store.md**: complete the child plan (import and pull match by uid, links remapped, IDs never reused, `advance` reads the linked store).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: SPIKE what freezes a full-page capture (OBS-015 A, OBS-027)

*Deferred to Next Turn / Milestone.* Ledger: `plan_engine.py spike status obs_capture_paint_profile`.

- [x] **.frontier/scratch/obs_capture_paint_profile/**: profile the real `hud_capture.js` in headless Chrome and Edge and record the verdict. **Assumption:** the freeze comes from the size of the serialized page, because every computed style is written on every node; writing only the styles that differ from the browser default removes most of it. **Metric:** longest main-thread block and time per sub-step (URL encoding, SVG decode, canvas draw, PNG encoding), from `performance.now()` marks, `PerformanceObserver` long tasks and a CDP `Tracing` capture; pixel similarity of both variants. **Pass:** longest block at least 60% shorter and at most 2 s at 10,000 nodes, SSIM at least 0.95 against today's output. Fail: under 30% shorter, or over 5 s, or SSIM under 0.90. Otherwise inconclusive. **Fixture and timebox:** synthetic pages of 1,000, 5,000 and 10,000 nodes with nested flex layouts; 1 day. **Decision rule:** pass -> Milestone 3 writes only non-default styles; fail -> Milestone 3 keeps the clone, lowers the full-page resolution and points large pages to the browser capture (tier 4).
- [x] **.frontier/scratch/obs_capture_paint_profile/FINDINGS.md**: also say whether the harness is worth keeping as a `diagnose.py` profiling command; if yes, propose it, do not build it here.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status`

## Milestone 3: Readable captures without the freeze (OBS-015 A, OBS-027, OBS-028, OBS-029, OBS-030)

*Deferred to Next Turn / Milestone.* Child plan after the Milestone 2 verdict.

**Milestone 2 result (pass, 2026-12-17):** write only non-default styles. At 10,000 nodes the longest block fell from 2,453 to 412 ms in Chrome and from 1,972 to 249 ms in Edge, with identical pixels; lowering the resolution did not shorten it. Compare inherited properties with the parent and currentcolor properties with the element's own color, and always write `min-width`/`min-height` on flex and grid children. Not tested yet: a real host-app page, images, inline SVG, tables, pseudo-elements, Windows. In the test, merge long tasks less than 5 ms apart and keep the tab in front.

- [x] **system-diagnostics/assets/hud_capture_steps.js**: apply the Milestone 2 decision; a Chrome-gated test guards the longest main-thread block.
- [x] **system-diagnostics/assets/**: paint the nearest non-transparent ancestor background behind a picked element; embed the page's readable web fonts in the clone, and record a failure note when a font cannot be read. New module: `hud_capture.js` is at 275 of 300 lines.
- [x] **system-diagnostics/scripts/observation_cdp_capture.py**: when no tab matches exactly, name the closest open tab of the same page path in the error; never capture a guessed tab.
- [x] **Live check on the host app (user present)**: full page, picked element and fonts, compared with a tier 4 capture.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 4: HUD controls and shot advice (OBS-023 to OBS-026, D5)

*Deferred to Next Turn / Milestone.*

- [x] **Approval**: show the user the proposed button layout before any edit (keep Observations and drop History; where Pick, Attach and Trace go).
- [x] **system-diagnostics/assets/hud_styles.js** and **hud_attach.js**: build the approved layout; titles on Observations, Log Observation and Log; the toggle says what it does when the dialog is open.
- [x] **system-diagnostics/assets/hud_attach.js**: shot advice per D5, with a one-click linked observation using the existing follow-up flow.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud*.py"`

## Milestone 5: Agent-requested captures (OBS-017)

*Deferred to Next Turn / Milestone.* Depends on Milestone 3: it uses the same capture code.

- [ ] **system-diagnostics/scripts/observation_requests.py** (new) and **observation_routes.py**: request queue with create, poll, claim and complete; 2-minute expiry and the D4 limits enforced by the server; token required like every other store route.
- [ ] **system-diagnostics/scripts/observation_cli_remote.py**: `observations request-capture --id <ID> [--selector S | --full] [--note N]` waits for the result and reports captured, denied, expired or refused.
- [ ] **system-diagnostics/assets/hud_requests.js** (new): polls while the HUD is loaded, shows what will be captured and why, offers the D2 choices, follows D3; poll traffic stays out of recorded traces.
- [ ] **system-diagnostics/references/observation-connector-contract.md** and **observations.md**: additive routes, limits and privacy.
- [ ] **Live check on the host app (user present)**: allow once, allow for session, deny, wrong page, expiry; then resolve what passed with `diagnose.py observations resolve`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Out of scope

OBS-020 (recording options) and OBS-016 / OBS-021 (browser extension for strict pages) stay open.
