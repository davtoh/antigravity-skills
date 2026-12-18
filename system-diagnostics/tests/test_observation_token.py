#!/usr/bin/env python3
"""Opt-in store token: foreign pages are refused, the right token works anywhere, default stays open."""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _obs_stub as stub
import observation_assets
import observation_pull as pull
import observation_routes as R
import observation_store as store
import observation_token as T
import observation_verify as verify

ENV_TOKEN = {**stub.ENV_ON, T.REQUIRE_ENV: "1"}
FOREIGN = {"Origin": "https://evil.example", "Content-Type": "application/json"}
NOTE = json.dumps({"kind": "note", "message": "planted"}).encode()
STORE_CALLS = (
    ("GET", "/observations", b""), ("GET", "/observations/export", b""), ("GET", "/observations/OBS-001", b""),
    ("POST", "/observation", NOTE), ("POST", "/observations/import", b'{"observations":[]}'),
    ("PATCH", "/observations/OBS-001", b'{"message":"changed"}'), ("DELETE", "/observations/OBS-001", b""),
    ("POST", "/observations/OBS-001/screenshot", b"{}"), ("DELETE", "/observations/OBS-001/screenshot/1", b""),
    ("GET", "/unknown", b""),
)


class TokenBase(unittest.TestCase):
    def setUp(self):
        self.ws = Path(tempfile.mkdtemp(prefix="obs_token_")).resolve()
        self.addCleanup(shutil.rmtree, self.ws, ignore_errors=True)
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in (T.REQUIRE_ENV, T.CLIENT_ENV):
            os.environ.pop(name, None)
        store.add_observation(self.ws, {"kind": "note", "message": "mine"})

    def call(self, method, path, body=b"", headers=None, env=ENV_TOKEN):
        return R.handle(method, path, "", headers or {}, "127.0.0.1", body, self.ws, env)


class TestRoutes(TokenBase):
    def test_foreign_page_without_or_with_wrong_token_is_refused_and_changes_nothing(self):
        before = store.load_catalog(self.ws)
        secret = T.load_or_create(self.ws)
        for bad in ({}, {T.HEADER: ""}, {T.HEADER: "wrong"}, {T.HEADER: "ñ"}, {T.HEADER: secret[:-1]}):
            for method, path, body in STORE_CALLS:
                with self.subTest(method=method, path=path, bad=bad):
                    status, headers, payload = self.call(method, path, body, {**FOREIGN, **bad})
                    self.assertEqual((status, json.loads(payload)["error"]), (401, "unauthorized"))
                    self.assertEqual(headers["X-Diagnostics-Contract"], "1")
                    self.assertNotIn(secret, payload.decode())
        self.assertEqual(store.load_catalog(self.ws), before)

    def test_correct_token_works_from_any_origin(self):
        headers = {**FOREIGN, T.HEADER.lower(): T.load_or_create(self.ws)}
        self.assertEqual(self.call("GET", "/observations", headers=headers)[0], 200)
        self.assertEqual(self.call("POST", "/observation", NOTE, headers)[0], 201)
        self.assertEqual(self.call("PATCH", "/observations/OBS-001", b'{"message":"edited"}', headers)[0], 200)
        self.assertEqual(self.call("DELETE", "/observations/OBS-001", headers=headers)[0], 200)

    def test_health_and_hud_stay_open_and_never_contain_the_token(self):
        secret = T.load_or_create(self.ws)
        for path in R.OPEN_PATHS:
            status, headers, payload = self.call("GET", path)
            self.assertEqual(status, 200)
            self.assertNotIn(secret, payload.decode() + json.dumps(headers))

    def test_default_off_needs_no_token_and_creates_no_secret(self):
        self.assertEqual(self.call("GET", "/observations", env=stub.ENV_ON)[0], 200)
        self.assertEqual(self.call("POST", "/observation", NOTE, FOREIGN, env=stub.ENV_ON)[0], 201)
        self.assertFalse((self.ws / ".diagnostics" / T.TOKEN_NAME).exists())

    def test_loopback_gate_still_applies_with_the_right_token(self):
        res = R.handle("GET", "/observations", "", {T.HEADER: T.load_or_create(self.ws)}, "10.0.0.5", b"", self.ws, ENV_TOKEN)
        self.assertEqual(res[0], 403)


class TestSecret(TokenBase):
    def test_secret_survives_a_restart(self):
        first = T.load_or_create(self.ws)
        self.assertGreaterEqual(len(first), 40)
        code = "import sys, pathlib, observation_token as T; print(T.load_or_create(pathlib.Path(sys.argv[1])))"
        out = subprocess.run([sys.executable, "-c", code, str(self.ws)], cwd=stub.SCRIPTS_DIR,
                             capture_output=True, text=True, check=True, timeout=60)
        self.assertEqual(out.stdout.strip(), first)

    def test_empty_file_is_replaced_never_accepted(self):
        path = self.ws / ".diagnostics" / T.TOKEN_NAME
        path.write_text("\n", encoding="utf-8")
        self.assertEqual(self.call("GET", "/observations", headers={T.HEADER: ""})[0], 401)
        self.assertTrue(path.read_text(encoding="utf-8").strip())

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_file_is_owner_only_and_ignored(self):
        T.load_or_create(self.ws)
        mode = stat.S_IMODE((self.ws / ".diagnostics" / T.TOKEN_NAME).stat().st_mode)
        self.assertEqual(mode, 0o600)
        ignored = (self.ws / ".diagnostics" / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("*", ignored)


class TestClients(TokenBase):
    def setUp(self):
        super().setUp()
        self.local = Path(tempfile.mkdtemp(prefix="obs_token_local_")).resolve()
        self.addCleanup(shutil.rmtree, self.local, ignore_errors=True)

    def test_pull_with_token_env_and_without(self):
        secret = T.load_or_create(self.ws)
        with stub.StubServer(self.ws, env=ENV_TOKEN) as srv:
            with self.assertRaisesRegex(pull.PullError, "401.*--token"):
                pull.pull(self.local, srv.url)
            self.assertEqual(pull.pull(self.local, srv.url, token=secret)["new"], 1)
            with mock.patch.dict(os.environ, {T.CLIENT_ENV: secret}):
                self.assertEqual(pull.pull(self.local, srv.url)["unchanged"], 1)

    def test_verify_connector_with_token_proves_enforcement(self):
        secret = T.load_or_create(self.ws)
        with stub.StubServer(self.ws, env=ENV_TOKEN) as srv:
            results = verify.run(srv.url, token=secret)
            self.assertFalse(verify.passed(verify.run(srv.url)))
        self.assertEqual([r for r in results if r["result"] == "FAIL"], [])
        self.assertIn({"check": "no token -> 401", "result": "PASS", "detail": ""}, results)

    def test_verify_connector_fails_an_open_store_when_a_token_is_expected(self):
        with stub.StubServer(self.ws) as srv:
            results = {r["check"]: r["result"] for r in verify.run(srv.url, token="anything")}
        self.assertEqual(results["no token -> 401"], "FAIL")


HUD_DRIVER = r"""
const vm = require('vm'), fs = require('fs'), calls = [];
let status = 200;
const el = () => ({ style: {}, children: [], addEventListener() {}, setAttribute() {}, getAttribute: () => null,
  appendChild() {}, querySelector: () => null, querySelectorAll: () => [] });
const doc = Object.assign(el(), { documentElement: el(), body: el(), createElement: el, removeEventListener() {} });
const win = { __FRONTIER_DEBUG__: true, document: doc, location: { pathname: '/', href: 'http://x.test/', origin: 'http://x.test' },
  console: { error() {} }, history: { pushState() {}, replaceState() {} }, URL, addEventListener() {}, removeEventListener() {},
  fetch: (u, o) => { calls.push(o.headers); return Promise.resolve({ status, json: () => Promise.resolve({ message: 'server text' }) }); } };
vm.runInNewContext(fs.readFileSync(process.argv[2], 'utf8'), { window: win });
const H = win.__FRONTIER_HUD__;
(async () => {
  calls.length = 0;
  await H.listObservations();
  win.__FRONTIER_OBS_TOKEN__ = 'tok';
  await H.listObservations(); await H.getObservation('a'); await H.post({}); await H.patchObservation('a', {});
  await H.deleteObservation('a'); await H.deleteShot('a', 1);
  status = 401;
  const denied = await H.listObservations();
  console.log(JSON.stringify({ sent: calls.map(h => h['X-Frontier-Obs-Token'] || null), denied }));
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class TestHud(TokenBase):
    def test_hud_sends_the_token_and_explains_a_401(self):
        (self.ws / "hud.js").write_text(observation_assets.hud_bundle(), encoding="utf-8")
        (self.ws / "driver.js").write_text(HUD_DRIVER, encoding="utf-8")
        out = subprocess.run(["node", str(self.ws / "driver.js"), str(self.ws / "hud.js")],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout)
        self.assertEqual(res["sent"], [None] + ["tok"] * 7)
        self.assertEqual(res["denied"]["http"], 401)
        self.assertIn("window.__FRONTIER_OBS_TOKEN__", res["denied"]["message"])


if __name__ == "__main__":
    unittest.main()
