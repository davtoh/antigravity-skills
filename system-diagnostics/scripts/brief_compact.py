#!/usr/bin/env python3
"""`diagnose.py brief --compact`: <= 1.5 KB session-start digest."""

import subprocess
import sys
from pathlib import Path
from typing import Any

import brief_sections as sec
import run_state

MAX_BYTES = 1500


def _last_ci(ws: Path) -> str:
    for r in run_state.list_runs(ws):  # newest first
        if r.get("command") == "ci":
            return f"ci: {r.get('status', '?')} (exit {r.get('exit_code', '?')})"
    return "ci: no recorded run"


def _drift(ws: Path) -> str:
    engine = next((c for c in sec._plan_engine_candidates() if c.is_file()), None)
    if engine is None or not (ws / ".TODO").is_dir():
        return "drift: UNAVAILABLE"
    try:
        import json
        out = subprocess.run([sys.executable, str(engine), "plan-status", "--json", "--root", str(ws)], cwd=str(ws), capture_output=True, text=True, timeout=30).stdout
        return f"drift: {json.loads(out).get('drifted', 0)} plan(s)"
    except Exception:
        return "drift: UNAVAILABLE"


def _safe(fn: Any, ws: Path) -> list[str]:
    try:
        return list(fn(ws, {})["lines"])
    except Exception as exc:
        return [f"UNAVAILABLE ({exc or type(exc).__name__})"]


def _obs_summary(lines: list[str]) -> str:
    """The store when it is linked, then the counts, "No active", or why the store could not be read."""
    heads = ("linked store:", "No active", "UNAVAILABLE")
    return " / ".join(ln.strip() for ln in lines if ln.startswith(heads) or ln.strip().endswith("):"))


def build(ws: Path) -> str:
    plan = [ln for ln in _safe(sec.plans, ws) if ln.startswith(("Slug:", "Progress:"))] or ["no active plan"]
    git = _safe(sec.git, ws)
    obs = _obs_summary(_safe(sec.observations, ws))
    lines = ["plan: " + " | ".join(plan), _drift(ws), "git: " + "; ".join(git[-1:] + git[:1]), "obs: " + obs, _last_ci(ws)]
    text = "\n".join(lines)
    return text if len(text.encode()) <= MAX_BYTES else text.encode()[:MAX_BYTES - 3].decode(errors="ignore") + "..."
