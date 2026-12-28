#!/usr/bin/env python3
"""`/capture-requests`: agent-requested captures queue (OBS-017), limits D4, expiry, claim and complete."""

import base64
import json
import os
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
TESTS_DIR = Path(__file__).resolve().parent
for _d in (SCRIPTS_DIR, TESTS_DIR):
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

import _obs_stub as stub
import observation_requests as Q
import observation_routes as R
import observation_screenshots as SS
import observation_store as S
import observation_token as T

ENV = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
JSON_H = {"Content-Type": "application/json"}
PNG = SS.PNG_MAGIC + b"\x00" * 32


class _ReqCase(unittest.TestCase):
    """Temp workspace with one observation picked on `div.a`, a fake clock, and route helpers."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve()
        self.obs, _ = S.add_observation(self.ws, {"kind": "element", "message": "shot me", "selector": "div.a",
                                                  "page_path": "/app/course"})
        self.now = 1_000_000.0
        patcher = mock.patch.object(Q, "_clock", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, method, path, body=None, env=ENV, headers=None):
        raw = json.dumps(body).encode() if body is not None else b""
        st, _, out = R.handle(method, path, "", headers or JSON_H, "127.0.0.1", raw, self.ws, env)
        return st, json.loads(out)

    def create(self, **body):
        body.setdefault("obs_id", self.obs["id"])
        return self.call("POST", "/capture-requests", body)

    def add_shots(self, n):
        for _ in range(n):
            SS.attach(self.ws, self.obs["id"], {"png": base64.b64encode(PNG).decode("ascii"), "tier": 1})


class TestCreate(_ReqCase):
    def test_create_defaults_to_the_picked_element(self):
        st, req = self.create(note="check the header")
        self.assertEqual(st, 201)
        self.assertRegex(req["request_id"], r"^REQ-[0-9a-f]{8}$")
        self.assertEqual((req["obs_id"], req["page_path"], req["targets"], req["full"]),
                         (self.obs["id"], "/app/course", ["div.a"], False))
        self.assertEqual((req["status"], req["note"], req["expires_in"]), ("pending", "check the header", 120))

    def test_request_carries_the_site_of_its_observation(self):
        self.assertEqual(self.create()[1]["site"], "")  # logged without a site: unknown
        self.now += 200
        rec = {"kind": "note", "message": "on a", "page_path": "/app/course", "site": "https://A.example.test:443/x"}
        known, _ = S.add_observation(self.ws, rec)
        st, req = self.create(obs_id=known["id"], full=True)
        self.assertEqual((st, req["site"], req["page_path"]), (201, "https://a.example.test", "/app/course"))
        self.assertEqual(self.call("GET", "/capture-requests/next")[1]["request"]["site"], "https://a.example.test")

    def test_selector_or_full_but_not_both(self):
        self.assertEqual(self.create(selector="#x")[1]["targets"], ["#x"])
        self.now += 200
        st, req = self.create(full=True)
        self.assertEqual((st, req["targets"], req["full"]), (201, [], True))
        st, err = self.create(full=True, selector="#x")
        self.assertEqual((st, err["error"]), (400, "invalid_record"))

    def test_bad_bodies(self):
        for body in ({"obs_id": ""}, {"full": "yes"}, {"note": "n" * 501}):
            self.assertEqual(self.create(**body)[0], 400, body)
        st, err = self.call("POST", "/capture-requests", None, headers=JSON_H)
        self.assertEqual(st, 400)
        st, _, _ = R.handle("POST", "/capture-requests", "", {}, "127.0.0.1", b"{}", self.ws, ENV)
        self.assertEqual(st, 415)

    def test_unknown_observation_is_404(self):
        self.assertEqual(self.create(obs_id="OBS-999")[1]["error"], "not_found")

    def test_observation_without_a_pick_needs_selector_or_full(self):
        other, _ = S.add_observation(self.ws, {"kind": "note", "message": "no pick"})
        st, err = self.create(obs_id=other["id"])
        self.assertEqual((st, err["error"]), (400, "invalid_record"))
        self.assertEqual(self.create(obs_id=other["id"], full=True)[0], 201)


class TestLimits(_ReqCase):
    def test_one_live_request_at_a_time(self):
        first = self.create()[1]
        st, err = self.create()
        self.assertEqual((st, err["error"], err["request"]["request_id"]), (409, "request_pending", first["request_id"]))

    def test_five_per_minute(self):
        for _ in range(5):
            rid = self.create()[1]["request_id"]
            self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "denied"})
        st, err = self.create()
        self.assertEqual((st, err["error"]), (429, "rate_limited"))
        self.now += 61
        self.assertEqual(self.create()[0], 201)

    def test_shot_cap_refuses_at_create(self):
        self.add_shots(5)
        st, err = self.create()
        self.assertEqual((st, err["error"], err["request"]["status"]), (409, "shot_cap", "refused"))
        st, err = self.create()
        self.assertEqual((st, err["error"]), (409, "shot_cap"), "refused requests do not block, but the cap still applies")

    def test_shot_cap_refuses_at_claim_and_keeps_every_shot(self):
        rid = self.create()[1]["request_id"]
        self.add_shots(5)
        st, err = self.call("POST", f"/capture-requests/{rid}/claim")
        self.assertEqual((st, err["error"], err["request"]["status"]), (409, "shot_cap", "refused"))
        self.assertEqual(len(S.get_observation(self.ws, self.obs["id"])["screenshots"]), 5)


class TestLifecycle(_ReqCase):
    def test_next_claim_complete_captured(self):
        rid = self.create()[1]["request_id"]
        self.assertEqual(self.call("GET", "/capture-requests/next")[1]["request"]["request_id"], rid)
        self.assertEqual(self.call("POST", f"/capture-requests/{rid}/claim")[1]["status"], "claimed")
        self.assertIsNone(self.call("GET", "/capture-requests/next")[1]["request"], "claimed is not offered again")
        st, req = self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "captured", "shot": {"n": 1, "tier": 1}})
        self.assertEqual((st, req["status"], req["result"]["n"], req["expires_in"]), (200, "captured", 1, 0))
        self.assertEqual(self.call("GET", f"/capture-requests/{rid}")[1]["status"], "captured")

    def test_captured_needs_a_claim_and_a_shot(self):
        rid = self.create()[1]["request_id"]
        st, err = self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "captured", "shot": {"n": 1}})
        self.assertEqual((st, err["error"]), (409, "request_closed"))
        self.call("POST", f"/capture-requests/{rid}/claim")
        self.assertEqual(self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "captured"})[0], 400)
        self.assertEqual(self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "maybe"})[0], 400)
        for n in (0, True, "1"):
            body = {"outcome": "captured", "shot": {"n": n}}
            self.assertEqual(self.call("POST", f"/capture-requests/{rid}/complete", body)[0], 400, n)
        for bad_tier in (True, False, 0, 6, "3"):
            self.assertIsNone(Q._result("captured", {"shot": {"n": 1, "tier": bad_tier}})["tier"], bad_tier)

    def test_deny_then_closed(self):
        rid = self.create()[1]["request_id"]
        st, req = self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "denied"})
        self.assertEqual((st, req["status"], req["result"]["message"]), (200, "denied", "the user denied it"))
        for path in (f"/capture-requests/{rid}/claim", f"/capture-requests/{rid}/complete"):
            self.assertEqual(self.call("POST", path, {"outcome": "denied"})[1]["error"], "request_closed")

    def test_second_tab_claim_is_closed(self):
        rid = self.create()[1]["request_id"]
        self.call("POST", f"/capture-requests/{rid}/claim")
        self.assertEqual(self.call("POST", f"/capture-requests/{rid}/claim")[1]["error"], "request_closed")

    def test_unknown_request_and_route(self):
        self.assertEqual(self.call("GET", "/capture-requests/REQ-00000000")[0], 404)
        self.assertEqual(self.call("POST", "/capture-requests/REQ-00000000/claim")[0], 404)
        self.assertEqual(self.call("POST", "/capture-requests/REQ-1/other", {})[0], 404)
        self.assertEqual(self.call("GET", "/capture-requests/a/b")[0], 404)


class TestExpiry(_ReqCase):
    def test_pending_expires_after_two_minutes_and_unblocks(self):
        rid = self.create()[1]["request_id"]
        self.now += 119
        self.assertEqual(self.call("GET", f"/capture-requests/{rid}")[1]["status"], "pending")
        self.now += 1
        req = self.call("GET", f"/capture-requests/{rid}")[1]
        self.assertEqual((req["status"], req["result"]["message"]), ("expired", "nobody answered in time"))
        self.assertIsNone(self.call("GET", "/capture-requests/next")[1]["request"])
        self.assertEqual(self.create()[0], 201)

    def test_claimed_gets_grace_then_expires(self):
        rid = self.create()[1]["request_id"]
        self.now += 100
        self.call("POST", f"/capture-requests/{rid}/claim")
        self.now += 45
        req = self.call("GET", f"/capture-requests/{rid}")[1]
        self.assertEqual((req["status"], req["expires_in"]), ("claimed", 5), "expires_in counts the claim grace")
        self.now += 10
        self.assertEqual(self.call("GET", f"/capture-requests/{rid}")[1]["status"], "expired")
        st, err = self.call("POST", f"/capture-requests/{rid}/complete", {"outcome": "captured", "shot": {"n": 1}})
        self.assertEqual((st, err["error"]), (409, "request_closed"))

    def test_old_records_are_pruned(self):
        rid = self.create()[1]["request_id"]
        self.now += 601
        self.create()
        self.assertEqual(self.call("GET", f"/capture-requests/{rid}")[0], 404)

    def test_stale_lock_is_taken_over_and_no_temp_files_remain(self):
        lock = self.ws / ".diagnostics" / "capture_requests.lock"
        lock.parent.mkdir(exist_ok=True)
        lock.write_text("", encoding="utf-8")
        old = lock.stat().st_mtime - 10
        os.utime(lock, (old, old))
        self.assertEqual(self.create()[0], 201)
        left = sorted(p.name for p in lock.parent.iterdir() if p.name.startswith("capture_requests"))
        self.assertEqual(left, ["capture_requests.json"])

    def test_corrupt_file_reads_as_empty(self):
        (self.ws / ".diagnostics" / Q.FILE_NAME).write_text("{not json", encoding="utf-8")
        self.assertIsNone(self.call("GET", "/capture-requests/next")[1]["request"])
        self.assertEqual(self.create()[0], 201)


class TestGatesOverHttp(_ReqCase):
    def test_token_required_on_every_route(self):
        env = {**ENV, T.REQUIRE_ENV: "1"}
        rid = self.create()[1]["request_id"]
        for method, path in (("POST", "/capture-requests"), ("GET", "/capture-requests/next"),
                             ("GET", f"/capture-requests/{rid}"), ("POST", f"/capture-requests/{rid}/claim"),
                             ("POST", f"/capture-requests/{rid}/complete")):
            self.assertEqual(self.call(method, path, {}, env=env)[0], 401, path)
        hdrs = {**JSON_H, **T.client_headers(T.load_or_create(self.ws))}
        self.assertEqual(self.call("GET", "/capture-requests/next", env=env, headers=hdrs)[0], 200)

    def test_round_trip_through_the_stub_server(self):
        with stub.StubServer(self.ws) as srv:
            body = json.dumps({"obs_id": self.obs["id"], "full": True}).encode()
            req = urllib.request.Request(f"{srv.url}{stub.BASE}/capture-requests", body, JSON_H, method="POST")
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 201)
                rid = json.loads(resp.read())["request_id"]
            with urllib.request.urlopen(f"{srv.url}{stub.BASE}/capture-requests/next", timeout=5) as resp:
                self.assertEqual(json.loads(resp.read())["request"]["request_id"], rid)


if __name__ == "__main__":
    unittest.main()
