"""Tests for arch_graph.py: symbol lookup, callers, reverse dependents, incremental cache."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import arch_graph  # noqa: E402


class ArchGraphTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        (self.root / "pkg").mkdir()
        (self.root / "pkg/__init__.py").write_text("")
        (self.root / "pkg/core.py").write_text("class Engine:\n    def run(self, x, y=1):\n        return x\n\ndef helper(a):\n    return a\n")
        (self.root / "pkg/app.py").write_text("from pkg.core import helper\nfrom . import core\n\ndef main():\n    helper(1)\n")
        (self.root / "web").mkdir()
        (self.root / "web/util.js").write_text("export function fmt(v) {\n  return v;\n}\nexport const twice = (n) => n * 2;\n")
        (self.root / "web/main.js").write_text("import { fmt } from './util.js';\nfunction go() {\n  fmt(1);\n}\n")

    def test_python_symbol_with_callers(self):
        g = arch_graph.build_graph(self.root)
        res = arch_graph.find_symbol(g, "helper")
        self.assertEqual(res[0]["location"], "pkg/core.py:5")
        self.assertEqual(res[0]["sig"], "(a)")
        self.assertEqual(res[0]["callers"], ["pkg/app.py:5"])

    def test_python_method_owner(self):
        res = arch_graph.find_symbol(arch_graph.build_graph(self.root), "run")
        self.assertEqual((res[0]["kind"], res[0]["owner"], res[0]["sig"]), ("method", "Engine", "(self, x, y=1)"))

    def test_js_symbol_and_callers(self):
        g = arch_graph.build_graph(self.root)
        res = arch_graph.find_symbol(g, "fmt")
        self.assertEqual(res[0]["location"], "web/util.js:1")
        self.assertEqual(res[0]["callers"], ["web/main.js:3"])
        self.assertEqual(arch_graph.find_symbol(g, "twice")[0]["line"], 4)

    def test_reverse_dependents(self):
        g = arch_graph.build_graph(self.root)
        self.assertEqual(arch_graph.find_dependents(g, "pkg/core.py"), ["pkg/app.py"])
        self.assertEqual(arch_graph.find_dependents(g, "web/util.js"), ["web/main.js"])
        self.assertEqual(arch_graph.find_dependents(g, "web/main.js"), [])

    def test_incremental_cache_refresh(self):
        first = arch_graph.build_graph(self.root)["stats"]
        self.assertEqual(first["reparsed"], first["files"])
        self.assertTrue((self.root / arch_graph.CACHE_REL).is_file())
        self.assertEqual(arch_graph.build_graph(self.root)["stats"]["reparsed"], 0)
        target = self.root / "pkg/core.py"
        target.write_text(target.read_text() + "\ndef added():\n    pass\n")
        os.utime(target, ns=(target.stat().st_atime_ns, target.stat().st_mtime_ns + 5_000_000))
        g = arch_graph.build_graph(self.root)
        self.assertEqual(g["stats"]["reparsed"], 1)
        self.assertTrue(arch_graph.find_symbol(g, "added"))

    def test_corrupt_cache_and_syntax_error_tolerated(self):
        (self.root / "bad.py").write_text("def (:\n")
        (self.root / ".diagnostics").mkdir()
        (self.root / arch_graph.CACHE_REL).write_text("{not json")
        g = arch_graph.build_graph(self.root)
        self.assertEqual(g["files"]["bad.py"]["error"], "syntax")
        json.loads((self.root / arch_graph.CACHE_REL).read_text())

    def test_missing_symbol(self):
        g = arch_graph.build_graph(self.root)
        self.assertEqual(arch_graph.find_symbol(g, "nope"), [])
        self.assertIn("No definition", arch_graph.format_symbol([], "nope"))

    def test_py_return_type_dotted_lookup_and_js_globals(self):
        (self.root / "pkg/typed.py").write_text("class Svc:\n    def ping(self, x: int) -> bool:\n        return bool(x)\n")
        (self.root / "web/overlay.js").write_text(
            "window.OverlayControlBar = {\n  mount(opts) { return opts; },\n  sync: function(a) { return a; }\n};\n"
            "const LocalBox = { open() {} };\n"
        )
        g = arch_graph.build_graph(self.root)
        self.assertEqual(arch_graph.find_symbol(g, "Svc.ping")[0]["sig"], "(self, x: int) -> bool")
        self.assertEqual(arch_graph.find_symbol(g, "Engine.run")[0]["location"], "pkg/core.py:2")
        self.assertEqual(arch_graph.find_symbol(g, "OverlayControlBar")[0]["kind"], "global")
        self.assertEqual(arch_graph.find_symbol(g, "mount")[0]["sig"], "(opts)")
        self.assertEqual(arch_graph.find_symbol(g, "sync")[0]["sig"], "(a)")
        self.assertEqual(arch_graph.find_symbol(g, "LocalBox")[0]["kind"], "object")

    def test_schema_bump_invalidates_stale_cache(self):
        cache = self.root / arch_graph.CACHE_REL
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"schema": 1, "files": {"stale.py": {"stamp": [1, 1], "symbols": [], "imports": [], "calls": []}}}))
        g = arch_graph.build_graph(self.root)
        self.assertNotIn("stale.py", g["files"])
        self.assertEqual(json.loads(cache.read_text())["schema"], arch_graph.SCHEMA)


if __name__ == "__main__":
    unittest.main()
