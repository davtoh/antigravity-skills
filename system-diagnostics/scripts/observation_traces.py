"""Trace attachment (`traces[]`) normalization and patch ops for observation records."""

from typing import Any

MAX_TRACES = 10
# OBS-020: per-type share of a timeline (the HUD keeps the same limits while recording). Events of other types share OTHER_LIMIT.
TYPE_LIMITS = {"click": 15, "network": 15, "console": 10, "nav": 10}
TYPE_GROUP = {"click": "click", "fetch": "network", "console": "console", "error": "console", "nav": "nav"}
OTHER_LIMIT = 10
MAX_SLOW = 15  # OBS-034: timed clicks listed per trace in `GET /observations`


def _group(ev: Any) -> str:
    return TYPE_GROUP.get(str(ev.get("type") or ""), "other") if isinstance(ev, dict) else "other"


def trim_timeline(value: Any, max_total: int = 50) -> list[Any]:
    """Cap a timeline at `max_total` events, kept in order.

    Over the cap each type keeps its newest events up to its limit, so a noisy type never pushes a click out; room left over
    goes back to the newest dropped events, and events of unknown types give way first when the cap is still exceeded. Linear time.
    A timeline already within the cap (every trace stored before OBS-020) comes back unchanged. Extra event fields pass through.
    """
    if not isinstance(value, list):
        return []
    if len(value) <= max_total:
        return list(value)
    groups = [_group(ev) for ev in value]
    keep_per = {g: TYPE_LIMITS.get(g, OTHER_LIMIT) for g in set(groups)}
    seen: dict[str, int] = {}
    keep = [False] * len(value)
    for i in range(len(value) - 1, -1, -1):  # newest first: each type keeps its newest events up to its limit
        g = groups[i]
        seen[g] = seen.get(g, 0) + 1
        keep[i] = seen[g] <= keep_per[g]
    kept = sum(keep)
    if kept > max_total:  # unknown types give way first, oldest first
        for i in [i for i, k in enumerate(keep) if k and groups[i] == "other"][: kept - max_total]:
            keep[i] = False
    elif kept < max_total:  # room left: refill with the newest dropped events
        for i in [i for i, k in enumerate(keep) if not k][-(max_total - kept):]:
            keep[i] = True
    return [ev for ev, k in zip(value, keep) if k][-max_total:]


def slow_actions(timeline: Any) -> list[dict[str, Any]]:
    """Timed clicks of a timeline (OBS-034) in order, each with its slowest step; the newest MAX_SLOW of them."""
    out: list[dict[str, Any]] = []
    for ev in timeline if isinstance(timeline, list) else []:
        perf = ev.get("perf") if isinstance(ev, dict) and ev.get("type") == "click" else None
        if not isinstance(perf, dict) or not isinstance(perf.get("ms"), (int, float)):
            continue
        texts = {k: str(v or "")[:200] for k, v in (("target", ev.get("target")), ("step", perf.get("step")), ("name", perf.get("name")))}
        out.append({**texts, "ms": perf["ms"]})
    return out[-MAX_SLOW:]


def trace_summary(trace: dict[str, Any]) -> dict[str, Any]:
    """One `traces[]` row for the list route: no events, but `slow` when the recording timed its clicks."""
    timeline = trace.get("timeline") or []
    row = {"recording_id": trace.get("recording_id"), "window": trace.get("window"), "count": len(timeline)}
    slow = slow_actions(timeline)
    return {**row, "slow": slow} if slow else row


def normalize_traces(value: Any, max_timeline: int = 50) -> list[dict[str, Any]]:
    """Validate the append-only `traces[]` attachment list (OBS-109); newest last, capped at MAX_TRACES."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("traces must be an array")
    out: list[dict[str, Any]] = []
    for raw in value:
        if not isinstance(raw, dict):
            raise ValueError("each trace must be an object")
        rid = str(raw.get("recording_id") or "").strip()
        tl = raw.get("timeline")
        win = raw.get("window")
        if not rid:
            raise ValueError("each trace needs a recording_id")
        if win is not None and not isinstance(win, dict):
            raise ValueError("trace window must be an object or null")
        out = [t for t in out if t["recording_id"] != rid]
        out.append({"recording_id": rid, "window": win, "timeline": trim_timeline(tl, max_timeline)})
    return out[-MAX_TRACES:]


def apply_trace_ops(entry: dict[str, Any], clean: dict[str, Any], max_timeline: int = 50) -> None:
    """OBS-109: server-side `add_trace` (append) / `remove_trace` (by recording_id) on `traces[]`.

    A legacy entry with only `recording_id`/`timeline` is seeded into `traces[]` first, so appending never loses it.
    """
    if "traces" in clean:
        entry["traces"] = normalize_traces(clean["traces"], max_timeline)
        sync_primary_trace(entry)
    if "add_trace" not in clean and "remove_trace" not in clean:
        return
    traces = entry.get("traces")
    if traces is None:
        legacy = entry.get("recording_id")
        traces = [{"recording_id": legacy, "window": entry.get("window"), "timeline": list(entry.get("timeline") or [])}] if legacy else []
    if "add_trace" in clean:
        traces = normalize_traces(list(traces) + [clean["add_trace"]], max_timeline)
    if "remove_trace" in clean:
        gone = str(clean["remove_trace"] or "")
        traces = [t for t in traces if t["recording_id"] != gone]
    entry["traces"] = traces
    sync_primary_trace(entry)


def sync_primary_trace(entry: dict[str, Any]) -> None:
    """Mirror the newest `traces[]` item onto legacy recording_id/window/timeline (back-compat for readers)."""
    traces = entry.get("traces") or []
    last = traces[-1] if traces else None
    entry["recording_id"] = last["recording_id"] if last else None
    entry["window"] = last["window"] if last else None
    entry["timeline"] = list(last["timeline"]) if last else []


def hydrate_traces(rec: dict[str, Any], max_timeline: int = 50) -> None:
    """Normalize `rec["traces"]`, seeding it from legacy `recording_id`/`window`/`timeline` when absent."""
    if rec.get("traces") is not None:
        rec["traces"] = normalize_traces(rec["traces"], max_timeline)
    elif rec.get("recording_id"):
        legacy = {"recording_id": rec["recording_id"], "window": rec.get("window"), "timeline": rec.get("timeline")}
        rec["traces"] = normalize_traces([legacy], max_timeline)
    else:
        rec["traces"] = []
    if rec["traces"]:
        sync_primary_trace(rec)


def _sync_traces_from_legacy(entry: dict[str, Any], clean: dict[str, Any], prev_rid: Any, max_timeline: int) -> None:
    """Keep `traces[]` in step when legacy `recording_id`/`window`/`timeline` are patched directly."""
    if not any(k in clean for k in ("recording_id", "window", "timeline")):
        return
    if any(k in clean for k in ("traces", "add_trace", "remove_trace")):
        return
    traces = list(entry.get("traces") or [])
    if traces and traces[-1]["recording_id"] == prev_rid:
        traces.pop()
    rid = entry.get("recording_id")
    if rid:
        traces = normalize_traces(
            traces + [{"recording_id": rid, "window": entry.get("window"), "timeline": entry.get("timeline")}], max_timeline
        )
    entry["traces"] = traces
