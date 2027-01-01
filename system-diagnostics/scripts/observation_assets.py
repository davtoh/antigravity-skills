"""Bundles the DevTools observation HUD (assets/hud_*.js) into one script.

The asset files are plain ES5 fragments concatenated in a fixed order inside a wrapper that
enforces the gate: unless ``window.__FRONTIER_DEBUG__ === true`` the bundle returns immediately and
touches nothing (no listeners, DOM or timers). Python standard library only.

Wire notes the HUD relies on: observations carry an append-only ``traces[]`` (max 10; PATCH accepts
``add_trace`` / ``remove_trace`` by ``recording_id``, and the newest trace mirrors the legacy
``recording_id``/``window``/``timeline``); ``GET /observations`` accepts ``sort=recent|id_asc|id_desc``.
"""

from pathlib import Path

HUD_FILES = (
    "hud_core.js",
    "hud_session_state.js",  # OBS-010: versioned sessionStorage envelope for MPA reload persistence
    "hud_styles.js",
    "hud_picker.js",
    "hud_recorder.js",
    "hud_record_opts.js",  # OBS-020: Record ▾ options; wraps H.record/H.stop/H.buildPanel
    "hud_record_parts.js",  # OBS-052: a full recording continues in parts of 50 events, then stops; wraps H.record
    "hud_record_perf.js",  # OBS-034: click timing (slowest step per click); wraps H.record/H.stop/H.pushTimeline
    "hud_drawer_render.js",
    "hud_followup.js",
    "hud_transfer.js",
    "hud_capture_xml.js",
    "hud_capture_forms.js",
    "hud_capture_diff.js",
    "hud_capture_look.js",
    "hud_capture_pseudo.js",  # OBS-045: ::before and ::after, painted from their computed styles
    "hud_capture_steps.js",
    "hud_capture_pick.js",  # OBS-032: which picks Capture picked shoots (skips those that already have a shot)
    "hud_capture_overlays.js",  # OBS-169: composite overlapping sibling/positioned overlays on picked captures
    "hud_capture.js",
    "hud_shot_thumbs.js",  # OBS-037: previews of stored shots after a reload; wraps drawerUi.renderShots and H.deleteShot
    "hud_attach.js",
    "hud_manual_attach.js",  # OBS-179-1: manual image upload via picker, Ctrl+V paste, and drag-and-drop
    "hud_links.js",
    "hud_parking.js",
    "hud_trace_save.js",  # OBS-052: one request per trace; wraps Log after parking, so a refused trace is shown and not the parked card
    "hud_shot_stage.js",  # OBS-031 Delete on Save: wraps the dialog Save after parking, so its failure note is shown last
    "hud_shot_viewer.js",  # OBS-049: a click on a shot opens it large; wraps H.buildPanel, H.deleteShot and H.deleteObservation
    "hud_transfer_panel.js",  # OBS-057: what to export, and a preview before an import; wraps H.deleteObservation
    "hud_drawer_actions.js",
    "hud_requests.js",  # agent-requested captures (OBS-017): wraps H.buildPanel, polls /capture-requests
    "hud_perf.js",  # opt-in Perf Monitor (OBS-166): zero overhead while disabled
    "hud_projects.js",  # OBS-055, OBS-056: project, page and text filters that the store applies
    "hud_drawer.js",  # last: installs the HUD, so everything above must already be defined
)
ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"

_HEAD = (
    "(function (win) {\n'use strict';\n"
    "if (win.__FRONTIER_DEBUG__ !== true || win.__FRONTIER_HUD__) { return; }\n"
    "var H = {};\n"
)
_TAIL = "\n})(window);\n"


def hud_bundle(assets_dir: Path | None = None) -> str:
    """Return the gated HUD script (LF newlines, UTF-8)."""
    base = Path(assets_dir) if assets_dir else ASSETS_DIR
    parts = [(base / name).read_text(encoding="utf-8").replace("\r\n", "\n") for name in HUD_FILES]
    return _HEAD + "\n".join(parts) + _TAIL
