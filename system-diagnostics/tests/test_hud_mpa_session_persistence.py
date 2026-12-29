#!/usr/bin/env python3
"""Tests for HUD MPA sessionStorage persistence (`OBS-010`, Milestone 1)."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_assets
import observation_extension

DRIVER_PATH = Path(__file__).resolve().parent / "fixtures" / "hud" / "mpa_session_persistence_driver.js"


class TestHudMpaSessionPersistence(unittest.TestCase):
    def test_hud_session_state_registered_before_drawer(self):
        files = observation_assets.HUD_FILES
        self.assertIn("hud_session_state.js", files)
        self.assertLess(files.index("hud_core.js"), files.index("hud_session_state.js"))
        self.assertLess(files.index("hud_session_state.js"), files.index("hud_recorder.js"))
        self.assertLess(files.index("hud_session_state.js"), files.index("hud_drawer.js"))

    @unittest.skipUnless(shutil.which("node"), "node is required for HUD JS checks")
    def test_mpa_session_persistence_driver(self):
        bundle = observation_assets.hud_bundle()
        tap_bundle = observation_extension.tap_bundle()
        bridge_src = (observation_extension.SOURCE_DIR / "bridge.js").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            bundle_path = root / "bundle.js"
            tap_path = root / "tap.js"
            bridge_path = root / "bridge.js"
            bundle_path.write_text(bundle, encoding="utf-8", newline="\n")
            tap_path.write_text(tap_bundle, encoding="utf-8", newline="\n")
            bridge_path.write_text(bridge_src, encoding="utf-8", newline="\n")
            proc = subprocess.run(
                ["node", str(DRIVER_PATH), str(bundle_path), str(tap_path), str(bridge_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
