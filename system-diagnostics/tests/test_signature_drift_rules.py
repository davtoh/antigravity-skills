"""Direct tests for signature_drift_rules.py."""
import ast
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import signature_drift_rules as sd


def parse(src, rel="m.py"):
    return [(rel, ast.parse(src))]


def bind(fn_node, classes):
    return {"obj": "Svc"}


class SignatureDriftTests(unittest.TestCase):
    def test_sig_from_fn_drop_first(self):
        fn = ast.parse("def m(self, a, b=1, *, k, **kw): pass").body[0]
        sig = sd._sig_from_fn(fn, drop_first=True)
        self.assertEqual((sig["min_pos"], sig["max_pos"], sig["has_kwarg"]), (1, 2, True))
        self.assertIn("k", sig["req_kwonly"])

    def test_collect_signatures_skips_duplicate_functions(self):
        files = parse("def a(x): pass\ndef a(x, y): pass\ndef b(): pass\nclass C:\n    def m(self, q): pass\n")
        fns, meths = sd._collect_signatures(files)
        self.assertEqual(set(fns), {"b"})
        self.assertEqual(meths[("C", "m")]["max_pos"], 1)

    def test_drift_reasons(self):
        sig = sd._sig_from_fn(ast.parse("def f(a, b, c=1): pass").body[0])
        call = lambda s: ast.parse(s).body[0].value
        self.assertIn("unexpected keyword", sd._drift_reason(call("f(1, 2, z=3)"), sig))
        self.assertIn("too many positional", sd._drift_reason(call("f(1, 2, 3, 4)"), sig))
        self.assertIn("missing required", sd._drift_reason(call("f(1)"), sig))
        self.assertIsNone(sd._drift_reason(call("f(1, b=2)"), sig))
        self.assertIsNone(sd._drift_reason(call("f(*args)"), sig))

    def test_function_drift_only_inside_try(self):
        src = "def f(a): pass\ndef g():\n    try:\n        f(1, 2)\n    except Exception:\n        pass\n    f(1, 2)\n"
        out = sd.check_callable_signature_drift(parse(src), {}, set(), bind)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["rule_id"], out[0]["symbol"], out[0]["line"]), ("CALLABLE_SIGNATURE_DRIFT", "f", 4))

    def test_call_to_a_parameter_is_not_a_call_to_the_module_function(self):
        body = "    try:\n        read('x')\n    except Exception:\n        pass\n"
        nested = "".join(f"    {line}\n" for line in body.splitlines())
        quiet = (f"def g(read=None):\n{body}", f"def g(*, read):\n{body}", f"def g(*read):\n{body}",
                 f"def g(read):\n    def inner():\n{nested}", f"def g():\n    def inner(read):\n{nested}",
                 "def g():\n    try:\n        h = lambda read: read('x')\n    except Exception:\n        pass\n")
        for src in quiet:
            files = parse("def read(): pass\n", "a.py") + parse(src, "b.py")
            self.assertEqual(sd.check_callable_signature_drift(files, {}, set(), bind), [], src)
        files = parse("def read(): pass\n", "a.py") + parse(f"def other(read): pass\ndef g():\n{body}", "b.py")
        self.assertEqual(len(sd.check_callable_signature_drift(files, {}, set(), bind)), 1, "another function's parameter hides nothing")

    def test_method_drift_respects_dynamic_classes(self):
        src = ("class Svc:\n    def m(self, a): pass\n"
               "def g(obj):\n    try:\n        obj.m()\n    except Exception:\n        pass\n")
        out = sd.check_callable_signature_drift(parse(src), {"Svc": {"m"}}, set(), bind)
        self.assertEqual([o["symbol"] for o in out], ["Svc.m"])
        self.assertEqual(sd.check_callable_signature_drift(parse(src), {"Svc": {"m"}}, {"Svc"}, bind), [])

    def test_method_kwarg_mismatch(self):
        src = ("class Svc:\n    def m(self, a): pass\n"
               "def g(obj):\n    obj.m(1, bogus=2)\n    obj.m(1, a=2)\n")
        out = sd.check_method_kwarg_mismatch(parse(src), {"Svc": {"m"}}, set(), bind)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["rule_id"], "METHOD_KWARG_MISMATCH")
        self.assertIn("bogus", out[0]["message"])


if __name__ == "__main__":
    unittest.main()
