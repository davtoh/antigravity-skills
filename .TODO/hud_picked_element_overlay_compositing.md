# HUD Picked-Element Overlay Compositing (`OBS-169`)

- **Slug**: `hud_picked_element_overlay_compositing`
- **Status**: `IN_PROGRESS`
- **Scope**: `OBS-169`
- **Related plan**: `session8_wipe_bev_offline_and_hud_upload`

---

## Scenario Combinations Matrix

| Scenario | Expected Behavior | Verifying Test |
| :--- | :--- | :--- |
| Picked `<img>` / `<canvas>` / `<video>` with **no** overlapping sibling overlays | Keeps fast `capMedia()` raster capture path unchanged | `system-diagnostics/tests/test_observation_hud_capture_overlays.py` |
| Picked `<img>` (e.g., `#live-stream-img`) with visible overlapping sibling `<canvas>` or positioned HUD overlays intersecting its bounding rect | Composites nearest containing/positioning ancestor subtree (using `capSwap` for media/canvases) cropped to the picked element's bounding rect | `system-diagnostics/tests/test_observation_hud_capture_overlays.py` |
| Overlapping sibling is `hidden`, `display: none`, `visibility: hidden`, `opacity: 0`, or HUD's own container | Ignored; does not trigger ancestor compositing or pollute screenshot | `system-diagnostics/tests/test_observation_hud_capture_overlays.py` |
| Ancestor subtree SVG/CORS render fails | Gracefully falls back to `capMedia()` with existing warning metadata | `system-diagnostics/tests/test_observation_hud_capture_overlays.py` |

---

## Milestone 1: Composite Visually Overlapping Sibling Overlays on Picked-Element HUD Captures (`OBS-169`)

**Goal**: Ensure `"Shot picked"` captures visually overlapping sibling/positioned overlays (such as BEV minimap canvases and HUD annotations) when the user picks a media element (`<img>`, `<canvas>`, `<video>`).

- [x] **system-diagnostics/assets/hud_capture.js**: Detect when a picked element (including `CAP_MEDIA` `<img>`/`<canvas>`/`<video>`) has visible overlapping sibling/positioned overlays within its bounding rect; composite via nearest containing/positioning ancestor subtree cropped to the picked element rect (with `capSwap` for media/canvases), falling back to `capMedia()` on CORS/SVG error.
- [x] **system-diagnostics/tests/test_observation_hud_capture_overlays.py**: Add unit/fixture test verifying picked `<img>` with overlapping sibling `<canvas>` overlays captures the composited visual region instead of raw `<img>` only, while ignoring hidden/HUD overlays and preserving `capMedia()` fallback.

**Verifier (OS-agnostic)**:
- [x] `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
