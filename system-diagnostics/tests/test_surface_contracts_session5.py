#!/usr/bin/env python3
"""Session 5 guards: ROUTER_BARE_DI_LOOKUP (AUD-07), missing #id (AUD-11), typeof window.<name> (AUD-08)."""

import ast
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from cross_module_rules import scan_cross_module_defects  # noqa: E402
from surface_scanners import scan_html_surface, scan_js_surface, scan_python_surface  # noqa: E402
from surface_verifier import verify_surface_contracts  # noqa: E402


def _di(rel: str, src: str) -> list[dict]:
    found = scan_cross_module_defects([(rel, ast.parse(src))])
    return [f for f in found if f["rule_id"] == "ROUTER_BARE_DI_LOOKUP"]


def _verify(html: str, js: str) -> dict:
    root = Path(tempfile.mkdtemp()).resolve()
    (root / "a.html").write_text(html, encoding="utf-8")
    (root / "a.js").write_text(js, encoding="utf-8")
    files = {"html": [root / "a.html"], "js": [root / "a.js"], "py": [], "css": []}
    return verify_surface_contracts(root, files, scan_html_surface, scan_js_surface, scan_python_surface)


class RouterBareDiTests(unittest.TestCase):
    def test_flags_bare_calls_in_router(self):
        src = "def handler():\n    db = get_db()\n    p = get_camera_pool()\n    return get_scenario_mgr()\n"
        self.assertEqual(len(_di("app/routers/cams.py", src)), 3)

    def test_depends_app_state_and_tests_are_clean(self):
        src = (
            "def h(db=Depends(get_db), p=Depends(get_camera_pool)):\n    return request.app.state.get_db()\n"
            "def test_it():\n    return get_db()\n"
        )
        self.assertEqual(_di("app/routers/cams.py", src), [])

    def test_non_router_module_ignored(self):
        self.assertEqual(_di("app/services/x.py", "def f():\n    return get_db()\n"), [])


class JsReferenceParityTests(unittest.TestCase):
    def test_stale_id_and_undefined_typeof_window_flagged(self):
        js = (
            "document.querySelector('#btn-play-pause');\n"
            "if (typeof window.switchCamera === 'function') window.switchCamera();\n"
        )
        res = _verify('<div id="x"></div>', js)
        self.assertEqual([r["id"] for r in res["missing_html_ids"]], ["btn-play-pause"])
        self.assertEqual([r["symbol"] for r in res["dead_window_reads"]], ["switchCamera"])

    def test_defined_ids_globals_and_templates_not_flagged(self):
        js = (
            "window.okFn = function(){};\n"
            "if (typeof window.okFn === 'function') {}\n"
            "document.getElementById('x');\n"
            "document.getElementById(`cam-${n}`);\n"
        )
        res = _verify('<div id="x"></div>', js)
        self.assertEqual(res["missing_html_ids"], [])
        self.assertEqual(res["dead_window_reads"], [])


if __name__ == "__main__":
    unittest.main()
