#!/usr/bin/env python3
"""Size limits and bundle validation for `POST /observations/import` (OBS-053).

A bundle holds many records, so it has its own limit. A stored entry grows over several requests (a recording in parts, OBS-052),
so an entry in a bundle or a pull may be larger than the record of one request.
Generated bridges cannot import this module at read time: `connector_templates_obs.py` repeats MAX_BUNDLE_BYTES.
Python standard library only.
"""

import json
from typing import Any

MAX_RECORD_BYTES = 65536
MAX_ENTRY_BYTES = 1024 * 1024
MAX_BUNDLE_BYTES = 8 * 1024 * 1024
MAX_IMPORT_ITEMS = 5000


def _entry_name(item: dict[str, Any], idx: int) -> str:
    """The entry's own ID (cut short: it is unchecked input), or its position when it has none."""
    return str(item.get("id") or "").strip()[:40] or f"at index {idx}"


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
        if len(json.dumps(item, ensure_ascii=False).encode("utf-8")) > MAX_ENTRY_BYTES:
            raise ValueError(f"observation {_entry_name(item, idx)} exceeds the entry limit of {MAX_ENTRY_BYTES} bytes")
    return items
