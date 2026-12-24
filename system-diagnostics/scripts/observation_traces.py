"""Trace attachment (`traces[]`) normalization and patch ops for observation records."""

import re
from typing import Any

MAX_TRACES = 10
MAX_PARTS = 5  # OBS-052: a full recording continues in a new trace; each part counts toward MAX_TRACES
_GROUP_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
# OBS-020: per-type share of a timeline over the cap (the HUD never sends one, it continues in parts). Events of other types share OTHER_LIMIT.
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
    row.update({k: trace[k] for k in ("group", "part") if k in trace})
    slow = slow_actions(timeline)
    return {**row, "slow": slow} if slow else row


def _part_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """`group` and `part` of a recording in parts (OBS-052); empty for an ordinary trace."""
    group, part = raw.get("group"), raw.get("part")
    if group is None and part is None:
        return {}
    if not isinstance(group, str) or not _GROUP_RE.fullmatch(group):
        raise ValueError("trace group must be 1 to 64 letters, digits, '-', '_' or '.', and comes with part")
    if type(part) is not int or not 1 <= part <= MAX_PARTS:
        raise ValueError(f"trace part must be a number from 1 to {MAX_PARTS}, and comes with group")
    return {"group": group, "part": part}


def recording_parts(entry: dict[str, Any]) -> list[dict[str, Any]]:
    """The traces of the newest recording in part order: one, or every part of it."""
    traces = entry.get("traces") or []
    group = traces[-1].get("group") if traces else None
    return sorted((t for t in traces if t.get("group") == group), key=lambda t: t["part"]) if group else traces[-1:]


def recordings_line(entry: dict[str, Any]) -> str:
    """Every recording of an entry with its size, or '' when it has at most one trace."""
    traces = entry.get("traces") or []
    found: dict[str, list[int]] = {}
    for t in traces:
        found.setdefault(t.get("group") or t["recording_id"], []).append(len(t.get("timeline") or []))
    names = [f"{name} ({sum(sizes)} event{'' if sum(sizes) == 1 else 's'}{f' in {len(sizes)} parts' if len(sizes) > 1 else ''})"
             for name, sizes in found.items()]
    return ", ".join(names) if len(traces) > 1 else ""


def normalize_traces(value: Any, max_timeline: int = 50) -> list[dict[str, Any]]:
    """Validate the `traces[]` attachment list (OBS-109), newest last. More than MAX_TRACES is refused, never cut (OBS-052)."""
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
        out.append({"recording_id": rid, "window": win, "timeline": trim_timeline(tl, max_timeline), **_part_fields(raw)})
    if len(out) > MAX_TRACES:
        raise ValueError(f"an observation holds at most {MAX_TRACES} traces: remove one first, or log a new observation and link it")
    return out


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
    if "remove_trace" in clean:  # first, so that one patch can make room and add
        gone = str(clean["remove_trace"] or "")
        traces = [t for t in traces if t["recording_id"] != gone]
    if "add_trace" in clean:
        traces = normalize_traces(list(traces) + [clean["add_trace"]], max_timeline)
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
