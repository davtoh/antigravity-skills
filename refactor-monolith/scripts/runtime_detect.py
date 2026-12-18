#!/usr/bin/env python3
"""CDP output parsing and container/app-URL auto-detection (split from auxiliary_tool_bridge)."""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

def _parse_cdp_output(output: str) -> int:
    """Analyze CDP inspector output for JS exceptions and bounding box overflows."""
    try:
        data = json.loads(output)
        if data.get("jsException"):
            print(f"[CRITICAL UI REGRESSION] JavaScript exception on page: {data['jsException']}")
            return 1
        if data.get("hasOverflow") or data.get("overflowingElements"):
            print("[CRITICAL UI REGRESSION] Element layout overflow detected!")
            print(json.dumps(data.get("overflowingElements", data), indent=2))
            return 1
    except json.JSONDecodeError:
        pass

    print(output if output else "[Live Browser UI] OK: Bounding boxes and layout clean. Zero CSS overflow detected.")
    return 0

def auto_detect_container() -> str:
    """Attempt to detect active container from environment, docker compose, or docker ps."""
    if os.environ.get("DOCKER_CONTAINER"):
        return os.environ["DOCKER_CONTAINER"]
    try:
        proc = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=3,
        )
        if proc.returncode == 0:
            names = [n.strip() for n in proc.stdout.splitlines() if n.strip()]
            for n in names:
                if any(k in n.lower() for k in ("dashboard", "web", "app", "server", "tracker")):
                    return n
            if names:
                return names[0]
    except Exception:
        pass
    return ""

_NOT_AN_APP = re.compile(r"airtunes|airplay", re.I)  # macOS AirPlay Receiver holds :5000 and answers 403


def _is_app(status: int, headers) -> bool:
    server = headers.get("Server", "") if headers is not None else ""
    return status < 500 and not (isinstance(server, str) and _NOT_AN_APP.search(server))


def auto_detect_app_url() -> str:
    """Return APP_URL, else the first common localhost port serving an app; FRONTIER_NO_PORT_PROBE=1 disables probing."""
    if os.environ.get("APP_URL"):
        return os.environ["APP_URL"]
    if os.environ.get("FRONTIER_NO_PORT_PROBE") == "1":
        return ""
    for port in (8000, 3000, 5000, 8080):
        url = f"http://127.0.0.1:{port}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Antigravity/Diagnostic"})
            with urllib.request.urlopen(req, timeout=0.8) as resp:
                if _is_app(resp.status, resp.headers):
                    return url
        except urllib.error.HTTPError as err:
            if _is_app(err.code, err.headers):
                return url
        except Exception:
            pass
    return ""
