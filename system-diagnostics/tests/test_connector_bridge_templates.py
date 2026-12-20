"""Direct tests for connector_bridge_common.py and connector_templates_obs.py."""
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import connector_bridge_common as common
import connector_templates_obs as tpl


class BridgeCommonTests(unittest.TestCase):
    def test_bootstrap_is_valid_python_with_placeholder(self):
        compile(common.BOOTSTRAP_SRC, "<bootstrap>", "exec")
        self.assertTrue(common.PLACEHOLDER.startswith("#"))
        self.assertIn("SYSTEM_DIAGNOSTICS_DIR", common.BOOTSTRAP_SRC)
        self.assertIn("trace_recorder.py", common.BOOTSTRAP_SRC)


class ObservationTemplateTests(unittest.TestCase):
    def test_each_framework_block_compiles(self):
        for fw in ("fastapi", "flask", "django", "generic"):
            block = tpl.observation_block(fw)
            compile(block, f"<{fw}>", "exec")
            self.assertIn("register_observation_routes", block)
            self.assertTrue(block.startswith(tpl.COMMON))

    def test_unknown_framework_and_case(self):
        self.assertEqual(tpl.observation_block("Django"), tpl.COMMON + tpl.ADAPTERS["django"])
        self.assertEqual(tpl.observation_block("UnknownFW"), tpl.COMMON + tpl.ADAPTERS["generic"])
        self.assertEqual(tpl.observation_block("FastAPI"), tpl.COMMON + tpl.ADAPTERS["fastapi"])

    def test_max_body_read_is_route_aware(self):
        ns: dict = {}
        exec(tpl.observation_block("generic"), ns)
        fn = ns["_max_body_read"]
        shot_cap = 8 * 1024 * 1024 + 1
        default_cap = 65537
        self.assertEqual(fn("POST", "/observations/OBS-001/screenshot"), shot_cap)
        self.assertEqual(fn("post", "observations/OBS-001/screenshot/"), shot_cap)
        self.assertEqual(fn("GET", "/observations/OBS-001/screenshot"), default_cap)
        self.assertEqual(fn("POST", "/observation"), default_cap)
        self.assertEqual(fn("POST", "/observations/OBS-001"), default_cap)
        self.assertEqual(fn("POST", "/observations//screenshot"), default_cap)
        self.assertEqual(fn("POST", "/observations/a/b/screenshot"), default_cap)
        self.assertEqual(fn("POST", "/observations/screenshot"), default_cap)

    def test_generated_adapter_degrades_without_engine(self):
        ns: dict = {}
        exec(tpl.observation_block("generic"), ns)
        self.assertIsNone(ns["_obs"]) if "observation_routes" not in sys.modules else None
        if ns["_obs"] is None:
            self.assertFalse(ns["register_observation_routes"]())
            status, _h, body = ns["handle_diagnostics_request"]("GET", "/x", "", {}, "127.0.0.1")
            self.assertEqual(status, 404)
            self.assertIn(b"engine unavailable", body)

    def test_django_adapter_contract_with_minimal_stub(self):
        class FakeHttpResponse:
            def __init__(self, content=b"", status=200):
                self.content = content
                self.status_code = status
                self.headers = {}

            def __setitem__(self, k, v):
                self.headers[k] = v

            def __getitem__(self, k):
                return self.headers[k]

        django_mod = types.ModuleType("django")
        http_mod = types.ModuleType("django.http")
        http_mod.HttpResponse = FakeHttpResponse
        urls_mod = types.ModuleType("django.urls")
        urls_mod.re_path = lambda pattern, view, name=None: (pattern, view, name)
        ns: dict = {}
        exec(tpl.observation_block("django"), ns)
        view = ns["django_diagnostics_view"]
        self.assertTrue(getattr(view, "csrf_exempt", False))
        ws = Path(tempfile.mkdtemp(prefix="sysdiag_dj_")).resolve()
        try:
            env = {"FRONTIER_DEBUG_OBSERVATIONS": "1"}
            fake_mods = {"django": django_mod, "django.http": http_mod, "django.urls": urls_mod}
            with mock.patch.dict("os.environ", env), mock.patch.dict(sys.modules, fake_mods):
                # GET /health
                req = types.SimpleNamespace(method="GET", META={"REMOTE_ADDR": "127.0.0.1", "QUERY_STRING": ""}, headers={})
                res = view(req, rest="health", workspace_root=ws)
                self.assertEqual((res.status_code, res["X-Diagnostics-Contract"]), (200, "1"))

                # POST /observation?dry_run=1
                payload = json.dumps({"kind": "note", "message": "django stub"}).encode("utf-8")
                req_post = types.SimpleNamespace(
                    method="POST",
                    META={"REMOTE_ADDR": "127.0.0.1", "QUERY_STRING": "dry_run=1", "CONTENT_LENGTH": str(len(payload))},
                    headers={"Content-Type": "application/json"},
                    body=payload,
                )
                res_post = view(req_post, rest="observation", workspace_root=ws)
                self.assertEqual((res_post.status_code, res_post["X-Diagnostics-Contract"]), (200, "1"))
                self.assertTrue(json.loads(res_post.content)["dry_run"])

                # Oversize normal POST /observation returns 413 with capped read
                seen_limits = []

                def reader(n):
                    seen_limits.append(n)
                    return b" " * min(n, 70000)

                req_big = types.SimpleNamespace(
                    method="POST",
                    META={"REMOTE_ADDR": "127.0.0.1", "QUERY_STRING": ""},
                    headers={"Content-Type": "application/json"},
                    read=reader,
                )
                res_big = view(req_big, rest="observation", workspace_root=ws)
                self.assertEqual(res_big.status_code, 413)
                self.assertEqual(seen_limits, [65537])

                # Screenshot route requests 8 MiB + 1 cap
                seen_limits.clear()
                req_shot = types.SimpleNamespace(
                    method="POST",
                    META={"REMOTE_ADDR": "127.0.0.1", "QUERY_STRING": ""},
                    headers={"Content-Type": "application/json"},
                    read=lambda n: (seen_limits.append(n) or b"{}"),
                )
                view(req_shot, rest="observations/OBS-001/screenshot", workspace_root=ws)
                self.assertEqual(seen_limits, [8 * 1024 * 1024 + 1])

                # Remote caller gets 403 and body is never read
                seen_limits.clear()
                req_remote = types.SimpleNamespace(
                    method="POST",
                    META={"REMOTE_ADDR": "8.8.8.8", "QUERY_STRING": ""},
                    headers={"Content-Type": "application/json"},
                    read=lambda n: (seen_limits.append(n) or b"{}"),
                )
                res_remote = view(req_remote, rest="health", workspace_root=ws)
                self.assertEqual((res_remote.status_code, res_remote["X-Diagnostics-Contract"]), (403, "1"))
                self.assertEqual(seen_limits, [])

                # URL patterns omit trailing slash
                patterns = ns["get_diagnostics_urlpatterns"](workspace_root=ws)
                self.assertEqual(len(patterns), 1)
                self.assertEqual(patterns[0][0], r"^api/diagnostics/(?P<rest>.*)$")
        finally:
            shutil.rmtree(ws, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
