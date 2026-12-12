"""Direct tests for router_di_rules.py."""
import ast
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import router_di_rules as r


def check(src, rel="app/routers/cams.py"):
    return r.check_router_bare_di([(rel, ast.parse(src))])


class RouterDiRulesTests(unittest.TestCase):
    def test_flags_bare_getter_in_router(self):
        f = check("def h():\n    db = get_db()\n    return db\n")
        self.assertEqual(len(f), 1)
        self.assertEqual((f[0]["rule_id"], f[0]["symbol"], f[0]["line"]), ("ROUTER_BARE_DI_LOOKUP", "h", 2))

    def test_flags_depends_eager_and_attribute_call(self):
        f = check("def h(x=Depends(get_db())):\n    return deps.get_camera_pool()\n")
        self.assertEqual(sorted(x["fp"].split(":")[-1] for x in f), ["get_camera_pool", "get_db"])

    def test_ignores_non_router_tests_state_and_exempt_scopes(self):
        src = "def h():\n    return get_db()\n"
        self.assertEqual(check(src, "app/services/x.py"), [])
        self.assertEqual(check(src, "app/routers/test_x.py"), [])
        self.assertEqual(check("def h(request):\n    return request.app.state.get_db()\n"), [])
        self.assertEqual(check("def get_db():\n    return get_db()\n"), [])
        self.assertEqual(check("def test_a():\n    get_db()\n"), [])
        self.assertEqual(check("def h(db=Depends(get_db)):\n    return db\n"), [])

    def test_windows_separator_and_module_scope(self):
        f = check("x = get_scenario_mgr()\n", "app\\routers\\a.py")
        self.assertEqual(f[0]["symbol"], "get_scenario_mgr")
        self.assertIn("<module>", f[0]["message"])


if __name__ == "__main__":
    unittest.main()
