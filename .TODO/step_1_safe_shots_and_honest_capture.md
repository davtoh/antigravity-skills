# Step 1: Safe Shots and Honest Capture (OBS-031, OBS-032, OBS-025, OBS-033, OBS-028)

Parent: `obs_hud_shots_recording_and_extension_master_roadmap`, Milestone 1. Decisions D2 and D3 come from the parent.

## Architectural Pre-Flight

- **Invariants:** the store routes keep their shape; old shots without a selector still load and show; `H.capture` keeps its result shape and tiers; ES5, no dependencies; HUD assets stay under 300 lines each (`hud_capture.js` is at 280, so new logic goes in new modules registered in `observation_assets.py`).
- **Delete on Save (D2):** the x on a stored shot adds its number to a per-observation `removed` set held with the card's draft (drawer) or the edit state (dialog). The chip stays, struck through, with Undo. Save sends the DELETE calls, then the patch; Cancel, closing the card or reloading drops the set. A failed DELETE keeps the shot and says which number failed.
- **Capture only new picks (D3):** each uploaded shot records the selector it was taken from (additive field, written by the HUD, stored by `observation_screenshots.py`). Capture picked skips attached selectors that already have a shot and says "Capture 2 new of 3 picked"; with none left it shoots nothing and says why. Full page is unchanged.
- **OBS-033:** reproduce first with a fixture (inline-flex button, icon then label, label width with a fraction of a pixel); fix only what the fixture shows. If it does not reproduce, record that and take a reference shot in the live check.

| Scenario | Expected |
| :--- | :--- |
| Remove shot 2 in the drawer card, then Cancel | shot 2 still stored and shown |
| Remove shots 1 and 3, then Save | both deleted, numbers of the rest unchanged by the HUD |
| Remove a shot, then Undo, then Save | nothing deleted |
| Remove a shot in the dialog's saved-shots row, then Cancel edit | shot still stored |
| DELETE fails on Save | shot kept, status names it, the other edits still saved |
| Capture picked twice with the same two elements | second click shoots nothing and says so |
| Pick a third element after two were shot | Capture picked shoots only the third |
| Old shot without a selector | counted as not matching; never blocks a capture |
| Drawer card of an open observation | Attach ▾ > Trace only; no separate Attach Trace button |
| Button with icon and label, label width 87.4 px | clone keeps them on one line |

## Milestone 1: Delete on Save (OBS-031)

- [x] **system-diagnostics/tests/test_observation_hud_shot_remove.py** (new): the four removal rows and the failed-DELETE row above, drawer card and dialog.
- [x] **system-diagnostics/assets/hud_shot_stage.js** (new): the `removed` set per observation, mark, undo, clear, and `applyRemovals(id)` that sends the DELETEs and reports failures.
- [x] **system-diagnostics/assets/hud_capture.js**: `removeShotAction` marks instead of deleting.
- [x] **system-diagnostics/assets/hud_drawer_render.js** and **hud_drawer_actions.js**: struck-through chip with Undo; Save applies removals, discard clears them.
- [x] **system-diagnostics/assets/hud_attach.js** and **hud_core.js**: same for the dialog's saved-shots row; Cancel edit clears, Log/Save applies.
- [x] **system-diagnostics/scripts/observation_assets.py**: register the new module.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud*.py"`

## Milestone 2: Capture only new picks, drop the leftover button (OBS-032, OBS-025)

- [x] **system-diagnostics/tests/test_observation_hud_capture.py** and **test_observation_screenshots.py**: the capture rows above; the selector round-trips through the store; old shots load.
- [x] **system-diagnostics/scripts/observation_screenshots.py**: store an optional `selector` per shot (length-capped, never required).
- [x] **system-diagnostics/assets/hud_capture.js**: `capResolve` skips selectors that already have a shot and returns how many it skipped; uploads send the selector.
- [x] **system-diagnostics/assets/hud_attach.js**: the status says how many it will shoot and how many were skipped.
- [x] **system-diagnostics/assets/hud_drawer_render.js** and **tests/test_observation_hud_ux.py**: remove the standalone Attach Trace button; assert no `data-da="attach-trace"` outside the Attach menu.
- [x] **system-diagnostics/references/observation-connector-contract.md**: additive `selector` field on shots.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Eye-icon wrap, then check on the host app (OBS-033, OBS-028)

- [ ] **system-diagnostics/tests/test_observation_hud_capture_diff.py**: Chrome-gated fixture row for the icon-and-label button; fix in `hud_capture_diff.js` or `hud_capture_steps.js` only if the fixture fails.
- [ ] **Live check on the host app (user present)**: first copy reference shots out of the store; check the HUD is loaded (sidecar listening plus a fresh shot); then remove-and-cancel, capture picked twice, a picked text span over an ancestor background (OBS-028), and the "Hidden from students" button against tier 4 (OBS-033). Resolve what passed with `diagnose.py observations resolve`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
