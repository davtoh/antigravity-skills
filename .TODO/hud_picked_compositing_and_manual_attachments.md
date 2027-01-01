# HUD Picked-Canvas Compositing & Manual Image/File Attachments (`OBS-169`, `OBS-179-1`)

- **Slug**: `hud_picked_compositing_and_manual_attachments`
- **Status**: `PENDING`
- **Scope**: `OBS-169`, `OBS-179-1` picked `<canvas>` compositing, manual HUD image uploads (`PNG`/`JPEG`/`WebP`/`GIF` via picker, `Ctrl+V` paste, drag-drop), generic file attachments (`.log`/`.txt`/`.json`/`.csv`)
- **Related plan**: `session10_live_recovery_synthetic_and_ip_rebind_plan`
- **Supersedes / extends**: `hud_picked_element_overlay_compositing`
- **Modularity Guardrails** (do not expand near-cap files):
  - `system-diagnostics/assets/hud_core.js` (`298L`), `system-diagnostics/assets/hud_drawer_render.js` (`299L`), `system-diagnostics/assets/hud_capture.js` (`296L`), `system-diagnostics/scripts/observation_store.py` (`345L`), `system-diagnostics/scripts/observation_routes.py` (`295L`).
  - Place new logic in dedicated modules: `system-diagnostics/assets/hud_manual_attach.js` and `system-diagnostics/scripts/observation_attachments.py`.

---

## Scenario Combinations Matrix

| Scenario | Precondition | Action | Expected Outcome |
| :--- | :--- | :--- | :--- |
| Picked transparent/positioned `<canvas>` over sibling `<img>`/`<video>` | `#interactive-canvas` stacked above `#live-stream-img` (`OBS-179-1`) | Click `Shot picked` | `capOverlayAncestor()` detects underlying intersecting media sibling and composites shared ancestor cropped to picked rect (video + overlays together); falls back cleanly to `mediaOnly()` on CORS/SVG error |
| Picked `<img>` with overlapping sibling `<canvas>` | `#live-stream-img` below BEV/HUD `<canvas>` (`OBS-169`) | Click `Shot picked` | Continues compositing overlays above `<img>`; hidden, `display: none`, `opacity: 0`, and HUD siblings remain ignored |
| Manual image via File Picker, `Ctrl+V` paste, or drag-drop | `PNG`, `JPEG`, `WebP`, or `GIF` (`<= 5 MiB` raw / `<= 8 MiB` JSON) | Attach in new composer or open/drawer card | Queues in `H.pendingShots` (new) or uploads via `POST /observations/{id}/screenshot` with `origin: "manual"` and sanitized `filename`; renders preview thumbnail and opens in lightbox viewer |
| Plain-text `Ctrl+V` paste in `<textarea>` | Clipboard contains text only (no image/file) | Press `Ctrl+V` in composer or drawer message box | Completely unaffected; normal text paste proceeds |
| Generic file attachment (`.log`, `.txt`, `.json`, `.csv`) | File `<= 5 MiB` raw / `<= 8 MiB` JSON | Attach via file picker or drag-drop | Queues or uploads via `POST /observations/{id}/attachment`, stored atomically in `.diagnostics/attachments/<OBS-id>-<n>.<ext>`, shown as downloadable/deletable chip in HUD and in `diagnose.py observations show <ID>` |
| Oversize, disallowed extension, or traversal filename | `> 5 MiB` raw / `> 8 MiB` JSON, `.exe`/`.sh`/`.html`/`.svg`, or `../../evil.log` | Attempt upload | Rejected (`413` / `415`) or filename sanitized strictly to safe basename contained inside `.diagnostics/attachments/` |
| Export/backup & restore | Observation has multi-format screenshots + generic attachments | Run `observation_backup.py` export/restore | Manifest includes all `screenshots/OBS-*` formats and `.diagnostics/attachments/OBS-*` files cleanly |

---

## Milestone 1: Bidirectional Picked `<canvas>`/Overlay Compositing (`OBS-169` / `OBS-179-1`) & Multi-Format Manual Image Attachments

**Goal**: Ensure picking a transparent/positioned `<canvas>` stacked above sibling `<img>`/`<video>` captures the composited visual region, and allow users to attach external images (`PNG`/`JPEG`/`WebP`/`GIF`) via file picker, `Ctrl+V` paste, or drag-and-drop.

- [x] **system-diagnostics/assets/hud_capture_overlays.js**: Extend `capOverlayAncestor(el, elRect)` to detect visible underlying intersecting `IMG`/`VIDEO`/`CANVAS` siblings when the picked element is a `<canvas>` or transparent/positioned overlay, so shared-ancestor compositing includes layers *below* as well as *above* the target rect.
- [x] **system-diagnostics/assets/hud_capture.js**: Wire the bidirectional ancestor compositing check into `capAttempt()` while preserving `mediaOnly()` fast-path when no intersecting siblings exist and keeping graceful fallback on CORS/SVG error (stay under `320L`).
- [x] **system-diagnostics/scripts/observation_screenshots.py**: Replace `_decode_png()` with `_decode_image()` validating magic bytes for PNG (`\x89PNG\r\n\x1a\n`), JPEG (`\xff\xd8\xff`), WebP (`RIFF....WEBP`), and GIF (`GIF87a`/`GIF89a`); accept `image`/`data_url` or legacy `png` in `_image_bytes()`; record optional `origin` (`"manual" | "capture"`) and sanitized basename `filename` in `_meta()`.
- [x] **system-diagnostics/assets/hud_manual_attach.js**: New ES5 HUD module providing hidden `<input type="file" data-a="att-file" multiple>`, clipboard `paste` handler on `H.panelEl` (skipping plain text pastes), `dragenter`/`dragover`/`drop` handlers on composer & expanded cards, image queueing into `H.pendingShots` (`origin: 'manual'`), and immediate upload when `H.editingId` or a drawer card `id` is targeted.
- [x] **system-diagnostics/scripts/observation_assets.py**: Register `"hud_manual_attach.js"` in `HUD_FILES` right after `"hud_attach.js"`.
- [x] **system-diagnostics/assets/hud_styles.js**: Add compact `Upload` button inside the composer action row alongside `Shot picked` and `Full page` (plus drag-over highlight styles).
- [x] **system-diagnostics/assets/hud_attach.js**: Add `['attach-file', 'Upload file', ...]` to `H.cardAttachMenu` and delegate `Upload` / manual-image chip labels (`origin: 'manual'`) cleanly (keep `< 290L`).
- [x] **system-diagnostics/assets/hud_shot_thumbs.js**: Expand MIME validation from `/^image\/[a-z]+$/` to `/^image\/(png|jpeg|jpg|webp|gif)$/`.
- [x] **system-diagnostics/assets/hud_shot_viewer.js**: Expand MIME validation to `/^image\/(png|jpeg|jpg|webp|gif)$/` and keep Copy Image safely scoped/hidden when format is non-PNG.
- [x] **system-diagnostics/tests/test_observation_hud_capture_overlays.py**: Add tests verifying picked `<canvas>` stacked above sibling `<img>` composites both layers, while keeping `<img>`-under-`<canvas>` compositing and hidden-sibling exclusion intact.
- [x] **system-diagnostics/tests/test_observation_manual_attachments.py**: Add tests verifying PNG/JPEG/WebP/GIF magic-byte validation, `origin: "manual"` + filename sanitization, oversized/disallowed rejection, file-picker/paste/drop JS wiring, and plain-text paste pass-through.

**Verifier (OS-agnostic)**:
- [x] POSIX: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
- [x] Windows: `frontier-architect\scripts\py.cmd -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

---

## Milestone 2: Generic File Attachments (`.log`/`.txt`/`.json`/`.csv`), Connector Template 8 MiB Cap & Backup Parity

*Deferred to Next Turn / Milestone*

**Goal**: Support attaching non-image diagnostic files (logs, text, JSON, CSV) to observations with safe allowlisted storage, connector-template `8 MiB + 1` body limit parity, backup/restore support, and CLI visibility.

- [x] **system-diagnostics/scripts/observation_attachments.py**: New stdlib module storing allowlisted generic files (`.txt`, `.log`, `.json`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`; `5 MiB` raw / `8 MiB` JSON cap) atomically under `.diagnostics/attachments/<OBS-id>-<n>.<ext>` with strict basename sanitization, path-containment check (`_inside_attachments`), `attach`, `read`, `remove`, and `attachment_route` handlers.
- [x] **system-diagnostics/scripts/observation_routes.py**: Add `POST /observations/{id_or_fingerprint}/attachment`, `GET /observations/{id_or_fingerprint}/attachment/{n}`, and `DELETE /observations/{id_or_fingerprint}/attachment/{n}` to `ROUTES`, dispatch them in `_route()`, and include `"attachments"` in `LIST_FIELDS`.
- [x] **system-diagnostics/scripts/connector_templates_obs.py**: Update `_max_body_read()` to allow `8 MiB + 1` for `POST /observations/{id}/attachment` (matching `/screenshot` and `/observations/import`).
- [x] **system-diagnostics/scripts/observation_backup.py**: Extend backup/restore regexes and manifests to include `.diagnostics/attachments/OBS-\d+-\d+\.[a-z0-9]+` alongside all `screenshots/` image formats.
- [x] **system-diagnostics/scripts/observation_cli.py**: Display stored `attachments[]` summary lines (filename, MIME/ext, bytes, path) in `diagnose.py observations show <ID>`.
- [x] **system-diagnostics/assets/hud_manual_attach.js**: Route non-image files to `POST /observations/{id}/attachment` (queuing in `H.pendingFiles` for new observations and uploading on `Log`), and render compact file chips (filename, size, download/open, delete).
- [x] **system-diagnostics/assets/hud_drawer_render.js**: Invoke `H.renderAttachments(item)` helper from `hud_manual_attach.js` inside expanded observation cards (minimal 1-2 line addition to keep `< 305L`).
- [x] **system-diagnostics/tests/test_observation_manual_attachments.py**: Add tests for generic `.log`/`.txt`/`.json`/`.csv` upload/read/delete, allowlist & `413`/`415` enforcement, path-traversal containment, `H.pendingFiles` queueing, and CLI `show` output.
- [x] **system-diagnostics/tests/test_observation_routes.py**: Verify `/attachment` route gating (loopback, token, `415`/`413`, `LIST_FIELDS`) and connector template `_max_body_read()` `8 MiB + 1` limit.
- [x] **system-diagnostics/tests/test_observation_backup.py**: Verify export/restore preserves multi-format screenshots and `.diagnostics/attachments/OBS-*` files.

**Verifier (OS-agnostic)**:
- [x] POSIX: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
- [x] Windows: `frontier-architect\scripts\py.cmd -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
