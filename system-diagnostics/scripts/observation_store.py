#!/usr/bin/env python3
"""Observation store for the Universal Debug Observation Connector (system-diagnostics).

Raw records are appended to `<workspace>/.diagnostics/observations.jsonl`; an aggregated,
deduplicated catalog lives in `<workspace>/.diagnostics/observation_catalog.json`.
Zero third-party dependencies: strictly the Python standard library.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

try:
    import defect_catalog
    import observation_fields
    import observation_identity
    import observation_import_apply
    import observation_queries
    import observation_revisions
    import observation_site
except ImportError:  # pragma: no cover - package-style import
    import importlib

    defect_catalog = importlib.import_module(".defect_catalog", __package__)
    observation_fields = importlib.import_module(".observation_fields", __package__)
    observation_identity = importlib.import_module(".observation_identity", __package__)
    observation_import_apply = importlib.import_module(".observation_import_apply", __package__)
    observation_queries = importlib.import_module(".observation_queries", __package__)
    observation_revisions = importlib.import_module(".observation_revisions", __package__)
    observation_site = importlib.import_module(".observation_site", __package__)

SCHEMA_VERSION = "1.0"
ACTIVE_STATUSES = ("open", "triaged", "in_progress")
CLOSED_STATUSES = ("resolved", "confirmed", "dismissed")
KINDS = ("element", "error", "network", "note", "idea")
MISSED_BY = ("tests", "surface", "scan", "audit", "ui", "probes", "trace", "other")
MAX_RECORD_BYTES = observation_fields.MAX_RECORD_BYTES
MAX_MESSAGE = 4000  # OBS-101: raised from 500; a 4000-char message stays far under MAX_RECORD_BYTES
MAX_TIMELINE = 50
MAX_ELEMENTS = observation_fields.MAX_ELEMENTS
MAX_RELATED = observation_fields.MAX_RELATED
ROTATE_BYTES = 5 * 1024 * 1024
FORBIDDEN_KEYS = ("value", "password", "authorization", "cookie")
TRANSITIONS = {
    "open": ("triaged", "in_progress", "resolved", "dismissed"),
    "triaged": ("in_progress", "resolved", "dismissed"),
    "in_progress": ("resolved", "dismissed", "triaged"),
    "resolved": ("confirmed", "open"),
    "confirmed": ("open",),
    "dismissed": ("open",),
}
RAW_NAME = "observations.jsonl"
BACKUP_NAME = "observations.1.jsonl"
CATALOG_NAME = "observation_catalog.json"
_META_FIELDS = observation_fields.META_FIELDS


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_message(msg: str) -> str:
    """Lowercase, strip hex pointers and 5+ digit runs, collapse whitespace."""
    text = re.sub(r"0x[0-9a-f]+", "", (msg or "").lower())
    text = re.sub(r"\d{5,}", "", text)
    return " ".join(text.split())


def make_fingerprint(kind: str, page_path: str, target: str, message: str) -> str:
    """Return `OBS-<KIND>-<6HEX>` per the parent Data Contract."""
    basis = f"{kind}|{page_path or ''}|{target or ''}|{normalize_message(message)}"
    digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:6]
    return f"OBS-{kind.upper()[:7]}-{digest}"


def _strip_forbidden(node: Any) -> Any:
    return observation_queries.strip_forbidden(node, FORBIDDEN_KEYS)


def sanitize_record(raw: dict[str, Any], limit: int = MAX_RECORD_BYTES) -> dict[str, Any]:
    """Validate and clean a raw record of at most *limit* bytes; raise ValueError when it must be rejected."""
    if not isinstance(raw, dict):
        raise ValueError("record must be a JSON object")
    if raw.get("kind") not in KINDS:
        raise ValueError(f"invalid kind {raw.get('kind')!r}; expected one of {', '.join(KINDS)}")
    if len(json.dumps(raw, ensure_ascii=False).encode("utf-8")) > limit:
        raise ValueError(f"record exceeds {limit} bytes")
    rec = _strip_forbidden(raw)
    rec["message"] = str(rec.get("message") or "")[:MAX_MESSAGE]
    timeline = rec.get("timeline")
    rec["timeline"] = observation_fields.trim_timeline(timeline, MAX_TIMELINE)
    has_el = "elements" in rec
    rec["elements"] = observation_fields.normalize_elements(
        rec.get("elements") if has_el else None,
        str(rec.get("selector") or ""),
        rec.get("rect"),
        rec.get("attrs"),
    )
    if has_el or rec["elements"]:
        observation_fields.sync_primary_element(rec)
    rec["related_ids"] = observation_fields.normalize_related_ids(rec.get("related_ids"))
    observation_fields.hydrate_record_extras(rec, MAX_TIMELINE)
    rec.setdefault("schema", 1)
    rec.setdefault("ts", _now())
    return rec


def _diag(workspace: Path) -> Path:
    return defect_catalog.ensure_diagnostics_dir(Path(workspace))


def append_raw(workspace: Path, record: dict[str, Any]) -> None:
    """Append one JSON line, rotating to a single backup at ROTATE_BYTES."""
    path = _diag(workspace) / RAW_NAME
    if path.exists() and path.stat().st_size >= ROTATE_BYTES:
        os.replace(path, path.with_name(BACKUP_NAME))
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with open(path, "a", encoding="utf-8") as f:
        f.write(line)


def iter_raw(workspace: Path) -> tuple[list[dict[str, Any]], int]:
    """Return (records, corrupt_line_count) from the raw log; never raises on bad lines."""
    path = _diag(workspace) / RAW_NAME
    records: list[dict[str, Any]] = []
    corrupt = 0
    if not path.exists():
        return records, corrupt
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                corrupt += 1
                continue
            if isinstance(obj, dict):
                records.append(obj)
            else:
                corrupt += 1
    return records, corrupt


def summarize(catalog: dict[str, Any]) -> dict[str, int]:
    return observation_queries.summarize_entries(catalog, ACTIVE_STATUSES + CLOSED_STATUSES)


def load_catalog(workspace: Path) -> dict[str, Any]:
    """The catalog, or a new one when there is no file. Raises DamagedCatalog (a ValueError) for one that cannot be used."""
    found = observation_queries.read_catalog(_diag(workspace) / CATALOG_NAME)
    if found is not None:
        return found
    return {"schema_version": SCHEMA_VERSION, "workspace": Path(workspace).resolve().as_posix(),
            "updated_at": _now(), "summary": summarize({}), "observations": []}


def save_catalog(workspace: Path, catalog: dict[str, Any]) -> None:
    """Atomically persist the catalog (write .tmp, then os.replace)."""
    path = _diag(workspace) / CATALOG_NAME
    catalog["updated_at"] = _now()
    catalog["summary"] = summarize(catalog)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _new_entry(rec: dict[str, Any], fp: str, entry_id: str) -> dict[str, Any]:
    return observation_revisions.begin({
        "id": entry_id, "uid": observation_identity.new_uid(), "fingerprint": fp, "kind": rec["kind"], "status": "open",
        "first_seen": rec["ts"], "last_seen": rec["ts"], "updated_at": rec["ts"], "occurrence_count": 1,
        "site": rec.get("site", ""), "page_path": rec.get("page_path", ""), "selector": rec.get("selector", ""),
        "rect": rec.get("rect"), "attrs": rec.get("attrs", {}),
        "elements": rec.get("elements", []), "related_ids": rec.get("related_ids", []),
        "message": rec["message"],
        "recording_id": rec.get("recording_id"), "window": rec.get("window"),
        "traces": rec.get("traces", []), "timeline": rec["timeline"], "correlated_traces": [], "root_cause": "", "missed_by": [],
        "proposed_guard": "", "resolution": "", "linked_plan": "", "linked_commit": "",
        **{k: str(rec.get(k) or "") for k in observation_fields.PROVENANCE_FIELDS},
        "source_url": rec.get("source_url", ""), "history": [], **({"perf_snapshot": rec["perf_snapshot"]} if rec.get("perf_snapshot") else {}),
    })


def _target(rec: dict[str, Any]) -> str:
    if rec.get("selector"):
        return rec["selector"]
    if rec["kind"] == "network":
        return rec.get("url_path") or rec.get("url") or ""
    return ""


def add_observation(workspace: Path, raw: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Sanitize, append and upsert. Returns (entry, deduplicated)."""
    rec = sanitize_record(raw)
    fp = make_fingerprint(rec["kind"], rec.get("page_path", ""), _target(rec), rec["message"])
    catalog = load_catalog(workspace)  # first: a damaged catalog refuses the note before anything is written
    append_raw(workspace, rec)
    entries = catalog["observations"]
    idx = observation_site.match(entries, fp, rec)
    dedup = idx is not None
    if idx is None:
        entry = _new_entry(rec, fp, _allocate_id(catalog))
        entries.append(entry)
    else:
        entry = entries[idx]
        entry["occurrence_count"] = entry.get("occurrence_count", 1) + 1
        entry["last_seen"] = rec["ts"]
        observation_fields.merge_dedup_record(entry, rec)
        if entry["status"] in ("resolved", "confirmed"):
            entry["history"].append({"ts": rec["ts"], "from": entry["status"], "to": "open", "note": "recurrence"})
            entry["status"] = "open"
    save_catalog(workspace, catalog)
    return entry, dedup


def get_observation(workspace: Path, id_or_fp: str) -> dict[str, Any] | None:
    return _find(load_catalog(workspace), id_or_fp)


def _parse_missed_by(value: Any) -> list[str]:
    return observation_queries.parse_missed_by(value, MISSED_BY)


def update_status(workspace: Path, id_or_fp: str, new_status: str, note: str = "", **meta: Any) -> dict[str, Any]:
    """Apply a lifecycle transition. Raises ValueError (illegal/unknown) or KeyError (not found)."""
    if new_status not in TRANSITIONS:
        raise ValueError(f"unknown status {new_status!r}")
    missed = _parse_missed_by(meta["missed_by"]) if meta.get("missed_by") else None
    catalog = load_catalog(workspace)
    entry = _find(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    old = entry["status"]
    if new_status != old and new_status not in TRANSITIONS[old]:
        raise ValueError(f"illegal transition {old} -> {new_status}")
    for field in _META_FIELDS:
        if meta.get(field):
            entry[field] = meta[field]
    if missed is not None:
        entry["missed_by"] = missed
    now = _now()
    if new_status == "confirmed" and not meta.get("confirmed_at"):
        entry["confirmed_at"] = now
    entry["status"] = new_status
    entry["history"].append({"ts": now, "from": old, "to": new_status, "note": note})
    save_catalog(workspace, catalog)
    return entry


_find = observation_queries.find_entry
_allocate_id = observation_queries.allocate_id


def list_observations(
    workspace: Path, status: str = "active", limit: int = 20, kind: str | None = None, sort: str = "recent",
) -> list[dict[str, Any]]:
    """Listing sorted by `recent` (default), `id_desc`, or `id_asc`; `status` is active, all, or one status."""
    return observation_queries.filter_and_sort(
        load_catalog(workspace)["observations"],
        active_statuses=ACTIVE_STATUSES, status=status, limit=limit, kind=kind, sort=sort,
    )


def patch_observation(workspace: Path, id_or_fp: str, updates: dict[str, Any]) -> dict[str, Any]:
    """Edit fields, attach element/trace data, or update status on an existing observation."""
    if not isinstance(updates, dict):
        raise ValueError("patch payload must be a JSON object")
    if len(json.dumps(updates, ensure_ascii=False).encode("utf-8")) > MAX_RECORD_BYTES:
        raise ValueError(f"patch exceeds {MAX_RECORD_BYTES} bytes")
    clean = _strip_forbidden(updates)
    catalog = load_catalog(workspace)
    entry = _find(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    old_status, before = entry["status"], observation_revisions.snapshot(entry)
    before_msg = str(entry.get("message") or "")
    undone = False
    if "status" in clean and clean["status"] != old_status:
        new_status = clean["status"]
        if new_status not in TRANSITIONS:
            raise ValueError(f"unknown status {new_status!r}")
        if new_status not in TRANSITIONS[old_status]:
            if observation_fields.can_undo_transition(entry, old_status, new_status, clean):
                undone = True
            else:
                raise ValueError(f"illegal transition {old_status} -> {new_status}")
        entry["status"] = new_status
    elif "undo_reopen" in clean:
        observation_fields.can_undo_transition(entry, old_status, old_status, clean)
    observation_fields.apply_patch_fields(entry, clean, KINDS, MAX_MESSAGE, MAX_TIMELINE)
    now = _now()
    observation_fields.apply_followup_patch(entry, clean, old_status, before_msg, MAX_MESSAGE, now)
    observation_revisions.note_edit(entry, before)
    entry["fingerprint"] = make_fingerprint(entry["kind"], entry.get("page_path", ""), _target(entry), entry["message"])
    if entry["status"] == "confirmed" and old_status != "confirmed" and not clean.get("confirmed_at"):
        entry["confirmed_at"] = now
    entry["updated_at"] = now
    note = "undo_reopen" if undone else ("followup" if ("followup" in clean or "add_followup" in clean) else "edited")
    entry.setdefault("history", []).append({"ts": now, "from": old_status, "to": entry["status"], "note": note})
    save_catalog(workspace, catalog)
    return entry


def delete_observation(workspace: Path, id_or_fp: str) -> dict[str, Any]:
    """Remove an observation from the catalog by id or fingerprint."""
    catalog = load_catalog(workspace)
    entry = _find(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    observation_queries.note_highest_id(catalog)
    catalog["observations"] = [e for e in catalog["observations"] if e is not entry]
    save_catalog(workspace, catalog)
    return entry


def export_observations(workspace: Path, status: str = "all", kind: str | None = None, include_site: bool = False, chosen: Any = None) -> dict[str, Any]:
    """A deep-redacted bundle of all entries or the *chosen* IDs; `site` and `project` can identify a client, so only when asked."""
    found = [e for e in list_observations(workspace, status=status, limit=0, kind=kind) if chosen is None or e["id"] in chosen]
    clean = [_strip_forbidden({k: v for k, v in e.items() if include_site or k not in ("site", "project")}) for e in found]
    return {"schema": 1, "schema_version": SCHEMA_VERSION, "exported_at": _now(), "count": len(clean), "observations": clean}


def _import_candidate(raw: dict[str, Any]) -> dict[str, Any]:
    rec = sanitize_record(raw, observation_fields.MAX_ENTRY_BYTES)
    fp = make_fingerprint(rec["kind"], rec.get("page_path", ""), _target(rec), rec["message"])
    cand = _new_entry(rec, fp, str(raw.get("id") or "").strip().upper())
    cand.update(uid=observation_identity.clean_uid(raw.get("uid")), project=raw.get("project"))
    observation_revisions.record(cand, observation_revisions.revisions(raw), observation_revisions.standing(raw))
    observation_fields.apply_import_metadata(cand, raw, ACTIVE_STATUSES + CLOSED_STATUSES, _parse_missed_by)
    return cand


def import_observations(workspace: Path, payload: Any, only: Any = (), dry_run: bool = False) -> dict[str, Any]:
    """Validate and merge an exported bundle; *only* names the projects to take, *dry_run* counts without saving."""
    candidates = [_import_candidate(item) for item in observation_fields.validate_import_payload(payload)]
    catalog = load_catalog(workspace)
    answer, changed = observation_import_apply.run(workspace, catalog, candidates, _now(), only)
    if changed and not dry_run:
        save_catalog(workspace, catalog)
    return answer
