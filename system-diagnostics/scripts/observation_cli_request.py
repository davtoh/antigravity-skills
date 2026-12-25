#!/usr/bin/env python3
"""`observations request-capture`: ask the HUD for a shot of one observation and wait for the outcome (OBS-017).

Queues a request on the app's `/capture-requests` route, polls it once a second until it is no longer
pending or claimed, then prints the outcome. Exit codes: 0 captured; 3 denied, failed, expired or refused;
1 server unreachable or the request was not queued; 2 usage. Stdlib `urllib` only; redirects are not followed.
"""

import json
from pathlib import Path
import sys
import time
from typing import Any
import urllib.error
import urllib.request

import observation_pull as pull
import observation_token

ACTIONS = ["request-capture"]
LIVE = ("pending", "claimed")
STATUSES = LIVE + ("captured", "denied", "failed", "expired", "refused")
POLL_S = 1.0
MAX_WAIT_S = 120 + 30 + 15  # server TTL + claim grace + slack; the server always closes a request before this
MAX_MISSES = 3
EXIT_NOT_CAPTURED = 3
_PREFIX = "[diagnose observations request-capture]"


class RequestError(Exception):
    """The server could not be reached, or answered something other than a request record."""


def _call(method: str, url: str, timeout: float, token: str | None, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    """One request; error statuses are returned with their JSON body, network failures raise RequestError."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Accept": "application/json", **observation_token.client_headers(token)}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.build_opener(pull._NoRedirect).open(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read(pull.MAX_BODY)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(pull.MAX_BODY)
        exc.close()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RequestError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def _create_body(oid: str, a: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"obs_id": oid}
    if getattr(a, "selector", ""):
        body["selector"] = a.selector
    if getattr(a, "full", False):
        body["full"] = True
    if getattr(a, "note", None):
        body["note"] = a.note
    return body


def _what(req: dict[str, Any]) -> str:
    return "the whole page" if req.get("full") else ", ".join(req.get("targets") or []) or "the picked elements"


def outcome_line(req: dict[str, Any]) -> str:
    """`captured OBS-003 shot 2 (tier 1) [REQ-...]` or `denied OBS-003 [REQ-...]: the user denied it`."""
    status, result = req.get("status"), req.get("result") or {}
    tag = f"{req.get('obs_id')} [{req.get('request_id')}]"
    if status == "captured":
        return f"captured {req.get('obs_id')} shot {result.get('n')} (tier {result.get('tier')}) [{req.get('request_id')}]"
    message = result.get("message") or ("nobody allowed it in the HUD in time" if status == "expired" else "")
    return f"{status} {tag}" + (f": {message}" if message else "")


def _wait(url: str, a: Any) -> dict[str, Any]:
    """Poll the request once a second until it closes; tolerate a few dropped polls."""
    deadline, misses = time.monotonic() + MAX_WAIT_S, 0
    while True:
        time.sleep(POLL_S)
        try:
            status, req = _call("GET", url, a.timeout, a.token)
            misses = 0
        except RequestError:
            misses += 1
            if misses >= MAX_MISSES:
                raise
            continue
        if status != 200:
            raise RequestError(f"{url} answered HTTP {status} {req.get('error') or ''}".rstrip())
        if req.get("status") not in STATUSES:
            raise RequestError(f"{url} did not return a capture request record")
        if req.get("status") not in LIVE:
            return req
        if time.monotonic() > deadline:
            raise RequestError(f"{req.get('request_id')} still {req.get('status')} after {MAX_WAIT_S} s; stopped waiting")


def _err(msg: str, code: int) -> int:
    print(f"{_PREFIX} Error: {msg}", flush=True)
    return code


def _check_args(a: Any) -> tuple[str, str]:
    """Return (obs_id, api base) or raise ValueError with a usage message."""
    ids = list(getattr(a, "obs_id", None) or []) + list(getattr(a, "obs_ids", None) or [])
    if len(ids) != 1:
        raise ValueError("give exactly one OBS-NNN id")
    if getattr(a, "selector", "") and getattr(a, "full", False):
        raise ValueError("give --selector or --full, not both")
    if not getattr(a, "url", None):
        raise ValueError("--url is required (the app or sidecar serving the HUD)")
    try:
        warning = pull.check_url(a.url, getattr(a, "allow_remote", False))
    except pull.PullUsageError as exc:
        raise ValueError(str(exc)) from exc
    if warning:
        print(warning, file=sys.stderr, flush=True)
    return ids[0], pull.api_base(a.url) + "/capture-requests"


def _finish(req: dict[str, Any], a: Any) -> int:
    print(json.dumps(req, indent=2, ensure_ascii=False) if a.json else outcome_line(req), flush=True)
    return 0 if req.get("status") == "captured" else EXIT_NOT_CAPTURED


def _request_capture(ws: Path, a: Any) -> int:
    try:
        oid, base = _check_args(a)
    except ValueError as exc:
        return _err(str(exc), 2)
    try:
        status, req = _call("POST", base, a.timeout, a.token, _create_body(oid, a))
        if status == 409 and req.get("error") == "shot_cap" and isinstance(req.get("request"), dict):
            return _finish(req["request"], a)
        if status != 201:
            hint = f" ({observation_token.DENIED})" if status == 401 else ""
            return _err(f"not queued: HTTP {status} {req.get('error')}: {req.get('message')}{hint}", 2 if status == 400 else 1)
        if not str(req.get("request_id") or "").startswith("REQ-"):
            raise RequestError(f"{base} answered 201 without a request_id")
        if not a.json:
            print(f"queued {req.get('request_id')} for {oid} ({_what(req)}); allow it in the HUD on "
                  f"{(req.get('site') or '') + (req.get('page_path') or '') or 'the page'} within {round(float(req.get('expires_in') or 0))} s", flush=True)
        return _finish(_wait(f"{base}/{req.get('request_id')}", a), a)
    except RequestError as exc:
        return _err(str(exc), 1)
    except KeyboardInterrupt:
        return _err("interrupted; the request stays queued until it expires", 1)


HANDLERS = {"request-capture": _request_capture}
