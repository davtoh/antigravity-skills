"""Direct tests for surface_layout_checks.py."""
import tempfile
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import surface_layout_checks as sl


class SurfaceLayoutChecksTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()

    def w(self, name, text):
        p = self.root / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_is_layout_class(self):
        self.assertTrue(sl._is_layout_class("main-Grid"))
        self.assertFalse(sl._is_layout_class("button"))

    def test_undefined_layout_classes(self):
        html = self.w("a.html", "<div class=\"split-pane btn {{dyn-grid}}\"></div><div class=\"known-grid\"></div>")
        css = self.w("a.css", ".known-grid { display: grid }")
        out = sl.check_undefined_layout_classes([html], [css], self.root)
        self.assertEqual(out, [{"class": "split-pane", "file": "a.html"}])

    def test_undefined_layout_no_css_means_no_findings(self):
        html = self.w("a.html", "<div class=\"split-pane\"></div>")
        self.assertEqual(sl.check_undefined_layout_classes([html], [], self.root), [])

    def test_inline_style_block_defines_class(self):
        html = self.w("a.html", "<style>.split-pane{}</style><div class=\"split-pane\"></div>")
        self.assertEqual(sl.check_undefined_layout_classes([html], [], self.root), [])

    def test_app_navigate_targets(self):
        html = self.w("a.html", "<a onclick=\"App.navigate('home')\"></a><a onclick=\"App.navigate('ghost')\"></a>")
        out = sl.check_app_navigate_targets([html], [("s.js", "App.navigate(\"nope\"); App.navigate(\"home\")")], {"home"}, self.root)
        self.assertEqual(sorted(o["target"] for o in out), ["ghost", "nope"])
        self.assertEqual(sl.check_app_navigate_targets([html], [], set(), self.root), [])

    def test_hidden_attr_specificity_flags_and_override(self):
        js = [("a.js", "document.getElementById('panel').hidden = true;")]
        css = self.w("a.css", "#panel { display: flex }")
        html = self.w("a.html", "<div id=\"panel\"></div>")
        out = sl.check_hidden_attr_specificity([html], [css], js, self.root)
        self.assertEqual(out, [{"id": "panel", "file": "a.css"}])
        css2 = self.w("b.css", "#panel { display: flex } /* c */ #panel[hidden] { display: none }")
        self.assertEqual(sl.check_hidden_attr_specificity([html], [css2], js, self.root), [])
        self.assertEqual(sl.check_hidden_attr_specificity([html], [css], [("a.js", "x=1")], self.root), [])


if __name__ == "__main__":
    unittest.main()
