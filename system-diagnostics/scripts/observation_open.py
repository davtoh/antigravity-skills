#!/usr/bin/env python3
"""Show a stored shot in its folder, or open it in the default app (OBS-049; Wire Contract v1, additive).

This starts a program because a web page asked, so it is off unless ``FRONTIER_OBS_ALLOW_OPEN=1`` is set and the store
requires its token. The page names only an observation, a shot number and ``folder`` or ``app``: the file comes from the
catalog, through the checks of the image route, and the commands are fixed argument lists, never a shell.
"""

import json
import ntpath
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
from typing import Any

import observation_screenshots as screenshots
import observation_store as store
import observation_token

ALLOW_ENV = "FRONTIER_OBS_ALLOW_OPEN"
ERROR_CODES = ("open_failed",)
PLACES = ("folder", "app")
QUICK_FAILURE_S = 1.0  # long enough to see "no app for this file"; some openers stay alive as long as the app does
_err = screenshots._err


def allowed(env: Any = None) -> bool:
    return (env if env is not None else os.environ).get(ALLOW_ENV) == "1" and observation_token.required(env)


def command(file: Path, where: str) -> list[str]:
    """The program and its arguments for this system. `file` is absolute, so it is never read as an option."""
    if sys.platform == "darwin":
        return ["open", "-R", str(file)] if where == "folder" else ["open", str(file)]
    if sys.platform == "win32":
        explorer = ntpath.join(os.getenv("SystemRoot", "") or r"C:\Windows", "explorer.exe")  # full path: never one from the current folder
        return [explorer, "/select,", str(file)] if where == "folder" else [explorer, str(file)]
    return ["xdg-open", str(file.parent if where == "folder" else file)]  # xdg-open cannot select a file


def _start(args: list[str]) -> bool:
    """Start the program without waiting for it to end. False when it is missing or fails at once."""
    quiet = subprocess.DEVNULL
    try:
        proc = subprocess.Popen(args, stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True)
    except OSError:
        return False
    try:
        code = proc.wait(timeout=QUICK_FAILURE_S)
    except subprocess.TimeoutExpired:
        threading.Thread(target=proc.wait, daemon=True).start()  # collect it when it ends
        return True
    return code == 0 or sys.platform == "win32"  # explorer.exe answers 1 when it worked


def _place(body: bytes, headers: dict[str, str]) -> tuple[str, screenshots.Result | None]:
    if not headers.get("content-type", "").lower().startswith("application/json"):
        return "", _err(415, "unsupported_media_type", "Content-Type must be application/json")
    if len(body) > store.MAX_RECORD_BYTES:
        return "", _err(413, "payload_too_large", f"body exceeds {store.MAX_RECORD_BYTES} bytes")
    try:
        raw = json.loads(body.decode("utf-8"))
    except ValueError:
        return "", _err(400, "invalid_json", "body is not valid JSON")
    where = raw.get("in") if isinstance(raw, dict) else None
    if not isinstance(where, str) or where not in PLACES:
        return "", _err(400, "invalid_record", 'body must be {"in": "folder"} or {"in": "app"}')
    return where, None


def open_route(workspace: Path, rest: str, body: bytes, headers: dict[str, str], env: Any = None) -> screenshots.Result | None:
    """Handle `POST /observations/<rest>` when `rest` is `<id>/screenshot/<n>/open`; `None` when it is some other route."""
    m = re.fullmatch(r"([^/]+)/screenshot/([^/]+)/open", rest)
    if m is None:
        return None
    if not allowed(env):
        return _err(403, "forbidden", f"opening files is off: start the store with {ALLOW_ENV}=1 and {observation_token.REQUIRE_ENV}=1")
    where, refused = _place(body, headers)
    if refused is not None:
        return refused
    try:
        n = screenshots.shot_number(m.group(2))
        obs_id, file, _ = screenshots.image_file(workspace, m.group(1), n)
    except KeyError:
        return _err(404, "not_found", "no such observation, screenshot or image file")
    if not _start(command(file, where)):
        return _err(500, "open_failed", "the store's machine could not start a program for this")
    return 200, {"opened": True, "id": obs_id, "n": n, "in": where}
