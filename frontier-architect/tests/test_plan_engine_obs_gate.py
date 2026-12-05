"""plan_engine `advance` warns about unresolved HUD observations named in the milestone (split from test_plan_engine_fixes)."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import plan_engine

_TWO_MILESTONE_PLAN = (
    "# Obs Gate\n\n## Milestone 1: Fix OBS-001\n- [ ] **a.py**: fix OBS-001 and verify OBS-003\n\n"
    "## Milestone 2: Fix OBS-002\n- [ ] **b.py**: fix OBS-002\n"
)


class TestAdvanceObservationGate(unittest.TestCase):
    """OBSERVATION WARNING lists only open/triaged/in-progress observations named in the advanced milestone."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name).resolve()
        self.parser = plan_engine.build_parser()

    def _init_plan(self, slug: str, text: str) -> None:
        plan_p = self.root / ".TODO" / f"{slug}.md"
        plan_p.parent.mkdir(parents=True, exist_ok=True)
        plan_p.write_text(text, encoding="utf-8")
        self.assertEqual(plan_engine.cmd_init(self.root, self.parser.parse_args(["init", str(plan_p)])), 0)

    def _write_catalog(self, statuses: dict[str, str]) -> None:
        cat_p = self.root / ".diagnostics" / "observation_catalog.json"
        cat_p.parent.mkdir(parents=True, exist_ok=True)
        obs = [{"id": oid, "status": st} for oid, st in statuses.items()]
        cat_p.write_text(json.dumps({"observations": obs}), encoding="utf-8")

    def _advance(self, slug: str, milestone: int) -> str:
        buf = io.StringIO()
        with redirect_stdout(buf):
            args = self.parser.parse_args(["advance", slug, "--milestone", str(milestone)])
            rc = plan_engine.cmd_advance(self.root, args)
        self.assertEqual(rc, 0)
        return buf.getvalue()

    def test_advance_warns_on_unresolved_observations_in_milestone(self):
        self._init_plan("obs_gate_plan", _TWO_MILESTONE_PLAN)
        self._write_catalog({"OBS-001": "open", "OBS-002": "triaged", "OBS-003": "resolved"})
        out = self._advance("obs_gate_plan", 1).split("PASTE VERBATIM")[0]  # the commit bullet quotes task text
        self.assertIn("OBSERVATION WARNING", out)
        self.assertIn("OBS-001", out)
        self.assertIn("diagnose.py observations resolve --id OBS-001", out)
        self.assertNotIn("OBS-002", out)
        self.assertNotIn("OBS-003", out)

    def test_advance_warns_only_for_next_milestone_after_resolution(self):
        self._init_plan("obs_gate_plan", _TWO_MILESTONE_PLAN)
        self._write_catalog({"OBS-001": "open", "OBS-002": "triaged", "OBS-003": "resolved"})
        self._advance("obs_gate_plan", 1)
        self._write_catalog({"OBS-001": "resolved", "OBS-002": "in_progress", "OBS-003": "confirmed"})
        out = self._advance("obs_gate_plan", 2)
        self.assertIn("OBSERVATION WARNING", out)
        self.assertIn("OBS-002", out)
        self.assertNotIn("OBS-001", out)

    def test_advance_no_observation_warning_when_closed_or_no_catalog(self):
        self._init_plan("clean_obs_plan", "# Clean\n\n## Milestone 1: Fix OBS-009\n- [ ] **a.py**: task\n")
        self.assertNotIn("OBSERVATION WARNING", self._advance("clean_obs_plan", 1))


if __name__ == "__main__":
    unittest.main()
