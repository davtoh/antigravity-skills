#!/usr/bin/env python3
"""Tests for Session 6 HUD backlog: OBS-151, OBS-153, OBS-154 (Milestone 1)."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import observation_assets  # noqa: E402

SESSION6_DRIVER = ROOT / "tests" / "fixtures" / "hud" / "ux_session6_driver.js"


@unittest.skipUnless(shutil.which("node"), "Node.js required")
class TestObservationHudSession6M1(unittest.TestCase):
    def _run_driver(self) -> dict:
        with tempfile.TemporaryDirectory() as td:
            bundle_path = Path(td) / "bundle.js"
            bundle_path.write_text(observation_assets.hud_bundle(), encoding="utf-8")
            proc = subprocess.run(
                ["node", str(SESSION6_DRIVER), str(bundle_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=30,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_page_filter_clamp_link_new_and_multi_trace_append(self) -> None:
        out = self._run_driver()
        ids = out["expectedIds"]

        # OBS-153: page filter width containment & option truncation
        self.assertTrue(out["pageSelectHasClass"])
        self.assertTrue(out["pageSelectNoWidthAuto"])
        self.assertTrue(out["cssHasPageClamp"])
        self.assertGreaterEqual(out["longPageLen"], 110)
        self.assertTrue(out["longOptValueExact"])
        self.assertLessEqual(out["longOptLabelLen"], 28)
        self.assertTrue(out["longOptEllipsis"])
        self.assertEqual(out["filteredByLongPageCount"], 1)
        self.assertTrue(out["pageSelectTitle"].startswith("#videos?"))

        # OBS-151: collapsed card Link New beside Copy without expanding card
        self.assertTrue(out["collapsedHasCopyAndLinkNew"])
        self.assertTrue(out["linkNewOpenedComposer"])
        self.assertEqual(out["linkNewPendingRelated"], ["OBS-001"])
        self.assertEqual(out["linkNewMsgPrefill"], "Follow-up to OBS-001: ")
        self.assertTrue(out["linkNewKeptCollapsed"])

        # OBS-154: consecutive Record -> Stop accumulates pendingTraces[]
        self.assertEqual(out["pendingCountAfterTwo"], 2)
        self.assertEqual(out["pendingIds"], [ids["r1"], ids["r2"]])
        self.assertEqual(out["pendingTargets"], ["#btn-a", "#btn-b"])
        self.assertEqual(out["composerPendingChipCount"], 2)
        self.assertEqual(out["postTracesIds"], [ids["r1"], ids["r2"]])
        self.assertEqual(out["postLegacyRid"], ids["r2"])
        self.assertTrue(out["pendingClearedAfterPost"])

        # OBS-154: drawer attach-trace & composer edit save append all pending traces via PATCH add_trace
        self.assertEqual(out["drawerAttachIds"], [ids["r3"], ids["r4"]])
        self.assertTrue(out["pendingClearedAfterDrawerAttach"])
        self.assertEqual(out["editAddTraceIds"], [ids["r5"], ids["r6"]])
        self.assertTrue(out["pendingClearedAfterEdit"])


if __name__ == "__main__":
    unittest.main()
