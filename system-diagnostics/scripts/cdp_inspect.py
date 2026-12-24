#!/usr/bin/env python3
"""Cross-Platform, Zero-Dependency CDP Browser Inspector (Windows, macOS, Linux, WSL).
Attaches to live Chrome/Edge via DevToolsActivePort or launches an isolated headless instance.

Connection Cascade:
1. Attaches to the user's LIVE running Chrome/Chromium/Edge instance via `DevToolsActivePort`
   (enabled at `chrome://inspect/#remote-debugging` or `edge://inspect/#remote-debugging`).
2. Or connects to an existing remote debugging port.
3. Or launches an isolated, auto-cleaned temporary headless Chrome instance (`--headless`).

Generic Capabilities:
  --list-tabs                  List open tabs in live browser
  --audit-layout               Generic DOM/viewport/text overflow scan + <video>, <img>, <canvas> states
  --selectors "#app,.card"     Inspect specific CSS selectors (bounding boxes, styles, media state)
  --click "#submit-btn"        Click an element before auditing/evaluating
  --eval "document.title"      Evaluate arbitrary JS expression and print JSON result
  --eval-file                  Path to UTF-8 JS file (or '-' for stdin) to evaluate in target page
  --screenshot out.jpg         Capture JPEG screenshot of the viewport
"""

import argparse
import asyncio
import base64
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Local modular zero-dependency transport & runtime helpers
try:
    from cdp_transport import CDPSession, connect_ws
    from cdp_runtime import (
        collect_runtime_report,
        enable_runtime_capture,
        find_devtools_active_port,
        resolve_port_ws_url,
        urls_match,
    )
    from cdp_viewport import build_generic_audit_js, execute_layout_audit, parse_viewport  # noqa: F401
    from cdp_navigation import evaluate_with_retry, wait_for_load
except ImportError:
    from scripts.cdp_transport import CDPSession, connect_ws  # type: ignore[no-redef]
    from scripts.cdp_navigation import evaluate_with_retry, wait_for_load  # type: ignore[no-redef]
    from scripts.cdp_runtime import (  # type: ignore[no-redef]
        collect_runtime_report,
        enable_runtime_capture,
        find_devtools_active_port,
        resolve_port_ws_url,
        urls_match,
    )
    from scripts.cdp_viewport import (  # type: ignore[no-redef] # noqa: F401
        build_generic_audit_js,
        execute_layout_audit,
        parse_viewport,
    )

# Ensure UTF-8 output across Windows, macOS, and Linux terminals
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            getattr(_stream, "reconfigure")(encoding="utf-8", errors="replace")
        except Exception:
            pass

try:
    from cdp_chrome import find_chrome_executable  # noqa: F401
    from cdp_args import _resolve_eval_arg, build_parser  # noqa: F401
except ImportError:
    from scripts.cdp_chrome import find_chrome_executable  # type: ignore[no-redef] # noqa: F401
    from scripts.cdp_args import _resolve_eval_arg, build_parser  # type: ignore[no-redef] # noqa: F401

async def evaluate(cdp: CDPSession, session_id: str | None, expression: str):
    """Evaluate JS and surface page-side exceptions instead of silently printing null."""
    res = await cdp.send(
        "Runtime.evaluate",
        {"expression": expression, "returnByValue": True, "awaitPromise": True},
        session_id=session_id,
    )
    if "exceptionDetails" in res:
        details = res["exceptionDetails"]
        text = details.get("exception", {}).get("description") or details.get("text", "Unknown JS exception")
        return {"jsException": text.splitlines()[0] if text else "Unknown JS exception"}
    return res.get("result", {}).get("value", res.get("result"))

async def _click_selector(cdp: CDPSession, session_id: str | None, selector: str) -> None:
    click_js = (
        "(() => { const el = document.querySelector(" + json.dumps(selector) + "); "
        "if (!el) return { clicked: false, reason: 'Selector not found' }; "
        "el.click(); return { clicked: true, text: el.textContent?.trim() }; })()"
    )
    print(json.dumps({"click": await evaluate(cdp, session_id, click_js)}, indent=2, ensure_ascii=False))
    await asyncio.sleep(0.5)

async def _capture_screenshot(cdp: CDPSession, session_id: str | None, path_str: str) -> None:
    shot = await cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 85}, session_id=session_id)
    if data := shot.get("data"):
        out_path = Path(path_str)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(base64.b64decode(data))
        print(f"[CDP] Saved screenshot to {out_path.resolve()}", file=sys.stderr)

async def run_against_target(cdp: CDPSession, session_id: str | None, args) -> int:
    await cdp.send("Page.enable", session_id=session_id)
    await cdp.send("Runtime.enable", session_id=session_id)
    raw_rt = getattr(args, "capture_runtime", False)
    capture_rt = bool(getattr(args, "eval", None)) if raw_rt is None else bool(raw_rt)
    if capture_rt:
        await enable_runtime_capture(cdp, session_id)
    if args.navigate and args.target_url:
        await cdp.send("Page.navigate", {"url": args.target_url}, session_id=session_id)
    if getattr(args, "target_url", None):
        await wait_for_load(cdp, session_id, args.target_url)
    if args.wait > 0:
        await asyncio.sleep(args.wait)
    exit_code = 0
    if args.click:
        await _click_selector(cdp, session_id, args.click)
    exit_code = max(exit_code, await execute_layout_audit(cdp, session_id, evaluate, args))
    if args.eval:
        eval_result = await evaluate_with_retry(evaluate, cdp, session_id, args.eval)
        print(json.dumps(eval_result, indent=2, ensure_ascii=False))
        if isinstance(eval_result, dict) and "jsException" in eval_result:
            exit_code = 3  # Non-zero so agents/CI can't mistake a thrown error for a pass
    if capture_rt:
        rt = await collect_runtime_report(cdp, session_id, evaluate)
        print(json.dumps({"runtime": rt}, indent=2, ensure_ascii=False))
        if rt.get("exceptions") and exit_code == 0:
            exit_code = 3
    if args.screenshot:
        await _capture_screenshot(cdp, session_id, args.screenshot)
    return exit_code

async def pick_page_target(cdp: CDPSession, target_url: str) -> str:
    """Return matching tab (treating localhost/127.0.0.1 equivalently), else open a new tab."""
    targets_res = await cdp.send("Target.getTargets", timeout=15.0)
    pages = [t for t in targets_res.get("targetInfos", []) if t.get("type") == "page"]
    internal = ("chrome://", "edge://", "devtools://", "about:")
    if target_url:
        match = next((p for p in pages if urls_match(target_url, p.get("url", ""))), None)
        if match:
            print(f"[CDP] Attached to tab: {match.get('title')} ({match.get('url')})", file=sys.stderr)
            return match["targetId"]
        print(f"[CDP] No open tab matches {target_url}; opening a new tab.", file=sys.stderr)
        return (await cdp.send("Target.createTarget", {"url": target_url}))["targetId"]
    candidates = [p for p in pages if not p.get("url", "").startswith(internal)]
    if not candidates:
        raise RuntimeError("No inspectable tab open and no --url / APP_URL provided.")
    chosen = candidates[0]
    print(f"[CDP] No --url given; using first tab: {chosen.get('title')} ({chosen.get('url')})", file=sys.stderr)
    return chosen["targetId"]

async def attach_and_run(browser_ws_url: str, args, viewport: tuple[int, int] | None = None) -> int:
    """Connect to a browser-level endpoint, select a page, attach, and run the audit."""
    connect_timeout = float(getattr(args, "connect_timeout", 30.0) or 30.0)
    async with await connect_ws(browser_ws_url, timeout=connect_timeout) as ws:
        cdp = CDPSession(ws)
        if args.list_tabs:
            targets = await cdp.send("Target.getTargets", timeout=15.0)
            pages = [t for t in targets.get("targetInfos", []) if t.get("type") == "page"]
            print(json.dumps(pages, indent=2, ensure_ascii=False))
            return 0
        target_id = await pick_page_target(cdp, args.target_url)
        session_id = (await cdp.send("Target.attachToTarget", {"targetId": target_id, "flatten": True}))["sessionId"]
        if viewport:
            width, height = viewport
            await cdp.send(
                "Emulation.setDeviceMetricsOverride",
                {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
                session_id=session_id,
            )
        elif not getattr(args, "headless", False):
            for method, params, sid in (("Target.activateTarget", {"targetId": target_id}, None), ("Page.bringToFront", None, session_id)):
                try:
                    await cdp.send(method, params, session_id=sid)
                except Exception:
                    pass
        return await run_against_target(cdp, session_id, args)

async def read_port_file(profile_dir: Path, timeout_s: float = 25.0) -> tuple[int, str] | None:
    """Wait for Chrome to write DevToolsActivePort into an isolated profile dir."""
    port_file = profile_dir / "DevToolsActivePort"
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        if port_file.exists():
            try:
                lines = [ln.strip() for ln in port_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
                if len(lines) >= 2:
                    return int(lines[0]), lines[1]
            except OSError:
                pass
        await asyncio.sleep(0.2)
    return None

def _handle_live_failure(args, port: int, timeout_s: float, exc: Exception, *, explicit_port: bool) -> int | None:
    reason = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
    hint = (
        f"Ensure Chrome was started with --remote-debugging-port={port}."
        if explicit_port
        else "Likely causes: 'Allow remote debugging?' prompt missed, multiple Chrome profiles/prompts, or DevToolsActivePort is stale from an earlier session."
    )
    print(
        f"[CDP] Live connection failed on port {port} after up to {timeout_s:.0f}s ({reason}). {hint}",
        file=sys.stderr,
    )
    if getattr(args, "fallback_headless", True):
        print("[CDP] Falling back to isolated headless browser...", file=sys.stderr)
        return None
    return 2

async def run_live(args) -> int | None:
    """Try the user's live browser. Returns None to signal 'fall back to headless'."""
    explicit_port = int(getattr(args, "port", 0) or 0)
    timeout_s = float(getattr(args, "connect_timeout", 30.0) or 30.0)
    if explicit_port:
        try:
            browser_ws_url = resolve_port_ws_url(explicit_port, timeout=min(timeout_s, 5.0))
            print(f"[CDP] Connecting to live browser on port {explicit_port} ({browser_ws_url})...", file=sys.stderr)
            return await attach_and_run(browser_ws_url, args)
        except Exception as e:
            return _handle_live_failure(args, explicit_port, timeout_s, e, explicit_port=True)
    active_port = find_devtools_active_port()
    if not active_port:
        if not getattr(args, "fallback_headless", True):
            print("[CDP] Error: No DevToolsActivePort found for live browser. Enable remote debugging or pass --headless.", file=sys.stderr)
            return 2
        return None
    port, ws_path = active_port
    browser_ws_url = f"ws://127.0.0.1:{port}{ws_path}"
    try:
        print(f"[CDP] Connecting to live browser ({browser_ws_url})...", file=sys.stderr)
        print(
            f"[CDP] If Chrome shows 'Allow remote debugging?', click 'Allow' within {timeout_s:.0f}s "
            "(batch checks with --eval-file to avoid re-prompting).",
            file=sys.stderr,
        )
        return await attach_and_run(browser_ws_url, args)
    except Exception as e:
        return _handle_live_failure(args, port, timeout_s, e, explicit_port=False)

async def run_headless(args) -> int:
    """Launch an isolated, auto-cleaned headless browser on an OS-assigned free port."""
    if not args.target_url and not args.list_tabs:
        print("[CDP] Error: headless mode needs a page to inspect. Pass --url or set APP_URL.", file=sys.stderr)
        return 2
    chrome_exe = find_chrome_executable()
    if not (os.path.exists(chrome_exe) or shutil.which(chrome_exe)):
        print("[CDP] Error: no Chrome/Chromium/Edge found. Set CHROME_BIN to the browser executable.", file=sys.stderr)
        return 1
    width, height = args.viewport
    with tempfile.TemporaryDirectory(prefix="agy_cdp_", ignore_cleanup_errors=True) as tmp_profile:
        cmd = [
            chrome_exe, "--headless=new",
            # Port 0 = OS picks a free port (avoids clashing with Node's 9229 or a user's 9222).
            f"--remote-debugging-port={args.port}",
            f"--user-data-dir={tmp_profile}", f"--window-size={width},{height}",
            "--autoplay-policy=no-user-gesture-required", "--disable-gpu", "--disable-dev-shm-usage", "--no-sandbox",
            "--no-first-run", "--no-default-browser-check", "about:blank",
        ]
        if os.environ.get("CI_SIMULATE_CHROME"):
            cmd.insert(2, "--disable-extensions")
            await asyncio.sleep(float(os.environ.get("CI_SIMULATE_CHROME_DELAY", "0") or 0))
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            active = await read_port_file(Path(tmp_profile))
            if not active:
                print("[CDP] Error: headless browser did not expose a debugging endpoint.", file=sys.stderr)
                return 1
            port, ws_path = active
            return await attach_and_run(f"ws://127.0.0.1:{port}{ws_path}", args, viewport=(width, height))
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

async def main_async(args) -> int:
    if not args.headless:
        live_result = await run_live(args)
        if live_result is not None:
            return live_result
    return await run_headless(args)

def main():
    parser = build_parser()
    args = parser.parse_args()
    _resolve_eval_arg(parser, args)
    args.target_url = args.url or os.getenv("APP_URL", "")
    sys.exit(asyncio.run(main_async(args)))

if __name__ == "__main__":
    main()
