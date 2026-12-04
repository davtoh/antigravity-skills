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


def _verify(html: str, js: str, css: str = "") -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        return _verify_in(Path(tmp).resolve(), html, js, css)


def _verify_in(root: Path, html: str, js: str, css: str) -> dict:
    (root / "a.html").write_text(html, encoding="utf-8")
    (root / "a.js").write_text(js, encoding="utf-8")
    files = {"html": [root / "a.html"], "js": [root / "a.js"], "py": [], "css": []}
    if css:
        (root / "a.css").write_text(css, encoding="utf-8")
        files["css"] = [root / "a.css"]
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

    def test_eager_depends_call_is_flagged(self):
        src = "def h(db=Depends(get_db())):\n    return db\n"
        self.assertEqual(len(_di("app/routers/cams.py", src)), 1)

    def test_module_qualified_getter_is_flagged(self):
        src = "def h():\n    return deps.get_db()\n"
        self.assertEqual(len(_di("app/routers/cams.py", src)), 1)

    def test_nested_router_package_is_checked(self):
        src = "def h():\n    return get_db()\n"
        self.assertEqual(len(_di("dashboard/routers/v1/cams.py", src)), 1)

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


class HiddenAttrSpecificityTests(unittest.TestCase):
    HTML = '<img id="live-stream-img" class="feed">'
    JS = "const img = document.getElementById('live-stream-img');\nimg.hidden = true;\n"

    def _ids(self, css: str, js: str | None = None) -> list[str]:
        res = _verify(self.HTML, js or self.JS, css)
        return [r["id"] for r in res["hidden_attr_overrides"]]

    def test_display_block_without_hidden_override_flagged(self):
        self.assertEqual(self._ids("#live-stream-img { display: block; }"), ["live-stream-img"])

    def test_direct_get_element_assignment_flagged(self):
        js = "document.getElementById('live-stream-img').hidden = true;"
        self.assertEqual(self._ids("#live-stream-img { display: flex; }", js), ["live-stream-img"])

    def test_id_hidden_override_passes(self):
        css = "#live-stream-img { display: block; }\n#live-stream-img[hidden] { display: none; }"
        self.assertEqual(self._ids(css), [])

    def test_class_hidden_override_still_flagged(self):
        css = "#live-stream-img { display: grid; }\n.feed[hidden] { display: none; }"
        self.assertEqual(self._ids(css), ["live-stream-img"])

    def test_bare_hidden_override_still_flagged(self):
        css = "#live-stream-img { display: grid; }\n[hidden] { display: none; }"
        self.assertEqual(self._ids(css), ["live-stream-img"])

    def test_id_hidden_without_display_none_still_flagged(self):
        css = "#live-stream-img { display: block; }\n#live-stream-img[hidden] { opacity: 0; }"
        self.assertEqual(self._ids(css), ["live-stream-img"])

    def test_commented_out_override_is_ignored(self):
        css = "#live-stream-img { display: block; }\n/* #live-stream-img[hidden] { display: none; } */"
        self.assertEqual(self._ids(css), ["live-stream-img"])

    def test_no_js_hidden_assignment_not_flagged(self):
        self.assertEqual(self._ids("#live-stream-img { display: block; }", "const x = 1;"), [])


if __name__ == "__main__":
    unittest.main()
