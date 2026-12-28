#!/usr/bin/env python3
"""Tier 4 of the screenshot cascade: clip-capture an observation's element through the browser's CDP port.

`diagnose.py observations capture <ID>` attaches to the user's live Chrome/Edge (the same
`DevToolsActivePort` discovery as `cdp_inspect.py`, or an explicit `--debug-port`), finds the open tab
for the observation's page, scrolls the selector into view and stores a `Page.captureScreenshot` clip as
a `tier: 4` screenshot. The browser renders the pixels, so cross-origin and authenticated images work.
It never opens a new tab and never navigates. Standard library only.
"""

import asyncio
import base64
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

import observation_screenshots as screenshots
import observation_site
import observation_store as store
from cdp_runtime import find_devtools_active_port, urls_match
from cdp_transport import CDPSession, connect_ws

MAX_CLIP_PX = 16384
HUD_IDS = ("__frontier_hud__", "__frontier_hud_box__")  # HUD root and pick overlay (assets/hud_core.js, hud_picker.js)
NO_PORT_MESSAGE = (
    "no browser debug port found. Enable it at chrome://inspect/#remote-debugging (or edge://inspect/#remote-debugging), "
    "or start the browser with --remote-debugging-port=9222 and pass --debug-port 9222. "
    "Note: --debug-port needs a browser started with a debug port; the edge://inspect toggle does not open a fixed port."
)


class CaptureError(Exception):
    """A capture that cannot proceed; the message is shown to the user as is."""


def browser_ws_url(debug_port: int | None = None) -> str:
    """Resolve the browser-level WebSocket URL from an explicit port or `DevToolsActivePort`."""
    if debug_port:
        try:
            with urlopen(f"http://127.0.0.1:{int(debug_port)}/json/version", timeout=5) as resp:
                return str(json.loads(resp.read().decode("utf-8"))["webSocketDebuggerUrl"])
        except (OSError, ValueError, KeyError):
            raise CaptureError(f"nothing answered on debug port {debug_port}. {NO_PORT_MESSAGE}")
    found = find_devtools_active_port()
    if not found:
        raise CaptureError(NO_PORT_MESSAGE)
    return f"ws://127.0.0.1:{found[0]}{found[1]}"


def _clip_js(selector: str) -> str:
    return (
        "(() => { const el = document.querySelector(" + json.dumps(selector or "html") + "); if (!el) return null;"
        " el.scrollIntoView({block: 'center', inline: 'center'}); const r = el.getBoundingClientRect();"
        " return {x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height, dpr: devicePixelRatio,"
        " tag: el.tagName.toLowerCase()}; })()"
    )


def _page_matches(page_url: str, entry: dict[str, Any], url: str | None) -> bool:
    if url:
        return urls_match(url, page_url)
    wanted = str(entry.get("page_path") or "")
    if observation_site.differ(entry, {"site": page_url}):
        return False
    return bool(wanted) and urlsplit(page_url).path.rstrip("/") == wanted.split("?", 1)[0].rstrip("/")


def _segments(path: str) -> list[str]:
    return [s for s in path.split("?", 1)[0].split("#", 1)[0].split("/") if s]


def closest_tab_url(page_urls: list[str], wanted: str) -> str | None:
    """The open tab whose path shares the longest leading run of segments with `wanted`; None when none share one.

    Only used to name a tab in the error: the capture itself never uses a guessed tab.
    """
    want = _segments(urlsplit(wanted).path if "://" in wanted else wanted)
    best, best_score = None, 0
    for page_url in page_urls:
        have = _segments(urlsplit(page_url).path)
        score = next((i for i, (a, b) in enumerate(zip(want, have)) if a != b), min(len(want), len(have)))
        if score > best_score:
            best, best_score = page_url, score
    return best


async def _pick_tab(cdp: CDPSession, entry: dict[str, Any], url: str | None) -> str:
    targets = (await cdp.send("Target.getTargets", timeout=15.0)).get("targetInfos", [])
    pages = [t for t in targets if t.get("type") == "page"]
    match = next((t for t in pages if _page_matches(str(t.get("url", "")), entry, url)), None)
    if match is None:
        path = str(entry.get("page_path") or "")
        wanted = url or (observation_site.site_of(entry) + path if path else "")
        msg = f"no open tab matches page {wanted or '(unknown)'}"
        near = closest_tab_url([str(t.get("url", "")) for t in pages], wanted) if wanted else None
        if near:  # single quotes: tab URLs often carry '&', and both POSIX shells and PowerShell accept them
            raise CaptureError(f"{msg}; closest open tab is {near} (not captured). If it is the right page, pass --url '{near}'")
        raise CaptureError(f"{msg}; open it in the browser or pass --url")
    return str(match["targetId"])


def _hud_js(hide: bool) -> str:
    """Hide (`display:none`, previous inline value remembered) or restore the HUD overlay roots; returns how many were found."""
    keep = "data-frontier-prev-display"
    act = (
        f"if (!el.hasAttribute('{keep}')) el.setAttribute('{keep}', el.style.display); el.style.setProperty('display', 'none', 'important');"
        if hide else f"el.style.display = el.getAttribute('{keep}') || ''; el.removeAttribute('{keep}');"
    )
    return ("(() => { let n = 0; for (const id of " + json.dumps(list(HUD_IDS)) +
            ") { const el = document.getElementById(id); if (!el) continue; n++; " + act + " } return n; })()")


async def _set_hud(cdp: CDPSession, sid: str, hide: bool) -> int:
    res = await cdp.send("Runtime.evaluate", {"expression": _hud_js(hide), "returnByValue": True}, session_id=sid)
    return int(res.get("result", {}).get("value") or 0)


async def _measure(cdp: CDPSession, sid: str, selector: str) -> dict[str, Any]:
    res = await cdp.send("Runtime.evaluate", {"expression": _clip_js(selector), "returnByValue": True}, session_id=sid)
    box = res.get("result", {}).get("value")
    if not box:
        raise CaptureError(f"selector {selector!r} matches nothing on the open page; re-run with --full to capture the whole page instead")
    w, h = min(box["w"], MAX_CLIP_PX), min(box["h"], MAX_CLIP_PX)
    if w < 1 or h < 1:
        raise CaptureError(f"selector {selector!r} has no visible size ({box['w']:.0f}x{box['h']:.0f})")
    return {**box, "w": w, "h": h}


async def _clip_capture(cdp: CDPSession, sid: str, selector: str) -> tuple[bytes, dict[str, Any]]:
    """Clip-capture with the HUD hidden so its own chrome never lands in the image; always restored afterwards."""
    hidden = await _set_hud(cdp, sid, True)
    try:
        box = await _measure(cdp, sid, selector)
        clip = {"x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"], "scale": 1}
        shot = await cdp.send("Page.captureScreenshot", {"format": "png", "clip": clip, "captureBeyondViewport": True}, session_id=sid)
        return base64.b64decode(shot["data"]), {**box, "hud_hidden": hidden}
    finally:
        try:
            await _set_hud(cdp, sid, False)
        except Exception:  # the tab may have navigated or closed; do not mask the capture's own error
            pass


async def capture_async(ws_url: str, entry: dict[str, Any], url: str | None = None, timeout: float = 30.0,
                        full: bool = False) -> tuple[bytes, dict[str, Any]]:
    """Attach, clip-capture `entry['selector']` (or the whole document when `full`) and return `(png, box)`."""
    try:
        async with await connect_ws(ws_url, timeout=timeout) as ws:
            cdp = CDPSession(ws)
            target = await _pick_tab(cdp, entry, url)
            sid = (await cdp.send("Target.attachToTarget", {"targetId": target, "flatten": True}))["sessionId"]
            try:
                return await _clip_capture(cdp, sid, "" if full else str(entry.get("selector") or ""))
            finally:
                await cdp.send("Target.detachFromTarget", {"sessionId": sid})
    except CaptureError:
        raise
    except Exception as exc:
        raise CaptureError(f"{type(exc).__name__}: {exc}. If the browser asked 'Allow remote debugging?', click Allow and retry.")


def capture_observation(ws: Path, id_or_fp: str, url: str | None = None, debug_port: int | None = None,
                        full: bool = False) -> dict[str, Any]:
    """Capture the element (or, with `full`, the whole page) of an existing observation as a tier 4 screenshot; returns the summary."""
    entry = store.observation_queries.find_entry(store.load_catalog(ws), id_or_fp)
    if entry is None:
        raise CaptureError(f"no such observation: {id_or_fp}")
    png, box = asyncio.run(capture_async(browser_ws_url(debug_port), entry, url, full=full))
    payload = {
        "png": base64.b64encode(png).decode("ascii"), "tier": 4, "dpr": box["dpr"], "tag": box["tag"],
        "size": {"w": round(box["w"] * box["dpr"]), "h": round(box["h"] * box["dpr"])},
        "rect": {"x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"]},
        "failures": ["tiers 1-3 skipped: captured by the browser through CDP"],
    }
    try:
        return screenshots.attach(ws, str(entry["id"]), payload)
    except screenshots.UploadError as exc:
        raise CaptureError(str(exc))
