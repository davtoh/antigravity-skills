#!/usr/bin/env python3
"""Generic file attachment upload, read and delete under `/observations/{id}/attachment` (OBS-179-1).

Stores allowlisted diagnostic files (`.txt`, `.log`, `.json`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`)
atomically under `.diagnostics/attachments/<OBS-id>-<n>.<ext>` with strict basename sanitization and
path-containment checks. Only GET returns file bytes (base64-encoded inside JSON). Standard library only.
"""

import base64
import binascii
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any

import observation_fetch as fetch
import observation_screenshots as shots
import observation_store as store

ATTACH_DIR = "attachments"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_BODY_BYTES = 8 * 1024 * 1024
MAX_ATTACHMENTS = 10
ALLOWED_EXT_MIME = {
    ".txt": "text/plain",
    ".log": "text/plain",
    ".json": "application/json",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_EXT_PATTERN = "|".join(ext.lstrip(".") for ext in ALLOWED_EXT_MIME)
_FILE_RE = re.compile(rf"^(OBS-\d+)-(\d+)\.({_EXT_PATTERN})$")
Result = tuple[int, dict[str, Any]]


def _extract_ext(filename: str) -> str:
    """Return lowercase dotted extension for a sanitized filename, or empty string."""
    _, dot, ext = filename.rpartition(".")
    return f".{ext.lower()}" if dot and ext else ""


def _decode_payload_bytes(payload: dict[str, Any]) -> bytes:
    """Decode base64 bytes from `data_url`, `data`, or `content`; enforce 5 MiB raw cap."""
    raw = next((payload[k] for k in ("data_url", "data", "content") if payload.get(k) is not None), None)
    if not isinstance(raw, str) or not raw:
        raise shots.UploadError(400, "invalid_record", "attachment data must be a non-empty base64 string")
    b64 = raw.split(",", 1)[1] if raw.startswith("data:") and "," in raw else raw
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise shots.UploadError(400, "invalid_record", "attachment data is not valid base64")
    if len(data) > MAX_FILE_BYTES:
        raise shots.UploadError(413, "payload_too_large", f"attachment exceeds {MAX_FILE_BYTES} bytes")
    return data


def _validate_upload(payload: dict[str, Any]) -> tuple[str, str, str, bytes]:
    """Validate filename allowlist, optional image magic bytes, and size; return `(fname, ext, mime, data)`."""
    fname = shots._sanitize_filename(payload.get("filename"))
    if not fname:
        raise shots.UploadError(400, "invalid_record", "filename must be a non-empty safe name")
    ext = _extract_ext(fname)
    mime = ALLOWED_EXT_MIME.get(ext)
    if mime is None:
        raise shots.UploadError(415, "unsupported_media_type", f"disallowed file extension {ext or '(none)'}")
    data = _decode_payload_bytes(payload)
    if ext in _IMAGE_EXTS and fetch.sniff_ext(data) is None:
        raise shots.UploadError(415, "unsupported_media_type", "image content must be PNG, JPEG, WebP, or GIF")
    return fname, ext, mime, data


def _inside_attachments(workspace: Path, rel: Any) -> Path | None:
    """Resolved path of a stored attachment, or None unless contained in `.diagnostics/attachments/`."""
    if not rel or not isinstance(rel, str):
        return None
    folder = (store._diag(workspace) / ATTACH_DIR).resolve()
    target = (Path(workspace) / rel).resolve()
    return target if folder in target.parents else None


def _next_n(items: list[dict[str, Any]], folder: Path, obs_id: str) -> int:
    used = [
        int(m.group(2))
        for p in folder.glob(f"{obs_id}-*.*")
        if (m := _FILE_RE.fullmatch(p.name)) and m.group(1) == obs_id
    ]
    used += [int(a.get("n") or 0) for a in items if isinstance(a, dict)]
    return max(used, default=0) + 1


def _drop_oldest(workspace: Path, items: list[dict[str, Any]]) -> None:
    while len(items) > MAX_ATTACHMENTS:
        old = items.pop(0)
        target = _inside_attachments(workspace, old.get("path"))
        if target is not None:
            target.unlink(missing_ok=True)


def _find_attachment(catalog: dict[str, Any], id_or_fp: str, n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    entry = store.observation_queries.find_entry(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    att = next((a for a in entry.get("attachments") or [] if isinstance(a, dict) and a.get("n") == n), None)
    if att is None:
        raise KeyError(f"{id_or_fp} attachment {n}")
    return entry, att


def attach(workspace: Path, id_or_fp: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and store one attachment for an observation, returning its catalog summary."""
    catalog = store.load_catalog(workspace)
    entry = store.observation_queries.find_entry(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    obs_id = str(entry.get("id") or "")
    if not shots._ID_RE.match(obs_id):
        raise ValueError(f"unsafe observation id {obs_id!r}")
    fname, ext, mime, data = _validate_upload(payload)
    items = entry.setdefault("attachments", [])
    folder = store._diag(workspace) / ATTACH_DIR
    n = _next_n(items, folder, obs_id)
    folder.mkdir(parents=True, exist_ok=True)
    rel = f".diagnostics/{ATTACH_DIR}/{obs_id}-{n}{ext}"
    shots._write_atomic(Path(workspace) / rel, data)
    origin = payload.get("origin") if payload.get("origin") in shots.VALID_ORIGINS else "manual"
    summary: dict[str, Any] = {
        "n": n,
        "path": rel,
        "filename": fname,
        "ext": ext,
        "type": mime,
        "bytes": len(data),
        "origin": origin,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    items.append(summary)
    _drop_oldest(workspace, items)
    store.save_catalog(workspace, catalog)
    return summary


def attachment_file(workspace: Path, id_or_fp: str, n: int) -> tuple[str, dict[str, Any], Path, str]:
    """Return `(obs_id, metadata, resolved_path, mime)` for attachment `n`, or raise KeyError."""
    entry, att = _find_attachment(store.load_catalog(workspace), id_or_fp, n)
    target = _inside_attachments(workspace, att.get("path"))
    ext = target.suffix.lower() if target is not None else ""
    mime = ALLOWED_EXT_MIME.get(ext)
    if target is None or mime is None or not target.is_file():
        raise KeyError(f"{id_or_fp} attachment {n} has no file")
    return entry["id"], att, target, mime


def read(workspace: Path, id_or_fp: str, n: int) -> dict[str, Any]:
    """Read attachment `n` as base64 JSON; absolute `file` path stays out of lists/catalog/exports."""
    obs_id, att, target, mime = attachment_file(workspace, id_or_fp, n)
    try:
        data = target.read_bytes()
    except OSError:
        raise KeyError(f"{id_or_fp} attachment {n} has no file")
    return {
        "id": obs_id,
        "n": n,
        "filename": att.get("filename") or target.name,
        "type": mime,
        "bytes": len(data),
        "data": base64.b64encode(data).decode("ascii"),
        "file": str(target),
    }


def remove(workspace: Path, id_or_fp: str, n: int) -> dict[str, Any]:
    """Delete attachment `n` (catalog entry and contained file). Raises KeyError if missing."""
    catalog = store.load_catalog(workspace)
    entry, att = _find_attachment(catalog, id_or_fp, n)
    entry["attachments"] = [a for a in entry["attachments"] if a is not att]
    store.save_catalog(workspace, catalog)
    target = _inside_attachments(workspace, att.get("path"))
    if target is not None:
        target.unlink(missing_ok=True)
    return {"deleted": True, "id": entry["id"], "n": n}


def attachment_route(method: str, workspace: Path, rest: str) -> Result | None:
    """Handle `GET`/`DELETE /observations/<rest>` for `<id>/attachment/<n>`; None otherwise."""
    action = {"GET": read, "DELETE": remove}.get(method)
    m = re.fullmatch(r"([^/]+)/attachment/([^/]+)", rest)
    if m is None or action is None:
        return None
    try:
        return 200, action(workspace, m.group(1), shots.shot_number(m.group(2)))
    except KeyError:
        return shots._err(404, "not_found", "no such observation or attachment")


def upload(workspace: Path, id_or_fp: str, body: bytes, headers: dict[str, str]) -> Result:
    """Validate media type, body cap and JSON envelope for `POST /observations/{id}/attachment`."""
    if not headers.get("content-type", "").lower().startswith("application/json"):
        return shots._err(415, "unsupported_media_type", "Content-Type must be application/json")
    if len(body) > MAX_BODY_BYTES:
        return shots._err(413, "payload_too_large", f"body exceeds {MAX_BODY_BYTES} bytes")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return shots._err(400, "invalid_json", "body is not valid JSON")
    if not isinstance(payload, dict):
        return shots._err(400, "invalid_record", "body must be a JSON object")
    try:
        return 201, attach(workspace, id_or_fp, payload)
    except KeyError:
        return shots._err(404, "not_found", "no such observation")
    except shots.UploadError as exc:
        return shots._err(exc.status, exc.code, str(exc))
    except ValueError as exc:
        return shots._err(400, "invalid_record", str(exc))
