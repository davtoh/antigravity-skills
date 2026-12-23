#!/usr/bin/env python3
"""A socket close that never finishes cannot hang ``cdp_transport``; the product keeps its short CDP timeout, and the
Chrome-test helper (``_cdp_page``) waits longer, always closes its session and releases its servers. No Chrome, no ports."""

import asyncio
import inspect
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR.parent / "scripts"))
sys.path.insert(0, str(TESTS_DIR))

import _cdp_page  # noqa: E402
import cdp_transport  # noqa: E402
from cdp_transport import CDPSession, StdlibWSClient  # noqa: E402
from test_cdp_transport import build_raw_frame  # noqa: E402


def hanging_writer(error: BaseException | None = None) -> MagicMock:
    """Writer whose ``wait_closed`` never returns (or raises ``error``), as on a Windows peer that never acks the close."""
    async def wait_closed():
        if error:
            raise error
        await asyncio.Event().wait()
    writer = MagicMock()
    writer.drain = AsyncMock()
    writer.wait_closed = wait_closed
    return writer


class BoundedClose(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(cdp_transport, "CLOSE_WAIT_S", 0.05)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _within_a_second(self, coro):
        start = time.monotonic()
        result = asyncio.run(asyncio.wait_for(coro, timeout=5))
        self.assertLess(time.monotonic() - start, 1.0)
        return result

    def test_close_returns_when_the_peer_never_finishes(self):
        writer = hanging_writer()
        client = StdlibWSClient(reader=MagicMock(), writer=writer)
        self._within_a_second(client.close())
        self.assertTrue(client._closed)
        writer.close.assert_called_once()

    def test_close_frame_from_the_peer_raises_without_hanging(self):
        async def run():
            reader = asyncio.StreamReader()
            reader.feed_data(build_raw_frame(opcode=0x8, payload=b""))
            with self.assertRaises(ConnectionResetError):
                await StdlibWSClient(reader=reader, writer=hanging_writer()).recv(timeout=2.0)
        self._within_a_second(run())

    def test_rejected_upgrade_raises_without_hanging(self):
        async def run():
            reader = asyncio.StreamReader()
            reader.feed_data(b"HTTP/1.1 403 Forbidden\r\n\r\n")
            with patch("asyncio.open_connection", return_value=(reader, hanging_writer())):
                with self.assertRaises(ConnectionError):
                    await StdlibWSClient.connect("ws://127.0.0.1:9222/devtools/page/1", timeout=2.0)
        self._within_a_second(run())

    def test_socket_error_while_closing_is_swallowed(self):
        client = StdlibWSClient(reader=MagicMock(), writer=hanging_writer(ConnectionResetError(10054, "reset")))
        self._within_a_second(client.close())
        self.assertTrue(client._closed)


class Timeouts(unittest.TestCase):
    def test_product_default_stays_short(self):
        default = inspect.signature(CDPSession.send).parameters["timeout"].default
        self.assertEqual(default, cdp_transport.DEFAULT_SEND_TIMEOUT_S)
        self.assertLessEqual(default, 15.0, "raise the timeout in the slow tests, not for every live CDP caller")

    def test_test_session_waits_longer_unless_a_call_says_otherwise(self):
        async def run():
            with patch.object(CDPSession, "send", new_callable=AsyncMock) as parent:
                session = _cdp_page.SlowCDPSession(ws=None)
                await session.send("Page.enable")
                await session.send("Page.navigate", {"url": "x"}, None, 5.0)
            return [c.args for c in parent.await_args_list]
        self.assertEqual(asyncio.run(run()), [("Page.enable", None, None, _cdp_page.CDP_TEST_TIMEOUT_S),
                                              ("Page.navigate", {"url": "x"}, None, 5.0)])


class PageHelper(unittest.TestCase):
    def _fake_ws(self):
        ws = MagicMock()
        ws.__aenter__ = AsyncMock(return_value=ws)
        ws.__aexit__ = AsyncMock(return_value=False)
        ws.sent = []
        ws.send = AsyncMock(side_effect=lambda text: ws.sent.append(json.loads(text)))
        ws.recv = AsyncMock(side_effect=lambda *_, **__: json.dumps({"id": ws.sent[-1]["id"], "result": {}}))
        return ws

    def _patched(self, ws):
        return (patch.object(_cdp_page, "page_ws_url", return_value="ws://page"),
                patch.object(_cdp_page, "connect_ws", new=AsyncMock(return_value=ws)))

    def test_run_on_page_passes_the_session_and_args_and_closes_it(self):
        ws = self._fake_ws()
        url, connect = self._patched(ws)

        async def probe(cdp, a, b):
            self.assertIsInstance(cdp, _cdp_page.SlowCDPSession)
            self.assertIs(cdp.ws, ws)
            self.assertEqual([(m["method"], m["params"]) for m in ws.sent], [("Emulation.setFocusEmulationEnabled", {"enabled": True})],
                             "the page must count as visible before the probe starts")
            return a + b
        with url, connect:
            self.assertEqual(_cdp_page.run_on_page(9222, probe, 1, 2), 3)
        ws.__aexit__.assert_awaited_once()

    def test_session_is_closed_when_the_probe_fails(self):
        ws = self._fake_ws()
        url, connect = self._patched(ws)

        async def probe(cdp):
            raise TimeoutError("slow runner")
        with url, connect, self.assertRaises(TimeoutError):
            _cdp_page.run_on_page(9222, probe)
        ws.__aexit__.assert_awaited_once()

    def test_stop_servers_releases_every_listening_socket(self):
        servers = [MagicMock(), MagicMock()]
        _cdp_page.stop_servers(*servers)
        for srv in servers:
            srv.shutdown.assert_called_once_with()
            srv.server_close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
