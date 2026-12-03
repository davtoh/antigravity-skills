#!/usr/bin/env python3
"""Query, filtering, sorting, and lookup helpers for the observation catalog.

Extracted from `observation_store.py` to keep both modules cleanly under the
350-line modularity budget with zero third-party dependencies.
"""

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


def next_id(entries: list[dict[str, Any]]) -> str:
    """Return the next sequential `OBS-NNN` identifier for a catalog."""
    nums = [int(m.group(1)) for e in entries if (m := _OBS_NUM_RE.fullmatch(e.get("id", "")))]
    return f"OBS-{(max(nums) if nums else 0) + 1:03d}"


def find_entry(catalog: dict[str, Any], id_or_fp: str) -> dict[str, Any] | None:
    """Find a catalog observation by case-insensitive ID or fingerprint."""
    key = (id_or_fp or "").strip().upper()
    return next(
        (e for e in catalog["observations"] if key in (e["id"].upper(), e["fingerprint"].upper())),
        None,
    )


def parse_missed_by(value: Any, allowed: tuple[str, ...]) -> list[str]:
    """Validate and normalize a comma-separated or iterable `missed_by` list."""
    items = value.split(",") if isinstance(value, str) else list(value or [])
    items = [str(i).strip().lower() for i in items if str(i).strip()]
    bad = [i for i in items if i not in allowed]
    if bad:
        raise ValueError(f"unknown missed_by tool(s): {', '.join(bad)}; expected {', '.join(allowed)}")
    return items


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
