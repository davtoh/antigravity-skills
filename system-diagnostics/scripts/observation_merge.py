#!/usr/bin/env python3
"""Merge a remote observation entry into the local catalog (used by `observations pull`).

Rules (parent CLI Contract): match with `observation_identity`; a remote `last_seen` newer than the
local one wins for status and counters; a remote edit newer than the local one wins for content;
local triage fields are always kept; `source_url` recorded.
Python standard library only.
"""

from typing import Any

import observation_fields
import observation_identity
import observation_store as store

_TRIAGE_FIELDS = observation_fields.TRIAGE_FIELDS
_PROVENANCE_FIELDS = observation_fields.PROVENANCE_FIELDS
_META_FIELDS = observation_fields.META_FIELDS
ALL_STATUSES = store.ACTIVE_STATUSES + store.CLOSED_STATUSES
_CONTENT_FIELDS = ("kind", "message", "page_path", "selector", "rect", "attrs", "elements")


def _clean(remote: dict[str, Any]) -> dict[str, Any]:
    """Re-apply caps and redaction to untrusted remote data."""
    rec = store.sanitize_record({"kind": remote.get("kind"), **remote})
    rec["ts"] = str(remote.get("last_seen") or rec["ts"])
    return rec


def _fingerprint(rec: dict[str, Any], remote: dict[str, Any]) -> str:
    return str(remote.get("fingerprint") or "") or store.make_fingerprint(
        rec["kind"], rec.get("page_path", ""), store._target(rec), rec["message"])


def _new_from_remote(catalog: dict[str, Any], rec: dict[str, Any], remote: dict[str, Any], url: str) -> None:
    entry = store._new_entry(rec, _fingerprint(rec, remote), store._allocate_id(catalog))
    entry["uid"] = observation_identity.clean_uid(remote.get("uid")) or entry["uid"]
    entry["first_seen"] = str(remote.get("first_seen") or rec["ts"])
    entry["occurrence_count"] = int(remote.get("occurrence_count") or 1)
    if remote.get("status") in ALL_STATUSES:
        entry["status"] = remote["status"]
    for field in _META_FIELDS:
        entry[field] = str(remote.get(field) or "")
    entry["source_url"] = url
    catalog["observations"].append(entry)


def _update_from_remote(entry: dict[str, Any], remote: dict[str, Any], url: str) -> None:
    old = entry["status"]
    entry["last_seen"] = str(remote["last_seen"])
    entry["occurrence_count"] = max(entry.get("occurrence_count", 1), int(remote.get("occurrence_count") or 1))
    new = remote.get("status")
    if new in ALL_STATUSES and new != old:
        entry["status"] = new
        entry["history"].append({"ts": entry["last_seen"], "from": old, "to": new, "note": f"pulled from {url}"})
    for field in _PROVENANCE_FIELDS:
        if remote.get(field) and not entry.get(field):
            entry[field] = str(remote[field])
    entry["source_url"] = url


def _apply_edit(entry: dict[str, Any], rec: dict[str, Any], remote: dict[str, Any], url: str) -> None:
    """Take the remote wording of an observation that was edited there after it was pulled."""
    for field in _CONTENT_FIELDS:
        if field in rec:
            entry[field] = rec[field]
    entry["fingerprint"] = _fingerprint(rec, remote)
    entry["updated_at"] = str(remote["updated_at"])
    entry["source_url"] = url
    entry.setdefault("history", []).append(
        {"ts": entry["updated_at"], "from": entry["status"], "to": entry["status"], "note": f"edit pulled from {url}"})


def _is_newer(local: dict[str, Any], remote: dict[str, Any]) -> bool:
    return str(remote.get("last_seen") or "") > str(local.get("last_seen") or "")


def _is_newer_edit(local: dict[str, Any], remote: dict[str, Any]) -> bool:
    """Edits change the fingerprint and `updated_at`, never `last_seen`."""
    fp = remote.get("fingerprint")
    return bool(fp) and fp != local.get("fingerprint") and (
        str(remote.get("updated_at") or "") > str(local.get("updated_at") or ""))


def find_local(catalog: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any] | None:
    """Return the local entry for a remote entry or list row."""
    idx = observation_identity.match_index(catalog["observations"], remote)
    return None if idx is None else catalog["observations"][idx]


def merge_remote(catalog: dict[str, Any], remote: dict[str, Any], url: str) -> str:
    """Merge into `catalog` in memory. Returns `new`, `updated` or `unchanged`; ValueError if unusable.

    A `new` entry still carries the remote `related_ids`; call :func:`relink` once all IDs are known.
    """
    if not isinstance(remote, dict):
        raise ValueError("remote entry is not a JSON object")
    rec = _clean(remote)
    local = find_local(catalog, remote)
    if local is None:
        _new_from_remote(catalog, rec, remote, url)
        return "new"
    edited, newer = _is_newer_edit(local, remote), _is_newer(local, remote)
    if edited:
        _apply_edit(local, rec, remote, url)
    if newer:
        _update_from_remote(local, remote, url)
    return "updated" if edited or newer else "unchanged"


def needs_fetch(catalog: dict[str, Any], summary: dict[str, Any]) -> bool:
    """True when a listed remote item is unknown locally, has a newer `last_seen` or a newer edit."""
    local = find_local(catalog, summary)
    return local is None or _is_newer(local, summary) or _is_newer_edit(local, summary)


def relink(new_entries: list[dict[str, Any]], id_map: dict[str, str]) -> list[dict[str, str]]:
    """Translate the links of pulled entries to local IDs; return the dropped ones."""
    dropped: list[dict[str, str]] = []
    for entry in new_entries:
        entry["related_ids"], lost = observation_identity.remap_links(entry["related_ids"], id_map, entry["id"])
        dropped += lost
    return dropped
