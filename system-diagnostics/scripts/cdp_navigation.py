"""Deterministic page-load waiting and eval retry helpers for ``cdp_inspect``.

Fixes the race where a freshly created tab is evaluated before its navigation
commits (``Execution context was destroyed`` on slow runners).
"""
from __future__ import annotations

import asyncio
import sys

RETRYABLE = ("Execution context was destroyed", "Cannot find context", "Inspected target navigated")
READY_JS = "(() => ({ready: document.readyState === 'complete', href: location.href}))()"


def is_retryable(exc: BaseException) -> bool:
    return any(marker in str(exc) for marker in RETRYABLE)


async def wait_for_load(cdp, session_id, target_url: str = "", timeout: float = 10.0, interval: float = 0.1) -> bool:
    """Poll until the document is complete and has left the initial about:blank.

    Never raises: returns False (with a stderr note) on timeout so callers proceed.
    """
    wants_blank = (target_url or "").startswith("about:")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        try:
            res = await cdp.send(
                "Runtime.evaluate",
                {"expression": READY_JS, "returnByValue": True},
                session_id=session_id,
            )
            value = res.get("result", {}).get("value") or {}
            if value.get("ready") and (wants_blank or value.get("href") != "about:blank"):
                return True
        except Exception as exc:  # context churn while navigating is expected
            if not is_retryable(exc):
                raise
        await asyncio.sleep(interval)
    print(f"[CDP] Warning: page load not confirmed within {timeout:g}s; continuing.", file=sys.stderr)
    return False


async def evaluate_with_retry(evaluate_fn, cdp, session_id, expression: str, retries: int = 1):
    """Call ``evaluate_fn`` and retry only on navigation-induced context loss."""
    for attempt in range(retries + 1):
        try:
            return await evaluate_fn(cdp, session_id, expression)
        except Exception as exc:
            if attempt >= retries or not is_retryable(exc):
                raise
            await asyncio.sleep(0.3)
