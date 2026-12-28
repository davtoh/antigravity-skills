#!/usr/bin/env python3
"""A store can import its own export (OBS-053): bundle and entry limits, by route and through each generated bridge."""

import asyncio
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
for folder in (TESTS_DIR, TESTS_DIR.parent / "scripts"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import observation_routes as R  # noqa: E402
import observation_store as S  # noqa: E402
from test_observation_bridge_routes import ENV_ON, JSON_H, LOCAL, load_bridge  # noqa: E402

BUNDLE_LIMIT = 8 * 1024 * 1024
RECORD_LIMIT = 65536
ENTRY_LIMIT = 1024 * 1024  # OBS-052: a stored entry grows over several requests
ENTRIES = 30
IMPORT = "observations/import"


def _fastapi_call(mod, rest: str, body: bytes, ws: Path):
    routes: dict = {}
    app = types.SimpleNamespace(api_route=lambda path, **kw: (lambda fn: routes.setdefault("f", fn)))
    fake, resp = types.ModuleType("fastapi"), types.ModuleType("fastapi.responses")
    fake.Request = object
    resp.Response = lambda content, status_code, headers: (status_code, content)

    async def stream():
        for start in range(0, len(body), 65536):
            yield body[start:start + 65536]

    req = types.SimpleNamespace(method="POST", url=types.SimpleNamespace(query=""), headers=JSON_H,
                                client=types.SimpleNamespace(host=LOCAL), stream=stream)
    with mock.patch.dict(sys.modules, {"fastapi": fake, "fastapi.responses": resp}):
        mod.register_observation_routes(app, ws)
        return asyncio.run(routes["f"](rest, req))


def _flask_call(mod, rest: str, body: bytes, ws: Path):
    views: list = []
    fake = types.ModuleType("flask")
    fake.request = types.SimpleNamespace(method="POST", query_string=b"", headers=JSON_H, remote_addr=LOCAL,
                                         stream=io.BytesIO(body))
    fake.Response = lambda payload, status, headers: (status, payload)
    app = types.SimpleNamespace(add_url_rule=lambda rule, endpoint, view, methods: views.append(view))
    with mock.patch.dict(sys.modules, {"flask": fake}):
        mod.register_observation_routes(app, ws)
        return views[0](rest)


class _DjangoResponse(dict):
    def __init__(self, content=b"", status=200):
        super().__init__()
        self.content, self.status_code = content, status


def _django_call(mod, rest: str, body: bytes, ws: Path):
    fake, http = types.ModuleType("django"), types.ModuleType("django.http")
    http.HttpResponse = _DjangoResponse
    req = types.SimpleNamespace(method="POST", META={"REMOTE_ADDR": LOCAL, "QUERY_STRING": ""}, headers=JSON_H,
                                read=io.BytesIO(body).read)
    with mock.patch.dict(sys.modules, {"django": fake, "django.http": http}):
        res = mod.django_diagnostics_view(req, rest=rest, workspace_root=ws)
    return res.status_code, res.content


BRIDGES = {"fastapi": _fastapi_call, "flask": _flask_call, "django": _django_call}


class ImportSizeCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="sysdiag_import_")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def workspace(self, name: str) -> Path:
        ws = self.root / name
        ws.mkdir()
        return ws

    def exported(self) -> bytes:
        """The export answer of a store that holds more than 64 KB."""
        source = self.workspace("source")
        for i in range(ENTRIES):
            S.add_observation(source, {"kind": "note", "message": f"note {i} " + "x" * 3000})
        status, _, body = R.handle("GET", "/observations/export", "", {}, LOCAL, b"", source, ENV_ON)
        self.assertEqual(status, 200)
        self.assertGreater(len(body), RECORD_LIMIT)
        return body

    def send(self, ws: Path, body: bytes, path: str = IMPORT):
        status, _, raw = R.handle("POST", "/" + path, "", JSON_H, LOCAL, body, ws, ENV_ON)
        return status, json.loads(raw)

    def stored(self, ws: Path) -> int:
        return len(S.list_observations(ws, status="all", limit=0))


class TestImportByRoute(ImportSizeCase):
    def test_own_export_over_64_kb_is_imported(self):
        target = self.workspace("target")
        status, res = self.send(target, self.exported())
        self.assertEqual((status, res.get("imported")), (200, ENTRIES), res)
        self.assertEqual(self.stored(target), ENTRIES)

    def test_bundle_size_boundary(self):
        target = self.workspace("target")
        bundle = b'{"observations": []}'
        self.assertEqual(self.send(target, bundle.ljust(BUNDLE_LIMIT))[0], 200)
        status, res = self.send(target, bundle.ljust(BUNDLE_LIMIT + 1))
        self.assertEqual((status, res["error"]), (413, "payload_too_large"))
        self.assertIn("import bundle", res["message"])
        self.assertIn(str(BUNDLE_LIMIT), res["message"])

    def test_one_large_entry_is_named_and_nothing_is_saved(self):
        big = {"kind": "note", "message": "big", "attrs": {"text": "x" * ENTRY_LIMIT}}
        for entry, name in (({**big, "id": "OBS-007"}, "OBS-007"), (big, "index 1")):
            with self.subTest(name=name):
                target = self.workspace("target " + name)
                bundle = {"observations": [{"kind": "note", "message": "fine", "id": "OBS-001"}, entry]}
                status, res = self.send(target, json.dumps(bundle).encode())
                self.assertEqual((status, res["error"]), (400, "invalid_record"))
                self.assertIn(name, res["message"])
                self.assertIn(str(ENTRY_LIMIT), res["message"])
                self.assertEqual(self.stored(target), 0)

    def test_item_limit(self):
        for count, expected in ((201, 200), (5001, 400)):
            with self.subTest(count=count):
                items = [{"kind": "note", "message": f"note {'ab'[i % 2]} {i}"} for i in range(count)]
                status, res = self.send(self.workspace(f"t{count}"), json.dumps({"observations": items}).encode())
                self.assertEqual(status, expected, res)
        self.assertIn("5000", res["message"])

    def test_single_record_routes_keep_64_kb(self):
        ws = self.workspace("target")
        S.add_observation(ws, {"kind": "note", "message": "seed"})
        body = b" " * (65 * 1024)
        self.assertEqual(self.send(ws, body, "observation")[0], 413)
        self.assertEqual(R.handle("PATCH", "/observations/OBS-001", "", JSON_H, LOCAL, body, ws, ENV_ON)[0], 413)


class TestImportByBridge(ImportSizeCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict("os.environ", ENV_ON)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_bridge_imports_and_keeps_its_caps(self):
        body = self.exported()
        for fw, call in BRIDGES.items():
            with self.subTest(framework=fw):
                target = self.workspace(fw)
                mod = load_bridge(target, fw)
                status, raw = call(mod, IMPORT, body, target)
                self.assertEqual((status, json.loads(raw).get("imported")), (200, ENTRIES), raw[:200])
                self.assertEqual(self.stored(target), ENTRIES)
                self.assertEqual(call(mod, IMPORT, b" " * (BUNDLE_LIMIT + 10), target)[0], 413)
                self.assertEqual(call(mod, "observation", b" " * (65 * 1024), target)[0], 413)

    def test_only_post_import_gets_the_bundle_read(self):
        mod = load_bridge(self.root, "generic")
        self.assertEqual(mod._max_body_read("POST", "/observations/import"), BUNDLE_LIMIT + 1)
        for method, path in (("PATCH", "/observations/import"), ("GET", "/observations/import"),
                             ("POST", "/observations/import/x"), ("POST", "/import"), ("POST", "/observation")):
            self.assertEqual(mod._max_body_read(method, path), RECORD_LIMIT + 1, f"{method} {path}")


if __name__ == "__main__":
    unittest.main()
