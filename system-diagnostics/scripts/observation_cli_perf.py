#!/usr/bin/env python3
"""`observations attach-perf --id <OBS-ID>` handler (hooked into `observation_cli`)."""

import json
from pathlib import Path
import sys
from typing import Any

import observation_link
import observation_perf
import observation_store as store

ACTIONS = ["attach-perf"]


def add_flags(p: Any) -> None:
    p.add_argument("--perf-json", dest="perf_json", default=None, help="attach-perf: inline JSON perf_snapshot object")
    p.add_argument("--perf-file", dest="perf_file", default=None, help="attach-perf: path to JSON perf_snapshot file ('-' for stdin)")


def _err(msg: str, code: int) -> int:
    print(f"[diagnose observations attach-perf] Error: {msg}", flush=True)
    return code


def _load_payload(args: Any) -> dict[str, Any]:
    raw_json = getattr(args, "perf_json", None)
    perf_file = getattr(args, "perf_file", None)
    if bool(raw_json) == bool(perf_file):
        raise ValueError("specify exactly one of --perf-json or --perf-file")
    if perf_file:
        text = sys.stdin.read() if perf_file == "-" else Path(perf_file).read_text(encoding="utf-8")
    else:
        text = str(raw_json)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("perf_snapshot JSON must be an object")
    return data


def _attach_perf(ws: Path, a: Any) -> int:
    ids = list(a.obs_id or []) + list(getattr(a, "obs_ids", None) or [])
    if len(ids) != 1:
        return _err("give exactly one OBS-NNN id", 2)
    try:
        payload = _load_payload(a)
        entry = store.patch_observation(ws, ids[0], {"perf_snapshot": payload})
    except KeyError:
        return _err(observation_link.not_found(ws, ids[0]), 1)
    except (OSError, ValueError) as exc:
        return _err(str(exc), 2)
    summary = observation_perf.format_perf_summary(entry.get("perf_snapshot"))
    if a.json:
        print(json.dumps({"id": entry["id"], "perf_snapshot": entry.get("perf_snapshot")}, separators=(",", ":")))
    else:
        print(f"Attached perf_snapshot to {entry['id']}: {summary}")
    return 0


HANDLERS = {"attach-perf": _attach_perf}
