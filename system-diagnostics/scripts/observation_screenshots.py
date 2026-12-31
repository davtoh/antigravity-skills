#!/usr/bin/env python3
"""Screenshot upload, read and delete under `/observations/{id}/screenshot` (Wire Contract v1, additive).

The HUD posts a base64 PNG (or a tier-5 placeholder without one). This module validates it, writes
`.diagnostics/screenshots/<OBS-id>-<n>.png` and keeps a `screenshots[]` summary (max 5, newest last)
on the catalog entry. Only the GET route answers with image bytes; they never reach a log. Standard library only.
"""

import base64
import binascii
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Any

import observation_fetch as fetch
import observation_store as store

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PNG_BYTES = MAX_IMAGE_BYTES  # backward-compatible alias
MAX_BODY_BYTES = 8 * 1024 * 1024  # base64 inflates by 4/3, plus the JSON envelope
MAX_SCREENSHOTS = 5
MAX_FAILURES = 10
MAX_TEXT = 200
MAX_SELECTOR = 500
MAX_FILENAME = 120
VALID_ORIGINS = ("manual", "capture")
SHOT_DIR = "screenshots"
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
_ID_RE = re.compile(r"^OBS-\d+$")
Result = tuple[int, dict[str, Any]]


class UploadError(Exception):
    """A rejected upload: carries the HTTP status and wire error code."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code = status, code


def _err(status: int, code: str, message: str) -> Result:
    return status, {"error": code, "message": message}


def _sanitize_filename(raw: Any) -> str | None:
    """Return a safe basename (no dirs/traversal/control chars) or None."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    base = re.split(r"[/\\]", raw.strip())[-1]
    base = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "_", base).lstrip(".")
    if not base:
        return None
    if len(base) > MAX_FILENAME:
        stem, dot, ext = base.rpartition(".")
        if dot and stem and len(ext) <= 8:
            base = stem[: MAX_FILENAME - len(ext) - 1] + "." + ext
        else:
            base = base[:MAX_FILENAME]
    return base


def _decode_image(raw: Any) -> tuple[bytes, str]:
    """Return `(bytes, ext)` for PNG/JPEG/WebP/GIF or raise :class:`UploadError`. Accepts bare base64 or a `data:` URL."""
    if not isinstance(raw, str) or not raw:
        raise UploadError(400, "invalid_record", "image must be a non-empty base64 string")
    b64 = raw.split(",", 1)[1] if raw.startswith("data:") and "," in raw else raw
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise UploadError(400, "invalid_record", "image is not valid base64")
    ext = fetch.sniff_ext(data)
    if ext is None:
        raise UploadError(415, "unsupported_media_type", "image must be PNG, JPEG, WebP, or GIF")
    if len(data) > MAX_IMAGE_BYTES:
        raise UploadError(413, "payload_too_large", f"image exceeds {MAX_IMAGE_BYTES} bytes")
    return data, ext


def _image_bytes(payload: dict[str, Any]) -> tuple[bytes | None, str]:
    """Image bytes and extension from `image`/`data_url`/legacy `png` (base64) or `fetch_url` (tier 3); `(None, "png")` for a placeholder."""
    for key in ("image", "data_url", "png"):
        if payload.get(key) is not None:
            return _decode_image(payload[key])
    if payload.get("fetch_url") is not None:
        try:
            return fetch.fetch_image(payload["fetch_url"])
        except fetch.FetchError as exc:
            raise UploadError(exc.status, exc.code, str(exc))
    return None, "png"


def _num(value: Any, default: float = 0) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def _meta(payload: dict[str, Any]) -> dict[str, Any]:
    """Clean, bounded metadata (`tier`, `size`, `dpr`, `failures`, plus rect/tag/capture_failed/selector)."""
    tier = payload.get("tier")
    size = payload.get("size") if isinstance(payload.get("size"), dict) else None
    rect = payload.get("rect") if isinstance(payload.get("rect"), dict) else None
    fails = payload.get("failures") if isinstance(payload.get("failures"), list) else []
    meta: dict[str, Any] = {
        "tier": tier if isinstance(tier, int) and 1 <= tier <= 5 else 5,
        "size": {"w": int(_num(size.get("w"))), "h": int(_num(size.get("h")))} if size else None,
        "dpr": _num(payload.get("dpr"), 1),
        "failures": [str(f)[:MAX_TEXT] for f in fails[:MAX_FAILURES]],
        "tag": str(payload.get("tag") or "")[:40],
        "rect": {k: int(_num(rect.get(k))) for k in ("x", "y", "w", "h")} if rect else None,
    }
    if payload.get("capture_failed"):
        meta["capture_failed"] = str(payload["capture_failed"])[:MAX_TEXT]
    selector = payload.get("selector")
    if isinstance(selector, str) and selector.strip():
        # OBS-032: the element the shot was taken from, so Capture picked can skip it next time; optional, old shots have none.
        meta["selector"] = selector.strip()[:MAX_SELECTOR]
    origin = payload.get("origin")
    if isinstance(origin, str) and origin in VALID_ORIGINS:
        meta["origin"] = origin
    fname = _sanitize_filename(payload.get("filename"))
    if fname:
        meta["filename"] = fname
    return meta


def _next_n(shots: list[dict[str, Any]], folder: Path, obs_id: str) -> int:
    used = [int(m.group(1)) for p in folder.glob(f"{obs_id}-*.*") if (m := re.fullmatch(rf"{obs_id}-(\d+)\.(?:png|jpg|gif|webp)", p.name))]
    used += [int(s.get("n") or 0) for s in shots]
    return max(used, default=0) + 1


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _drop_oldest(workspace: Path, shots: list[dict[str, Any]]) -> None:
    while len(shots) > MAX_SCREENSHOTS:
        old = shots.pop(0)
        if old.get("path"):
            (Path(workspace) / old["path"]).unlink(missing_ok=True)


def attach(workspace: Path, id_or_fp: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Store one screenshot for an observation and return its summary. Raises KeyError, ValueError or UploadError."""
    catalog = store.load_catalog(workspace)
    entry = store.observation_queries.find_entry(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    obs_id = str(entry.get("id") or "")
    if not _ID_RE.match(obs_id):
        raise ValueError(f"unsafe observation id {obs_id!r}")
    if payload.get("no_evict") is True and len(entry.get("screenshots") or []) >= MAX_SCREENSHOTS:
        # Agent captures (OBS-017) refuse instead of dropping the oldest shot; checked before any tier 3 download.
        raise UploadError(409, "shot_cap", f"{obs_id} already has {MAX_SCREENSHOTS} shots; no_evict refuses to drop one")
    meta = _meta(payload)
    data, ext = _image_bytes(payload)
    if payload.get("fetch_url") is not None:
        meta["tier"] = 3
    shots = entry.setdefault("screenshots", [])
    folder = store._diag(workspace) / SHOT_DIR
    n = _next_n(shots, folder, obs_id)
    summary: dict[str, Any] = {"n": n, "path": None, "bytes": 0, "ts": datetime.now(timezone.utc).isoformat(), **meta}
    if data is not None:
        folder.mkdir(parents=True, exist_ok=True)
        rel = f".diagnostics/{SHOT_DIR}/{obs_id}-{n}.{ext}"
        _write_atomic(Path(workspace) / rel, data)
        summary.update(path=rel, bytes=len(data))
    shots.append(summary)
    _drop_oldest(workspace, shots)
    store.save_catalog(workspace, catalog)
    return summary


def _inside_shots(workspace: Path, rel: Any) -> Path | None:
    """The stored image's path, or `None` unless it resolves inside `.diagnostics/screenshots/` (the catalog is plain JSON on disk)."""
    if not rel or not isinstance(rel, str):
        return None
    folder = (store._diag(workspace) / SHOT_DIR).resolve()
    target = (Path(workspace) / rel).resolve()
    return target if folder in target.parents else None


def _find_shot(catalog: dict[str, Any], id_or_fp: str, n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """The observation and its shot `n`. Raises KeyError when either is unknown."""
    entry = store.observation_queries.find_entry(catalog, id_or_fp)
    if entry is None:
        raise KeyError(id_or_fp)
    shot = next((s for s in entry.get("screenshots") or [] if s.get("n") == n), None)
    if shot is None:
        raise KeyError(f"{id_or_fp} screenshot {n}")
    return entry, shot


def remove(workspace: Path, id_or_fp: str, n: int) -> dict[str, Any]:
    """Remove shot `n` (entry and file) from an observation. Raises KeyError for an unknown observation or `n`."""
    catalog = store.load_catalog(workspace)
    entry, shot = _find_shot(catalog, id_or_fp, n)
    entry["screenshots"] = [s for s in entry["screenshots"] if s is not shot]
    store.save_catalog(workspace, catalog)
    target = _inside_shots(workspace, shot.get("path"))
    if target is not None:
        target.unlink(missing_ok=True)
    return {"deleted": True, "id": entry["id"], "n": n}


def shot_number(text: str) -> int:
    """The `{n}` of a route. Raises KeyError when it is not a plain number."""
    if not re.fullmatch(r"[0-9]{1,9}", text):
        raise KeyError(text)
    return int(text)


def image_file(workspace: Path, id_or_fp: str, n: int) -> tuple[str, Path, str]:
    """Observation id, absolute path and media type of shot `n`.
    Raises KeyError when there is no such shot, or no image file for it (a tier 5 placeholder, a file gone from disk)."""
    entry, shot = _find_shot(store.load_catalog(workspace), id_or_fp, n)
    target = _inside_shots(workspace, shot.get("path"))
    mime = IMAGE_TYPES.get(target.suffix.lower()) if target is not None else None
    if target is None or mime is None or not target.is_file():
        raise KeyError(f"{id_or_fp} screenshot {n} has no image")
    return entry["id"], target, mime


def read(workspace: Path, id_or_fp: str, n: int) -> dict[str, Any]:
    """Shot `n` with its image in base64: the extension relays bodies as text, which would corrupt raw bytes (OBS-037).
    Raises KeyError as :func:`image_file` does, or when the file cannot be read."""
    obs_id, target, mime = image_file(workspace, id_or_fp, n)
    try:
        data = target.read_bytes()
    except OSError:
        raise KeyError(f"{id_or_fp} screenshot {n} has no file")
    # `file` (OBS-049, Copy path) is absolute, so it holds the user's folder names: only here, never in a list, an export or the catalog.
    return {"id": obs_id, "n": n, "type": mime, "data": base64.b64encode(data).decode("ascii"), "file": str(target)}


def shot_route(method: str, workspace: Path, rest: str) -> Result | None:
    """Handle `GET` or `DELETE /observations/<rest>` when `rest` is `<id>/screenshot/<n>`; `None` when it is some other route."""
    action = {"GET": read, "DELETE": remove}.get(method)
    m = re.fullmatch(r"([^/]+)/screenshot/([^/]+)", rest)
    if m is None or action is None:
        return None
    try:
        return 200, action(workspace, m.group(1), shot_number(m.group(2)))
    except KeyError:
        return _err(404, "not_found", "no such observation, screenshot or image file")


def upload(workspace: Path, id_or_fp: str, body: bytes, headers: dict[str, str]) -> Result:
    """Handle the route: validate media type and size, parse JSON, store, answer `(status, payload)`."""
    if not headers.get("content-type", "").lower().startswith("application/json"):
        return _err(415, "unsupported_media_type", "Content-Type must be application/json")
    if len(body) > MAX_BODY_BYTES:
        return _err(413, "payload_too_large", f"body exceeds {MAX_BODY_BYTES} bytes")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return _err(400, "invalid_json", "body is not valid JSON")
    if not isinstance(payload, dict):
        return _err(400, "invalid_record", "body must be a JSON object")
    try:
        return 201, attach(workspace, id_or_fp, payload)
    except KeyError:
        return _err(404, "not_found", "no such observation")
    except UploadError as exc:
        return _err(exc.status, exc.code, str(exc))
    except ValueError as exc:
        return _err(400, "invalid_record", str(exc))
