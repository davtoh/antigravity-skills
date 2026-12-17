#!/usr/bin/env python3
"""`observations request-capture` against the stub server: captured, denied, expired, refused, server down."""

import argparse
import base64
import contextlib
import io
import itertools
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
TESTS_DIR = Path(__file__).resolve().parent
for _d in (SCRIPTS_DIR, TESTS_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import _obs_stub as stub
import observation_cli as CLI
import observation_cli_request as C
import observation_requests as Q
import observation_screenshots as SS
import observation_store as S

PNG = SS.PNG_MAGIC + b"\x00" * 32


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _CliCase(unittest.TestCase):
    """One observation picked on `div.a`, no real sleeps, and a helper that runs the handler."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve()
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "shot me", "selector": "div.a",
                                                  "page_path": "/app/course"})
        patcher = mock.patch.object(C, "POLL_S", 0)
        patcher.start()
        self.addCleanup(patcher.stop)

    def args(self, url, **kw):
        base = dict(obs_id=[self.obs["id"]], obs_ids=[], selector="", full=False, note=None, url=url,
                    allow_remote=False, timeout=5.0, token=None, json=False)
        base.update(kw)
        return argparse.Namespace(**base)

    def run_cli(self, url, **kw):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = C.HANDLERS["request-capture"](self.ws, self.args(url, **kw))
        return rc, buf.getvalue()

    def hud(self, outcome):
        """A stub override that plays the HUD: on the first poll it claims (if captured) and completes."""
        def override(method, rel, query, hdrs, body, default):
            pending = Q.next_pending(self.ws)[1]["request"]
            if method == "GET" and pending and rel == f"/capture-requests/{pending['request_id']}":
                rid = pending["request_id"]
                if outcome == "captured":
                    Q.claim(self.ws, rid)
                    shot = SS.attach(self.ws, self.obs["id"], {"png": base64.b64encode(PNG).decode("ascii"), "tier": 1})
                    Q.complete(self.ws, rid, {"outcome": "captured", "shot": {"n": shot["n"], "tier": 1}})
                else:
                    Q.complete(self.ws, rid, {"outcome": outcome})
            return None
        return override


class TestOutcomes(_CliCase):
    def test_captured_exits_0(self):
        with stub.StubServer(self.ws, override=self.hud("captured")) as srv:
            rc, out = self.run_cli(srv.url, note="check the header")
        self.assertEqual(rc, 0, out)
        self.assertIn("queued REQ-", out)
        self.assertIn("div.a", out)
        self.assertRegex(out, rf"captured {self.obs['id']} shot \d+ \(tier 1\)")
        self.assertEqual(len(S.get_observation(self.ws, self.obs["id"])["screenshots"]), 1)

    def test_denied_exits_3_and_json_prints_the_record(self):
        with stub.StubServer(self.ws, override=self.hud("denied")) as srv:
            rc, out = self.run_cli(srv.url, json=True, full=True)
        rec = json.loads(out)
        self.assertEqual((rc, rec["status"], rec["full"], rec["obs_id"]), (3, "denied", True, self.obs["id"]))

    def test_expired_exits_3(self):
        clock = itertools.count(1_000_000.0, 100.0)
        with mock.patch.object(Q, "_clock", lambda: next(clock)), stub.StubServer(self.ws) as srv:
            rc, out = self.run_cli(srv.url)
        self.assertEqual(rc, 3, out)
        self.assertIn("expired", out)
        self.assertRegex(out, rf"expired {self.obs['id']} \[REQ-[0-9a-f]{{8}}\]: \S")

    def test_refused_at_the_shot_cap_exits_3(self):
        for _ in range(SS.MAX_SCREENSHOTS):
            SS.attach(self.ws, self.obs["id"], {"png": base64.b64encode(PNG).decode("ascii"), "tier": 1})
        with stub.StubServer(self.ws) as srv:
            rc, out = self.run_cli(srv.url)
        self.assertEqual(rc, 3, out)
        self.assertIn(f"refused {self.obs['id']}", out)
        self.assertIn("never deletes", out)

    def test_server_down_exits_1(self):
        rc, out = self.run_cli(f"http://127.0.0.1:{_free_port()}")
        self.assertEqual(rc, 1)
        self.assertIn("cannot reach", out)


class TestRefusals(_CliCase):
    def test_usage_errors_exit_2_without_a_request(self):
        for kw, needle in (({"selector": "#x", "full": True}, "not both"), ({"url": None}, "--url is required"),
                           ({"obs_id": []}, "exactly one"), ({"url": "http://10.0.0.1:1"}, "non-loopback")):
            url = kw.pop("url", "http://127.0.0.1:1")
            rc, out = self.run_cli(url, **kw)
            self.assertEqual(rc, 2, kw)
            self.assertIn(needle, out)
        self.assertFalse((self.ws / ".diagnostics" / Q.FILE_NAME).exists())

    def test_second_request_while_one_is_pending_is_not_queued(self):
        Q.create(self.ws, {"obs_id": self.obs["id"]})
        with stub.StubServer(self.ws) as srv:
            rc, out = self.run_cli(srv.url)
        self.assertEqual(rc, 1)
        self.assertIn("request_pending", out)

    def test_unknown_observation_and_token_denied(self):
        with stub.StubServer(self.ws) as srv:
            rc, out = self.run_cli(srv.url, obs_id=["OBS-999"])
            self.assertEqual((rc, "not_found" in out), (1, True))
        with stub.StubServer(self.ws, env={**stub.ENV_ON, "FRONTIER_OBS_REQUIRE_TOKEN": "1"}) as srv:
            rc, out = self.run_cli(srv.url)
        self.assertEqual((rc, "401" in out), (1, True))

    def test_poll_gives_up_after_repeated_drops(self):
        calls = []

        def flaky(method, url, timeout, token, body=None):
            calls.append(method)
            if method == "POST":
                return 201, {"request_id": "REQ-00000000", "status": "pending", "targets": ["div.a"]}
            raise C.RequestError("cannot reach it")
        with mock.patch.object(C, "_call", flaky):
            rc, out = self.run_cli("http://127.0.0.1:1")
        self.assertEqual((rc, calls.count("GET")), (1, C.MAX_MISSES))


    def test_a_reply_that_is_not_a_request_record_is_an_error(self):
        def odd(method, url, timeout, token, body=None):
            if method == "POST":
                return 201, {"request_id": "REQ-00000000", "status": "pending"}
            return 200, {}
        with mock.patch.object(C, "_call", odd):
            rc, out = self.run_cli("http://127.0.0.1:1")
        self.assertEqual(rc, 1)
        self.assertIn("not return a capture request record", out)
        with mock.patch.object(C, "_call", lambda *a, **k: (201, {})):
            rc, out = self.run_cli("http://127.0.0.1:1")
        self.assertEqual(rc, 1)
        self.assertIn("without a request_id", out)


class TestWiring(unittest.TestCase):
    def test_parser_accepts_request_capture(self):
        p = argparse.ArgumentParser()
        CLI.register_parser(p.add_subparsers())
        a = p.parse_args(["observations", "request-capture", "--id", "OBS-001", "--selector", "#x",
                          "--note", "n", "--url", "http://127.0.0.1:9"])
        self.assertEqual((a.action, a.obs_id, a.selector, a.note), ("request-capture", ["OBS-001"], "#x", "n"))
        self.assertIn("request-capture", CLI.ACTIONS)


if __name__ == "__main__":
    unittest.main()
