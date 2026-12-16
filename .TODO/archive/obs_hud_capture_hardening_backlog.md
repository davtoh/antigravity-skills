# HUD Capture Hardening (from obs_hud_capture_followups_backlog live check, 2026-12-15)

> Status: SUPERSEDED (2026-12-15, not started). All tasks moved to `obs_hud_any_page_backlog`.

Source: live check 2 in `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`. Observations live in the sidecar store `<sidecar repo>/.diagnostics`: OBS-005 (still failing), OBS-009 (never live-checked) and OBS-015 notes A to G. OBS-001, OBS-002 and OBS-010 to OBS-014 are separate HUD UX cards and out of scope here.

Rules: one milestone = one commit = one `plan_engine.py advance`. Any new control type needs user approval before it is built. Before live re-checks, restart the sidecar (`sidecar.py 9911`) and re-paste `hud-loader.js`. HUD assets stay under 300 lines each (`test_observation_hud.py`).

## Milestone 1: Tier 3 fetch under strict X.509 (Python 3.13+)

- [ ] **system-diagnostics/scripts/observation_fetch.py**: build the TLS context once with `ssl.create_default_context()` and clear only `ssl.VERIFY_X509_STRICT` (keep `CERT_REQUIRED` and hostname checks); live evidence: Homebrew Python 3.14 rejects a chain CA with "Basic Constraints of CA cert not marked critical" while curl and a non-strict context both return 200.
- [ ] **system-diagnostics/tests/test_observation_fetch.py**: assert the context keeps `verify_mode == CERT_REQUIRED` and `check_hostname`, and has `VERIFY_X509_STRICT` cleared; no real network.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_fetch*.py"`

## Milestone 2: SPIKE the full-page decode failure (OBS-005, OBS-015 B)

- [ ] **.frontier/scratch/obs_fullpage_decode/**: SPIKE Spec. Assumption: the full-page `svg_decode_failed` comes from the size of the `data:image/svg+xml` URL built by `encodeURIComponent`, and a Blob URL (or a scaled clone) decodes without tainting the canvas in Chrome and Edge. Metric: decode success and wall time on a large fixture page (10k+ nodes) for data URL vs Blob URL. Pass: Blob URL decodes where the data URL fails, `toDataURL` does not throw. Fail: Blob taints or fails too. Decision rule: pass -> Milestone 3 uses Blob URLs; fail -> Milestone 3 falls to a lower `maxPixels` tier 2 pass on `svg_decode_failed` and skips the retry for full page. Track with `plan_engine.py spike init`.

Verifier: `sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py spike status`

## Milestone 3: Fix the full-page ladder (OBS-005)

- [ ] **system-diagnostics/assets/hud_capture.js**: apply the SPIKE decision; on `svg_decode_failed` try the fallback instead of going straight to tier 5; do not run the OBS-005 retry for full page (it doubles the main-thread cost).
- [ ] **system-diagnostics/tests/**: Chrome-gated test on a large fixture page that full page returns tier 1 or 2 on the first click.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 4: Full-page cost and progress (OBS-015 A)

- [ ] **Approval**: ask the user whether to show step messages in the existing status line ("cloning the page...", "inlining styles...", "painting...", "uploading...") and a warning before full page on large documents (node count threshold); record the answer before any edit.
- [ ] **system-diagnostics/assets/hud_capture.js**: report progress per step through a callback and yield to the event loop between clone, style inlining, serialize and decode so the tab stays responsive.
- [ ] **system-diagnostics/tests/**: HUD test that progress callbacks fire in order.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 5: Pill states, pick feedback, menu and alignment (OBS-015 C, D, E, G)

- [ ] **system-diagnostics/assets/hud_drawer.js**: pills show pending, uploading and error states (a failed queued shot says why); close the Attach menu after a successful capture; align the "Link" button with the Link OBS input.
- [ ] **system-diagnostics/assets/hud_attach.js**: say what was picked ("Picked: img.course-banner"), ignore a duplicate selector, warn when the picked node has many descendants.
- [ ] **system-diagnostics/tests/**: HUD tests for pill states, duplicate pick and menu close.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 6: Clone fidelity (OBS-015 F)

- [ ] **system-diagnostics/assets/hud_capture.js**: copy live form state into the clone (`select` selected option, `input` value and checked, `textarea` text) so values are not blank; check MUI outlined labels overlapping values and fix if it is a clone artifact.
- [ ] **system-diagnostics/tests/**: Chrome-gated test that a `select` set by script renders its value in the capture.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 7: Live check (manual, user present)

- [ ] **.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md**: full page first click, a cross-origin no-CORS image (tier 3 must win), pill states, pick feedback, select fidelity; tier 4 CDP with the HUD hidden only if the user allows the attach; anything not run stays UNVERIFIED.
- [ ] **OBS-005, OBS-009, OBS-015**: resolve what passed with `diagnose.py observations resolve --id <ID> --resolution "..." --commit <sha> --path .`; leave the rest open.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
