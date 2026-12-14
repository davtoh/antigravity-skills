# HUD Screenshot Capture (in-page first, CDP as fallback)

> Promoted from SPIKE `obs_screenshot_capture` (verdict pass: SSIM >= 0.95 on 5/6 fixture cases, headless Chrome). Evidence: `.frontier/scratch/obs_screenshot_capture/results_foreignObject.json`, prototype `capture_methods.js`, harness `harness.py`.

## Architectural Pre-Flight

- **Goal:** the debug HUD attaches element, ROI and full-page images to an observation so an agent can judge styling, without needing a CDP debug port in the common case.
- **Invariants:** HUD stays gated (`__FRONTIER_DEBUG__ === true`, loopback only, default-off); contract v1 stays backward compatible (new route and field are additive); HUD source stays ES5 (no `async`/`await`; port the spike's Promise code); no secrets in source; `.diagnostics/` is never committed.
- **Capture cascade (per element, first success wins; record which tier produced the image and why earlier ones failed):**
  1. **In-page direct:** SVG `foreignObject` for DOM subtrees; `drawImage` for the element itself when it is a canvas, video or img.
  2. **In-page CORS retry (cross-origin media):** when tier 1 throws a tainted-canvas `SecurityError`, reload that image with `crossOrigin = 'anonymous'` (or `fetch(url, {mode: 'cors'})` to a blob). Works whenever the remote host sends `Access-Control-Allow-Origin`, which many sites do; no CDP needed.
  3. **Sidecar fetch (proposal, needs its own check):** the loopback sidecar GETs the image URL the page already loaded and returns the bytes. Works for public CDN images with no CORS; fails for cookie-authenticated ones. Must only fetch URLs the HUD submits, with scheme/size/timeout limits, to avoid an open fetch proxy.
  4. **CDP clip capture:** when a debug port is available (`DevToolsActivePort` via `cdp_inspect.py`), `Page.captureScreenshot` with the element rect. Exact, handles everything, needs the port.
  5. **Placeholder:** no image; store rect, tag, URL and `capture_failed` reason so the observation stays useful.
- **Edge cases:** DPR 2 (scale canvas by `devicePixelRatio`); full page uses `scrollWidth/Height`; closed shadow roots and cross-document iframes unsupported (document); protected/DRM video taints and falls to tier 4/5; huge pages (cap pixels, downscale); `<video>` frame is a snapshot, not motion.
- **Privacy:** screenshots can contain personal data. Store only under `.diagnostics/screenshots/`, cap size, never echo base64 into logs, and keep the existing redaction rules for text fields.
- **Known measured limits to carry forward:** only headless Chrome and a static-frame video were measured; Edge and the live host-app page are not yet measured (Milestone 3 closes this).
- **Verifier:** `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"` and `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/assets system-diagnostics/scripts`.

## Milestone 1: In-page capture engine (tiers 1, 2, 5)

**Verifier**: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

- [ ] **system-diagnostics/assets/hud_capture.js**: new ES5 module exposing `H.capture(target, opts)` returning a Promise of `{png, tier, size, dpr, failures[]}`; port `foreignObject` and direct-rasterise from the spike; implement the tier 2 CORS retry; tier 5 placeholder result. Stay under 300 lines.
- [ ] **system-diagnostics/scripts/observation_assets.py**: add `hud_capture.js` to `HUD_FILES` (before `hud_drawer.js`) and keep the gate wrapper behaviour unchanged.
- [ ] **system-diagnostics/tests/test_observation_hud_capture.py**: Chrome-gated test (skip, not fail, without Chrome/node) using the spike fixture, a second local origin for cross-origin images served with and without `Access-Control-Allow-Origin`; asserts tier chosen and SSIM-equivalent check (use a pixel-diff threshold, standard library only; no numpy dependency in the repo).
- [ ] **system-diagnostics/tests/fixtures/capture_fixture.html**: promote the six-case fixture from scratch.

## Milestone 2: Wire to the contract, store and HUD UI

**Verifier**: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

- [ ] **system-diagnostics/scripts/observation_routes.py**: additive `POST /observations/{id}/screenshot` (PNG base64 JSON body, size cap, loopback and gating as existing routes, `415`/`413`/`404` errors); keep the handler within the 25-line route budget by delegating to a new module.
- [ ] **system-diagnostics/scripts/observation_screenshots.py**: validate PNG magic bytes and caps, write to `.diagnostics/screenshots/<OBS-id>-<n>.png`, return metadata (`tier`, `size`, `dpr`, `failures`); add a `screenshots[]` summary (max 5) to the entry via `observation_store` without breaking v1 readers.
- [ ] **system-diagnostics/assets/hud_picker.js** and **hud_drawer.js**: "Capture" action next to the picked element(s) and a full-page option; show the tier used and a thumbnail; reuse the existing drawer controls (ask before adding any new UI control type).
- [ ] **system-diagnostics/references/observation-connector-contract.md** and **observation_contract.schema.json**: document the route, the `screenshots[]` field and the cascade; keep `test_observation_contract_doc.py` green.
- [ ] **system-diagnostics/scripts/observation_cli.py**: `observations show <ID>` lists screenshot paths so agents can open them.
- [ ] **system-diagnostics/tests/test_observation_screenshots.py**: route tests (valid PNG, non-PNG, oversize, disabled gate, unknown id) plus store round-trip.

## Milestone 3: Server-side fallbacks, live verification, docs

**Verifier**: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [ ] **system-diagnostics/scripts/observation_screenshots.py**: tier 3 sidecar fetch (`POST /observations/{id}/screenshot` accepting `{fetch_url}`; http/https only, size and time limits, content-type must be `image/*`, no redirects to non-http schemes). If this tier looks unsafe in review, drop it and record why.
- [ ] **system-diagnostics/scripts/observation_cdp_capture.py**: tier 4 helper that reuses `cdp_inspect.py` attach logic (`DevToolsActivePort`) to clip-capture a selector for an existing observation; `diagnose.py observations capture <ID>`; clear message when no debug port.
- [ ] **system-diagnostics/tests/test_observation_cdp_capture.py**: Chrome-gated end-to-end (ephemeral port, isolated temp dir) covering tier 3 and tier 4 against a cross-origin image without CORS.
- [ ] **Live check on the host app (manual, user present)**: with the sidecar running and `hud-loader.js` run in Edge on `/app/page`, capture a styled element, a course image (note which tier wins), a video and a full page; record results in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`. Mark anything not run as UNVERIFIED.
- [ ] **system-diagnostics/references/observations.md** and **SKILL.md**: document the cascade, tier limits, privacy notes and the live-check result.
- [ ] **CHANGELOG.md**: Record milestone completion via 'python "system-diagnostics/scripts/diagnose.py" changelog add'

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Same-origin element | tier 1 succeeds |
| Cross-origin image with CORS headers | tier 1 taints, tier 2 succeeds, no CDP |
| Cross-origin image without CORS, public URL | tiers 1-2 fail, tier 3 succeeds |
| Cross-origin image, authenticated URL, debug port open | tiers 1-3 fail, tier 4 succeeds |
| Same, no debug port | tier 5 placeholder with `capture_failed` reason |
| DPR 2 | output pixel size is 2x the CSS size |
| Full page taller than the pixel cap | downscaled, `size` records the final dimensions |
| Gate off (`__FRONTIER_DEBUG__` not true) | `hud_capture.js` adds nothing and runs nothing |
| Non-PNG or oversize upload | `415` / `413`, nothing written |
| Chrome or node missing | gated tests skip, not fail |
