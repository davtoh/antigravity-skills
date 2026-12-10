"""Direct tests for connector_bridge_common.py and connector_templates_obs.py."""
import sys
import unittest
from pathlib import Path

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
        for fw in ("fastapi", "flask", "generic"):
            block = tpl.observation_block(fw)
            compile(block, f"<{fw}>", "exec")
            self.assertIn("register_observation_routes", block)
            self.assertTrue(block.startswith(tpl.COMMON))

    def test_unknown_framework_and_case(self):
        self.assertEqual(tpl.observation_block("Django"), tpl.COMMON + tpl.ADAPTERS["generic"])
        self.assertEqual(tpl.observation_block("FastAPI"), tpl.COMMON + tpl.ADAPTERS["fastapi"])

    def test_generated_adapter_degrades_without_engine(self):
        ns: dict = {}
        exec(tpl.observation_block("generic"), ns)
        self.assertIsNone(ns["_obs"]) if "observation_routes" not in sys.modules else None
        if ns["_obs"] is None:
            self.assertFalse(ns["register_observation_routes"]())
            status, _h, body = ns["handle_diagnostics_request"]("GET", "/x", "", {}, "127.0.0.1")
            self.assertEqual(status, 404)
            self.assertIn(b"engine unavailable", body)


if __name__ == "__main__":
    unittest.main()
