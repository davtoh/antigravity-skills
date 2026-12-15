# HUD Capture Follow-ups (from obs_screenshot_capture_plan live check, 2026-12-14)

Source: live check on `<host app>/app/page` (Edge); evidence in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`. Observations live in the sidecar store `<sidecar repo>/.diagnostics` (OBS-005 to OBS-009; OBS-001 to OBS-003 are earlier HUD UX findings that are separate cards).

Rules: one milestone = one commit = one `plan_engine.py advance`. Any new control type needs user approval before it is built (see the Approval box in Milestone 7). Before live re-checks, restart the sidecar (`sidecar.py 9911`) so it imports the current scripts.

Layout note (2026-12-14): rewritten from 9 checkboxes above a single catch-all milestone, which the engine could not track, into commit-sized milestones. Milestones 1 to 3 were already committed and are back-filled with their SHAs via `advance --commit`.

## Milestone 1: Hide the HUD in tier 4 CDP capture and add the --full fallback (OBS-009)

- [x] **system-diagnostics/scripts/observation_cdp_capture.py**: hide the HUD (`display:none` on its root, restored in `finally`) around `Page.captureScreenshot`; test in `test_observation_cdp_capture.py` that the HUD root is absent from the clip and restored afterwards.
- [x] **system-diagnostics/scripts/observation_cdp_capture.py**: when the stored selector matches nothing, say so and offer the whole-page fallback (`--full`); update `observations.md` to state that `--debug-port` needs a browser started with a debug port, not the `edge://inspect` toggle.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_cdp_capture.py"`

## Milestone 2: DELETE screenshot route (OBS-007, server half)

- [x] **system-diagnostics/scripts/observation_routes.py** and **observation_screenshots.py**: additive `DELETE /observations/{id}/screenshot/{n}` (remove the entry and its file; `404` unknown n; same gating and loopback rules); document in the contract and schema.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_screenshots.py"`

## Milestone 3: Capture without a pick says "pick an element first" (OBS-006)

- [x] **system-diagnostics/assets/hud_capture.js** and **hud_drawer.js**: Capture with no picked element says "pick an element first" on the status line, never acts silently; jsdom-free HUD test `test_observation_hud_capture_guard.py`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud_capture_guard.py"`

## Milestone 4: Tier 3 sidecar fetch for cross-origin images

- [x] **system-diagnostics/assets/hud_capture.js**: after tier 2 fails on a cross-origin image, POST its `src` as `fetch_url` (tier 3) before falling to the tier 5 placeholder; keep the file under 300 lines.
- [x] **system-diagnostics/tests/test_observation_hud_tier3.py**: test with a no-CORS image (Chrome-gated parts skip when Chrome is absent); document the automatic tier 3 attempt in `observations.md`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud_tier3.py"`

## Milestone 5: Full page first click falls to tier 5 (OBS-005)

- [x] **system-diagnostics/tests/**: reproduce OBS-005 (Full page: first click tier 5 "no image", second click tier 1) with a Chrome-gated test or a recorded repro.
- [x] **system-diagnostics/assets/hud_capture.js**: fix the cause (suspect capture starting before the page or HUD chrome settles), or retry once on a tier 5 result before storing a placeholder.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 6: Shot list in the drawer (OBS-007, UI half)

- [x] **system-diagnostics/assets/hud_drawer.js**: list every shot of an observation (tier badge, thumbnail, an x per shot); a new attach adds a shot instead of replacing the previous one; the x calls the Milestone 2 DELETE route.
- [x] **system-diagnostics/tests/**: HUD test for add-not-replace and delete.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 7: Attach menu and placement (OBS-008, OBS-003 "Link New" duplicate)

- [x] **Approval**: ask the user (AskUserQuestion) whether to build a single compact "Attach" menu on the Copy/Link row (Pick element, Capture picked, Full page, Capture with browser), a thumbnail strip shown only when shots exist, and the same menu in the "Debug observation" dialog; record the answer here before any edit.
  - [x] Answer (2026-12-14): the Attach menu does NOT go beside Copy/Link New. It goes in the "Debug Observation" dialog (both new and opened via "Open", where it captures straight to the edited OBS id) and in the expanded card (replacing the loose Pick & Attach / Capture / Full page buttons). In a new observation, shots queue as pending chips and upload right after Log creates the id. "Capture with browser" (tier 4 CDP) is left out for now. Thumbnail strip already shipped in M6. In the dialog the menu holds Capture picked and Full page only (the dialog's Pick button already sits on that row).
- [x] **system-diagnostics/assets/hud_drawer.js**: build only the approved option; remove the duplicate "Link New" inside the expanded card.
- [x] **system-diagnostics/tests/**: HUD test for the approved controls.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 8: Live check (manual, user present)

- [x] **.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md**: with the restarted sidecar, capture a cross-origin course image (record which tier wins), a video and a full page, and record the results; anything not run stays UNVERIFIED.
- [x] **OBS-005 to OBS-009**: resolve each addressed observation with `diagnose.py observations resolve --id <ID> --resolution "..." --commit <sha> --path .`, then confirm none dangle with `diagnose.py observations list --path .`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
