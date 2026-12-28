#!/usr/bin/env python3
"""Query, filtering, sorting, and lookup helpers for the observation catalog.

Extracted from `observation_store.py` to keep both modules cleanly under the
350-line modularity budget with zero third-party dependencies.
"""

import json
from pathlib import Path
import re
from typing import Any

_OBS_NUM_RE = re.compile(r"OBS-(\d+)")


def strip_forbidden(node: Any, forbidden_keys: tuple[str, ...]) -> Any:
    """Recursively remove forbidden sensitive keys from dicts/lists."""
    if isinstance(node, dict):
        return {
            k: strip_forbidden(v, forbidden_keys)
            for k, v in node.items()
            if str(k).lower() not in forbidden_keys
        }
    if isinstance(node, list):
        return [strip_forbidden(v, forbidden_keys) for v in node]
    return node


def summarize_entries(catalog: dict[str, Any], statuses: tuple[str, ...]) -> dict[str, int]:
    """Compute total and per-status observation counts for a catalog."""
    entries = catalog.get("observations", [])
    out = {"total": len(entries)}
    out.update({s: sum(1 for e in entries if e.get("status") == s) for s in statuses})
    return out


def id_num(entry: dict[str, Any]) -> int:
    """Return numeric suffix of an `OBS-NNN` entry ID, or 0 if non-numeric."""
    m = _OBS_NUM_RE.fullmatch(str(entry.get("id") or ""))
    return int(m.group(1)) if m else 0


def note_highest_id(catalog: dict[str, Any]) -> int:
    """Raise `highest_id` to the newest ID present; call before removing an entry so its ID is never reused."""
    seen = catalog.get("highest_id")
    highest = max([seen if isinstance(seen, int) else 0, *map(id_num, catalog["observations"])])
    catalog["highest_id"] = highest
    return highest


def allocate_id(catalog: dict[str, Any]) -> str:
    """Return a never-used `OBS-NNN` and record it in the catalog."""
    catalog["highest_id"] = note_highest_id(catalog) + 1
    return f"OBS-{catalog['highest_id']:03d}"


class AmbiguousKey(ValueError):
    """A fingerprint that names more than one observation (the same finding on two sites)."""


class DamagedCatalog(ValueError):
    """The catalog file exists but cannot be used. Never treat it as empty: the next save would replace it."""


def read_catalog(path: Path) -> dict[str, Any] | None:
    """The catalog in *path*, None when there is no file. Raises DamagedCatalog; the message has no folder names."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError as exc:
        why = str(exc)
    else:
        found = data.get("observations") if isinstance(data, dict) else None
        if isinstance(found, list) and all(isinstance(e, dict) for e in found):
            return data
        why = "observations is not a list of objects"
    raise DamagedCatalog(f".diagnostics/{path.name} is damaged ({why}); it was left as it is. Restore a backup, or move the file away to start a new store")


def find_entry(catalog: dict[str, Any], id_or_fp: str) -> dict[str, Any] | None:
    """Find a catalog observation by case-insensitive ID or fingerprint; AmbiguousKey when a fingerprint is shared."""
    key = (id_or_fp or "").strip().upper()
    by_id = next((e for e in catalog["observations"] if e["id"].upper() == key), None)
    if by_id is not None:
        return by_id
    found = [e for e in catalog["observations"] if e["fingerprint"].upper() == key]
    if len(found) > 1:
        raise AmbiguousKey(f"{key} names {len(found)} observations: {', '.join(e['id'] for e in found)}; use an ID")
    return found[0] if found else None


def parse_missed_by(value: Any, allowed: tuple[str, ...]) -> list[str]:
    """Validate and normalize a comma-separated or iterable `missed_by` list."""
    items = value.split(",") if isinstance(value, str) else list(value or [])
    items = [str(i).strip().lower() for i in items if str(i).strip()]
    bad = [i for i in items if i not in allowed]
    if bad:
        raise ValueError(f"unknown missed_by tool(s): {', '.join(bad)}; expected {', '.join(allowed)}")
    return items


def page_key(page_path: Any) -> str:
    """How pages are grouped, the same as `H.drawerUi.pageKey`: a hash-router app (path '/') by hash, else path and hash."""
    path = str(page_path or "/")
    head, sep, tail = path.partition("#")
    return sep + tail if sep and head in ("", "/") else path


def matches_text(entry: dict[str, Any], text: str) -> bool:
    """*text* in the ID, message, page or a selector, ignoring case; true when it is empty."""
    wanted = text.strip().lower()
    picked = [el.get("selector") for el in entry.get("elements") or [] if isinstance(el, dict)]
    return not wanted or any(wanted in str(v or "").lower() for v in (*(entry.get(k) for k in ("id", "message", "selector", "page_path")), *picked))


def filter_and_sort(
    entries: list[dict[str, Any]],
    *,
    active_statuses: tuple[str, ...],
    status: str = "active",
    limit: int = 20,
    kind: str | None = None,
    sort: str = "recent",
) -> list[dict[str, Any]]:
    """Filter observations by status/kind and sort by recent, id_asc, or id_desc."""
    if status == "active":
        entries = [e for e in entries if e["status"] in active_statuses]
    elif status != "all":
        entries = [e for e in entries if e["status"] == status]
    if kind:
        entries = [e for e in entries if e["kind"] == kind]
    if sort == "id_asc":
        entries = sorted(entries, key=id_num)
    elif sort == "id_desc":
        entries = sorted(entries, key=id_num, reverse=True)
    elif sort == "recent":
        entries = sorted(entries, key=lambda e: (e.get("last_seen", ""), id_num(e)), reverse=True)
    else:
        raise ValueError(f"unknown sort {sort!r}; expected recent, id_asc, or id_desc")
    return entries[:limit] if limit and limit > 0 else entries
