#!/usr/bin/env python3
"""`observations capture <ID>` handler (tier 4 CDP screenshot, hooked into observation_cli)."""

import json
from pathlib import Path
from typing import Any

import observation_cdp_capture as cdp_capture

ACTIONS = ["capture"]


def add_flags(p: Any) -> None:
    p.add_argument("--debug-port", dest="debug_port", type=int, default=None, help="capture: browser remote-debugging port (default: DevToolsActivePort)")


def _capture(ws: Path, a: Any) -> int:
    ids = list(a.obs_id or []) + list(a.obs_ids or [])
    if len(ids) != 1:
        print("[diagnose observations capture] Error: give exactly one OBS-NNN id", flush=True)
        return 2
    try:
        shot = cdp_capture.capture_observation(ws, ids[0], a.url, a.debug_port, full=bool(getattr(a, "full", False)))
    except cdp_capture.CaptureError as exc:
        print(f"[diagnose observations capture] Error: {exc}", flush=True)
        return 1
    if a.json:
        print(json.dumps(shot, indent=2))
    else:
        print(f"captured {ids[0]} tier=4 size={shot.get('size')} -> {shot.get('path')}")
    return 0


HANDLERS = {"capture": _capture}
