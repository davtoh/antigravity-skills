#!/usr/bin/env python3
"""Field normalization and patch helpers for observation records.

Keeps multi-element attachment (`elements[]`) and observation relation (`related_ids[]`)
validation isolated from `observation_store.py` so both modules stay well under 350 lines.
"""

import re
from typing import Any

MAX_ELEMENTS = 20
MAX_RELATED = 30
MAX_IMPORT_ITEMS = 200
MAX_TRACES = 10
OBS_ID_RE = re.compile(r"^OBS-\d+$")
TRIAGE_FIELDS = ("root_cause", "linked_plan", "resolution", "linked_commit", "proposed_guard")
PROVENANCE_FIELDS = (
    "resolved_plan", "resolved_milestone", "resolved_task", "base_commit", "confirmed_at", "confirmed_note",
    "created_source", "created_cid",
)
META_FIELDS = TRIAGE_FIELDS + PROVENANCE_FIELDS
MUTABLE_IMPORT_FIELDS = (
    "kind", "message", "page_path", "selector", "rect", "attrs", "elements",
    "related_ids", "recording_id", "window", "timeline", "traces", "status", "missed_by",
) + META_FIELDS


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
        out.append({"recording_id": rid, "window": win, "timeline": list(tl)[-max_timeline:] if isinstance(tl, list) else []})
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


def merge_dedup_record(entry: dict[str, Any], rec: dict[str, Any]) -> None:
    """On a deduplicated POST: adopt the first trace and merge `related_ids` without losing existing links."""
    if entry.get("recording_id") is None and rec.get("traces"):
        entry["traces"] = list(rec["traces"])
        sync_primary_trace(entry)
    if rec.get("related_ids"):
        entry["related_ids"] = normalize_related_ids(
            list(entry.get("related_ids") or []) + list(rec["related_ids"]), self_id=str(entry.get("id") or "")
        )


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


def _normalize_one_element(item: Any) -> dict[str, Any]:
    """Validate and normalize a single `{selector, rect, attrs}` reference."""
    if not isinstance(item, dict):
        raise ValueError("each element must be an object")
    sel = str(item.get("selector") or "").strip()
    if not sel:
        raise ValueError("each element requires a non-empty selector")
    rect = item.get("rect")
    if rect is not None and not isinstance(rect, dict):
        raise ValueError("element rect must be an object or null")
    attrs = item.get("attrs", {})
    if not isinstance(attrs, dict):
        raise ValueError("element attrs must be an object")
    return {"selector": sel, "rect": rect, "attrs": attrs}


def normalize_elements(
    elements: Any, selector: str = "", rect: Any = None, attrs: Any = None
) -> list[dict[str, Any]]:
    """Normalize `elements[]`, hydrating from legacy `selector`/`rect`/`attrs` when omitted."""
    if elements is None:
        sel = str(selector or "").strip()
        if not sel:
            return []
        r = rect if isinstance(rect, dict) else None
        a = attrs if isinstance(attrs, dict) else {}
        return [{"selector": sel, "rect": r, "attrs": a}]
    if not isinstance(elements, list):
        raise ValueError("elements must be an array")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in elements:
        el = _normalize_one_element(raw)
        if el["selector"] in seen:
            continue
        seen.add(el["selector"])
        out.append(el)
        if len(out) >= MAX_ELEMENTS:
            break
    return out


def sync_primary_element(target: dict[str, Any]) -> None:
    """Mirror `elements[0]` into legacy `selector`, `rect`, and `attrs` fields."""
    els = target.get("elements") or []
    if els:
        first = els[0]
        target["selector"] = first["selector"]
        target["rect"] = first.get("rect")
        target["attrs"] = first.get("attrs") or {}
    else:
        target["selector"] = ""
        target["rect"] = None
        target["attrs"] = {}


def normalize_related_ids(value: Any, self_id: str = "") -> list[str]:
    """Validate, uppercase, deduplicate, and self-exclude `OBS-NNN` relation IDs."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("related_ids must be an array")
    self_key = (self_id or "").strip().upper()
    out: list[str] = []
    seen: set[str] = set()
    for raw in value:
        item = str(raw or "").strip().upper()
        if not OBS_ID_RE.fullmatch(item):
            raise ValueError(f"invalid related_id {raw!r}; expected OBS-NNN")
        if (self_key and item == self_key) or item in seen:
            continue
        seen.add(item)
        out.append(item)
        if len(out) >= MAX_RELATED:
            break
    return out


def _apply_element_patch(entry: dict[str, Any], clean: dict[str, Any]) -> None:
    """Apply `elements` or legacy `selector`/`rect`/`attrs` updates with bidirectional sync."""
    if "elements" in clean:
        entry["elements"] = normalize_elements(clean["elements"])
        sync_primary_element(entry)
        return
    if not any(k in clean for k in ("selector", "rect", "attrs")):
        return
    if "selector" in clean:
        entry["selector"] = str(clean["selector"] or "")
    if "rect" in clean:
        if clean["rect"] is not None and not isinstance(clean["rect"], dict):
            raise ValueError("rect must be an object or null")
        entry["rect"] = clean["rect"]
    if "attrs" in clean:
        if not isinstance(clean["attrs"], dict):
            raise ValueError("attrs must be an object")
        entry["attrs"] = clean["attrs"]
    sel = str(entry.get("selector") or "").strip()
    if not sel and "selector" in clean:
        entry["elements"] = []
        sync_primary_element(entry)
    elif sel:
        first = {"selector": sel, "rect": entry.get("rect"), "attrs": entry.get("attrs") or {}}
        tail = [e for e in (entry.get("elements") or []) if isinstance(e, dict) and e.get("selector") != sel]
        entry["elements"] = ([first] + tail)[:MAX_ELEMENTS]


def apply_patch_fields(
    entry: dict[str, Any],
    clean: dict[str, Any],
    kinds: tuple[str, ...],
    max_message: int,
    max_timeline: int,
) -> None:
    """Apply validated editable fields onto an existing catalog observation entry."""
    if "kind" in clean:
        if clean["kind"] not in kinds:
            raise ValueError(f"invalid kind {clean['kind']!r}; expected one of {', '.join(kinds)}")
        entry["kind"] = clean["kind"]
    if "message" in clean:
        entry["message"] = str(clean["message"] or "")[:max_message]
    if "page_path" in clean:
        entry["page_path"] = str(clean["page_path"] or "")
    _apply_element_patch(entry, clean)
    prev_rid = entry.get("recording_id")
    if "related_ids" in clean:
        entry["related_ids"] = normalize_related_ids(clean["related_ids"], self_id=str(entry.get("id") or ""))
    if "recording_id" in clean:
        entry["recording_id"] = str(clean["recording_id"]) if clean["recording_id"] else None
    if "window" in clean:
        if clean["window"] is not None and not isinstance(clean["window"], dict):
            raise ValueError("window must be an object or null")
        entry["window"] = clean["window"]
    if "timeline" in clean:
        if not isinstance(clean["timeline"], list):
            raise ValueError("timeline must be an array")
        entry["timeline"] = list(clean["timeline"])[-max_timeline:]
    _sync_traces_from_legacy(entry, clean, prev_rid, max_timeline)
    apply_trace_ops(entry, clean, max_timeline)
    for field in PROVENANCE_FIELDS:
        if field in clean:
            entry[field] = str(clean[field] or "")


def validate_import_payload(payload: Any) -> list[dict[str, Any]]:
    """Validate an observation import bundle and return its object items."""
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise ValueError("import payload must be an object with an 'observations' array")
    items = payload["observations"]
    if len(items) > MAX_IMPORT_ITEMS:
        raise ValueError(f"import exceeds {MAX_IMPORT_ITEMS} observations")
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"observation at index {idx} must be an object")
    return items


def apply_import_metadata(
    entry: dict[str, Any], raw: dict[str, Any], valid_statuses: tuple[str, ...], parse_missed: Any
) -> None:
    """Copy validated optional lifecycle and triage metadata onto an import candidate."""
    if "status" in raw and raw["status"] is not None:
        if raw["status"] not in valid_statuses:
            raise ValueError(f"invalid status {raw['status']!r}")
        entry["status"] = raw["status"]
    for key in ("first_seen", "last_seen"):
        if isinstance(raw.get(key), str) and raw[key].strip():
            entry[key] = raw[key].strip()
    if "occurrence_count" in raw and raw["occurrence_count"] is not None:
        if isinstance(raw["occurrence_count"], bool):
            raise ValueError("occurrence_count must be an integer")
        try:
            entry["occurrence_count"] = max(1, int(raw["occurrence_count"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("occurrence_count must be an integer") from exc
    for field in META_FIELDS + ("source_url",):
        if isinstance(raw.get(field), str) and raw[field]:
            entry[field] = raw[field]
    if "missed_by" in raw and raw["missed_by"] is not None:
        entry["missed_by"] = parse_missed(raw["missed_by"])


def merge_imported_entry(existing: dict[str, Any], candidate: dict[str, Any], now: str) -> bool:
    """Update *existing* in place from *candidate*; return False if nothing changed."""
    if all(existing.get(k) == candidate.get(k) for k in MUTABLE_IMPORT_FIELDS):
        return False
    old_status = str(existing.get("status") or "open")
    for field in MUTABLE_IMPORT_FIELDS:
        existing[field] = candidate[field]
    existing["fingerprint"] = candidate["fingerprint"]
    existing["last_seen"] = now
    existing["occurrence_count"] = max(
        int(existing.get("occurrence_count") or 1), int(candidate.get("occurrence_count") or 1)
    )
    existing.setdefault("history", []).append({"ts": now, "from": old_status, "to": existing["status"], "note": "imported"})
    return True


def apply_import_candidates(
    entries: list[dict[str, Any]], candidates: list[dict[str, Any]], next_id: Any, now: str
) -> tuple[int, int, int]:
    """Match and merge or append import candidates; return (imported, updated, skipped)."""
    imported = updated = skipped = 0
    claimed: set[int] = set()
    for cand in candidates:
        idx = next((i for i, e in enumerate(entries) if e.get("fingerprint") == cand["fingerprint"] and i not in claimed), None)
        if idx is None and OBS_ID_RE.fullmatch(cand["id"]):
            idx = next((i for i, e in enumerate(entries) if e.get("id", "").upper() == cand["id"] and i not in claimed), None)
        if idx is not None:
            claimed.add(idx)
            if merge_imported_entry(entries[idx], cand, now):
                updated += 1
            else:
                skipped += 1
        else:
            cand["id"] = next_id(entries)
            entries.append(cand)
            imported += 1
    return imported, updated, skipped
