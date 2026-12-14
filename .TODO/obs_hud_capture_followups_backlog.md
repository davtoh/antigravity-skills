# HUD Capture Follow-ups (from obs_screenshot_capture_plan live check, 2026-12-14)

- **Source:** live check on `<host app>/app/page` (Edge); evidence in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`. Observations live in the sidecar store `<sidecar repo>/.diagnostics` (OBS-005 to OBS-009; OBS-001 to OBS-003 are earlier HUD UX findings that are separate cards).
- **UI rule:** any new control type needs user approval before it is built; the "Attach menu" below is a proposal, not an approved design.
- **Prerequisite for live re-checks:** restart the sidecar (`sidecar.py 9911`) so it imports the current scripts; it was started before the tier 3 and tier 4 code existed.

### Correctness (OBS-005, OBS-006)

- [ ] **system-diagnostics/assets/hud_capture.js** and **hud_drawer.js**: Reproduce OBS-005 (Full page: first click tier 5 "no image", second tier 1) with a Chrome-gated test or a recorded repro; then fix the cause (suspect capture starting before the page or HUD chrome settles) or retry once on a tier 5 result before storing a placeholder.
- [ ] **system-diagnostics/assets/hud_drawer.js**: OBS-006: Capture with no picked element must say "pick an element first" (status line), never act silently; add a jsdom-free HUD test next to `test_observation_hud_ux.py`.

### Shot management (OBS-007)

- [ ] **system-diagnostics/scripts/observation_routes.py** and **observation_screenshots.py**: additive `DELETE /observations/{id}/screenshot/{n}` (remove the entry and its file; `404` unknown n; same gating and loopback rules); document in the contract and schema.
- [ ] **system-diagnostics/assets/hud_drawer.js**: list every shot of an observation (tier badge, thumbnail, an x per shot) and make a new attach add a shot instead of replacing the previous one; remove calls the new route.

### Placement and layout (OBS-008, plus OBS-003 "Link New" duplicate)

- [ ] **system-diagnostics/assets/hud_drawer.js**: propose (ask first) a single compact "Attach" menu on the Copy/Link row (Pick element, Capture picked, Full page, Capture with browser) and a thumbnail strip shown only when shots exist; also expose it from the "Debug observation" dialog so the buttons exist where observations are created; remove the duplicate "Link New" inside the expanded card.

### Capture quality (OBS-009)

- [ ] **system-diagnostics/scripts/observation_cdp_capture.py**: hide the HUD (`display:none` on its root, restored in `finally`) around `Page.captureScreenshot`, or record `hud_visible` in the summary; test in `test_observation_cdp_capture.py` that the HUD root is absent from the clip and restored afterwards.
- [ ] **system-diagnostics/scripts/observation_cdp_capture.py**: when the stored selector matches nothing, say so and offer the whole-page fallback (`--full`) instead of failing only; update `observations.md` to state that `--debug-port` needs a browser started with a debug port, not the `edge://inspect` toggle.

### Tier 3 reach and remaining live checks

- [ ] **system-diagnostics/assets/hud_capture.js**: after tier 2 fails on a cross-origin image, POST its `src` as `fetch_url` (tier 3) before falling to the tier 5 placeholder; Chrome-gated test with a no-CORS image; keep the file under 300 lines.
- [ ] **Live check (manual, user present)**: with the restarted sidecar, capture a cross-origin course image (record which tier wins), a video and a full page, and record the results in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`; anything not run stays UNVERIFIED.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 1: Work through the backlog

- [ ] **.TODO/obs_hud_capture_followups_backlog.md**: Land every backlog item above and record evidence.

Verifier: `python -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
