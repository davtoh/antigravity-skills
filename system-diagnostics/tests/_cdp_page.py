"""Shared CDP page helpers for the Chrome-gated tests: one session per probe, always closed, with a test-only timeout.

Windows CI runners can be several times slower than a laptop, so CDP calls here wait ``CDP_TEST_TIMEOUT_S``.
The product default (``cdp_transport.DEFAULT_SEND_TIMEOUT_S``) stays short so a stuck live Chrome fails fast.
"""

import asyncio
import contextlib
import json
import sys
import urllib.request
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from cdp_transport import CDPSession, connect_ws  # noqa: E402

CDP_TEST_TIMEOUT_S = 60.0


class SlowCDPSession(CDPSession):
    """A ``CDPSession`` whose calls wait ``CDP_TEST_TIMEOUT_S`` unless a call passes its own timeout."""

    async def send(self, method, params=None, session_id=None, timeout=CDP_TEST_TIMEOUT_S):
        return await super().send(method, params, session_id, timeout)


def page_ws_url(port: int) -> str:
    """WebSocket URL of the first page target of the Chrome debugging on ``port``, not one of Edge's own pop-ups (``edge://sync-...``)."""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=CDP_TEST_TIMEOUT_S) as res:
        tabs = json.load(res)
    return next(t for t in tabs if t["type"] == "page" and not t["url"].startswith("edge://"))["webSocketDebuggerUrl"]


@contextlib.asynccontextmanager
async def page_session(port: int):
    """``SlowCDPSession`` on the first page; its socket is closed on exit, also when the probe fails.

    The page counts as visible and focused for the whole session. On a busy machine Chrome can take its window for
    covered and report the page as hidden, and the HUD does not poll on a hidden page.
    """
    async with await connect_ws(page_ws_url(port)) as ws:
        cdp = SlowCDPSession(ws)
        await cdp.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        yield cdp


def run_on_page(port: int, probe, *args):
    """``asyncio.run(probe(cdp, *args))`` inside a ``page_session``; returns what the probe returns."""
    async def main():
        async with page_session(port) as cdp:
            return await probe(cdp, *args)
    return asyncio.run(main())


def stop_servers(*servers) -> None:
    """Stop each fixture HTTP server and release its listening socket (``shutdown`` alone leaves it open)."""
    for srv in servers:
        srv.shutdown()
        srv.server_close()
