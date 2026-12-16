# HUD on Any Page: access, host-page robustness and capture hardening (OBS-001 to OBS-018, 2026-12-15)

Source: `/frontier-architect audit` of the host-app observation sidecar store, merged with `obs_hud_capture_hardening_backlog` (live check 2 in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`), which this plan supersedes. Deferred: OBS-017 (agent-requested capture).

Rules: one milestone = one commit = one `plan_engine.py advance`. Any new control type not already described here needs user approval. HUD assets stay under 300 lines each (`test_observation_hud.py`); `hud_core.js` and `hud_drawer.js` are at 298, so the Milestone 4 split comes before the HUD milestones that grow them. Before live checks, restart the sidecar (`sidecar.py 9911`) and re-run `hud-loader.js`.

Outside this plan (one repo per plan): after Milestone 2, the sidecar repo needs `sidecar.py` to enable the token and allow its header in CORS preflight, and `hud-loader.js` to set it. The store stays open to any page until that is done; it is a prerequisite for Milestone 15.

## Milestone 1: Audit tool output bugs

Scope note (2026-12-16): `static_auditor.py` is also fixed here. A module that calls `sys.exit()` or prints on import ended the audit or corrupted its JSON, which left `audit-brief` unavailable on this repository after the `[stage]` fix.

- [x] **system-diagnostics/scripts/audit_stages.py**: send `[stage]` markers to stderr so `audit --json` prints only JSON on stdout (today `audit-brief` reports the audit as unavailable).
- [x] **system-diagnostics/scripts/brief_sections.py**: report a repository with no commits as "no commits yet", not "not a git repository".
- [x] **system-diagnostics/tests/test_audit_brief_sources.py**: `audit --json` stdout parses; `audit-brief` has an `ok` audit section; a freshly initialised repository is described correctly.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_audit*.py"`

## Milestone 2: Access token for the observation store (any site, no allowlist)

- [x] **system-diagnostics/scripts/observation_token.py**: opt-in token (user decision 2026-12-15): create a random secret once in git-ignored `.diagnostics/`, reuse it after restarts, compare in constant time. Off by default so same-origin connectors keep working.
- [x] **system-diagnostics/scripts/observation_routes.py**: when enabled, refuse every route except `/health` and `/hud.js` with 401 unless the token header matches; never return the token in a response.
- [x] **system-diagnostics/assets/hud_core.js**: send the token from `window.__FRONTIER_OBS_TOKEN__` on every store request; on 401 say how to update the snippet. Stay within the 300-line limit.
- [x] **system-diagnostics/scripts/observation_pull.py** and **observation_verify.py**: accept the token for `pull` and `verify-connector`.
- [x] **system-diagnostics/references/observation-connector-contract.md**: document the token, its default and the cross-origin risk it closes.
- [x] **system-diagnostics/tests/test_observation_token.py**: foreign page without the token cannot list, add, edit or delete; correct token works from any Origin; secret survives a restart; default-off behavior unchanged.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Tier 3 fetch under strict X.509 (Python 3.13+)

- [x] **system-diagnostics/scripts/observation_fetch.py**: build the TLS context once with `ssl.create_default_context()` and clear only `ssl.VERIFY_X509_STRICT` (keep `CERT_REQUIRED` and hostname checks); live evidence: Homebrew Python 3.14 rejects a chain CA with "Basic Constraints of CA cert not marked critical" while curl and a non-strict context both return 200.
- [x] **system-diagnostics/tests/test_observation_fetch.py**: assert the context keeps `verify_mode == CERT_REQUIRED` and `check_hostname`, and has `VERIFY_X509_STRICT` cleared; no real network.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_fetch*.py"`

## Milestone 4: Split HUD files before growing them (no behavior change)

- [x] **system-diagnostics/assets/hud_styles.js**: move the panel CSS and markup strings out of `hud_core.js`.
- [x] **system-diagnostics/assets/hud_drawer_actions.js**: move `handleDrawerAction` out of `hud_drawer.js`.
- [x] **system-diagnostics/scripts/observation_assets.py**: add both files to `HUD_FILES` in the right order.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 5: Keep host-page CSS out of the HUD (OBS-001, OBS-002)

- [x] **system-diagnostics/assets/hud_styles.js**: scope control rules under `#__frontier_hud__`, set text and background for rest, hover and focus, and restore the select arrow against a host `appearance:none !important`.
- [x] **system-diagnostics/tests/test_observation_hud_host_css.py**: Chrome-gated fixture with Foundation form CSS; readable contrast in all three states and a visible arrow, in the dialog and the drawer.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 6: Never lose an unsaved card (OBS-010, OBS-011)

- [x] **system-diagnostics/assets/hud_parking.js**: on Open, park the unsaved card (message, kind, links, picks, traces, pending shots) and restore it after Save or Cancel (user decision 2026-12-15); the parked text survives a reload; say so in the status line. Replaces the current "dropped N unsaved shots" behavior.
- [x] **system-diagnostics/assets/hud_attach.js**: show the saved screenshots of the opened observation in the dialog, with the same tier badge and remove button as the drawer.
- [x] **system-diagnostics/tests/test_observation_hud_parking.py**: park and restore through Save, Cancel, a failed save, a second Open and a reload; Open on 2 elements and 5 shots shows all 7.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 7: Pill states, pick feedback, menu and alignment (OBS-015 C, D, E, G)

- [x] **system-diagnostics/assets/hud_drawer.js**: pills show pending, uploading and error states (a failed queued shot says why); reproduce the Attach menu staying open before changing it (it closed on click in the 2026-12-15 audit test); align the "Link" button with the Link OBS input.
- [x] **system-diagnostics/assets/hud_attach.js**: say what was picked ("Picked: img.course-banner"), tell the user when the pick is a parent or child of one already attached (identical selectors are already ignored), warn when the picked node has many descendants.
- [x] **system-diagnostics/tests/**: HUD tests for pill states, nested picks and menu close.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 8: SPIKE the full-page decode failure (OBS-005, OBS-015 B)

Check first (2026-12-16): `e209f34` fixed a duplicate `xmlns` that made strict parsers return `svg_decode_failed` (seen on Windows CI). Re-run full page with that fix before testing the URL-size assumption; the original failure may already be gone.

- [x] **.frontier/scratch/obs_fullpage_decode/**: SPIKE Spec. Assumption: the full-page `svg_decode_failed` comes from the size of the `data:image/svg+xml` URL built by `encodeURIComponent`, and a Blob URL (or a scaled clone) decodes without tainting the canvas in Chrome and Edge. Metric: decode success and wall time on a large fixture page (10k+ nodes) for data URL vs Blob URL. Pass: Blob URL decodes where the data URL fails, `toDataURL` does not throw. Fail: Blob taints or fails too. Decision rule: pass -> Milestone 9 uses Blob URLs; fail -> Milestone 9 falls to a lower `maxPixels` tier 2 pass on `svg_decode_failed` and skips the retry for full page. Track with `plan_engine.py spike init`.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status`

## Milestone 9: Fix the full-page ladder (OBS-005)

SPIKE result (2026-12-16, fail): page size does not cause `svg_decode_failed` and Blob URLs taint the canvas. XML-invalid markup in the clone reproduces it at 107 nodes in Chrome and Edge. The planned lower-`maxPixels` fallback was dropped because it cannot repair malformed XML. Verdict: `plan_engine.py spike status obs_fullpage_decode`.

- [x] **system-diagnostics/assets/hud_capture.js**: clean the detached clone before `XMLSerializer` (drop comments and attributes whose names are not valid XML, strip control characters and lone surrogates from text and attribute values); cap each canvas side at 65535 px in `capScale`; treat an empty PNG (`data:,`) as a failure, never as tier 1; do not run the OBS-005 retry for full page (it doubles the main-thread cost).
- [x] **system-diagnostics/tests/**: Chrome-gated tests that full page returns tier 1 or 2 on the first click for a page with XML-invalid markup (`@click`, unbound prefix, control character, `--` comment, lone surrogate) and for a page tall enough to pass the 65535 px side limit, with a non-empty PNG.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 10: Full-page cost and progress (OBS-015 A)

Approval (2026-12-16): show step messages in the existing status line, with a percentage while inlining styles. Full page on 10,000 nodes or more warns first and starts on the second click. The HUD stays visible and is left out of the clone.

- [x] **Approval**: ask the user whether to show step messages in the existing status line ("cloning the page...", "inlining styles...", "painting...", "uploading...") and a warning before full page on large documents (node count threshold); record the answer before any edit.
- [x] **system-diagnostics/assets/hud_capture.js**: report progress per step through a callback and yield to the event loop between clone, style inlining, serialize and decode so the tab stays responsive.
- [x] **system-diagnostics/tests/**: HUD test that progress callbacks fire in order.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 11: Clone fidelity (OBS-015 F)

- [ ] **system-diagnostics/assets/hud_capture.js**: copy live form state into the clone (`select` selected option, `input` value and checked, `textarea` text) so values are not blank; check MUI outlined labels overlapping values and fix if it is a clone artifact.
- [ ] **system-diagnostics/tests/**: Chrome-gated test that a `select` set by script renders its value in the capture.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 12: Keep the dialog on screen (OBS-013)

- [ ] **system-diagnostics/assets/hud_followup.js**: on window resize, keep a dragged dialog attached to its nearest edge and inside the viewport; leave an undragged dialog alone.
- [ ] **system-diagnostics/tests/test_observation_hud_resize.py**: Chrome-gated shrink and grow from the left and right edges.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 13: Linking and helper text (OBS-012, OBS-014, OBS-018)

- [ ] **system-diagnostics/assets/hud_links.js**: one parser for IDs separated by commas, spaces or semicolons; Enter or choosing a suggestion links immediately; the Link button stays; invalid IDs are named and valid ones still link. Add the same field to the dialog for new cards.
- [ ] **system-diagnostics/assets/hud_drawer_render.js**: titles on every drawer button; shot pills explain their tier and stored failure in plain words, reachable by keyboard focus.
- [ ] **system-diagnostics/tests/test_observation_hud_links.py**: multi-ID, Enter, suggestion, self-link and duplicate cases; no drawer button without a title; focusable pill help.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 14: SPIKE running on strict pages (OBS-016)

- [ ] **.frontier/scratch/obs_hud_strict_pages/**: SPIKE Spec. Assumption: a small unpacked browser extension can run the HUD on pages that enforce Trusted Types and a strict `connect-src`, where a pasted snippet cannot. Metric: on local fixtures with both policies, the HUD opens and one observation is saved. Pass: both work in Chrome and Edge without weakening page policies. Fail: either is blocked. Decision rule: pass -> propose an extension plan to the user; fail -> document the limit and make the loader print a clear message. Track with `plan_engine.py spike init`.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status`

## Milestone 15: Live check (manual, user present)

- [ ] **.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md**: full page first click, a cross-origin no-CORS image (tier 3 must win), pill states, pick feedback, select fidelity; dialog and controls in the light theme, parking, resize with DevTools, multi-ID linking and the token; tier 4 CDP with the HUD hidden only if the user allows the attach; anything not run stays UNVERIFIED.
- [ ] **All observations in this plan**: resolve what passed with `diagnose.py observations resolve --id <ID> --resolution "..." --commit <sha> --path .`; leave the rest open.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
