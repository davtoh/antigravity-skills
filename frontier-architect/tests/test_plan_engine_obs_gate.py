"""plan_engine `advance` warns about unresolved HUD observations named in the milestone (split from test_plan_engine_fixes)."""

import io
import json
import os
import shlex
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import plan_engine

_TWO_MILESTONE_PLAN = (
    "# Obs Gate\n\nTests: `pytest tests/`\n\n## Milestone 1: Fix OBS-001\n- [ ] **a.py**: fix OBS-001 and verify OBS-003\n\n"
    "## Milestone 2: Fix OBS-002\n- [ ] **b.py**: fix OBS-002\n"
)


class _ObsGateCase(unittest.TestCase):
    """A temp workspace with no store linked through the real environment."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name).resolve()
        self.parser = plan_engine.build_parser()
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("FRONTIER_OBS_STORE", None)

    def _init_plan(self, slug: str, text: str) -> None:
        plan_p = self.root / ".TODO" / f"{slug}.md"
        plan_p.parent.mkdir(parents=True, exist_ok=True)
        plan_p.write_text(text, encoding="utf-8")
        self.assertEqual(plan_engine.cmd_init(self.root, self.parser.parse_args(["init", str(plan_p)])), 0)

    def _write_catalog(self, statuses: dict[str, str], store: Path | None = None) -> None:
        cat_p = (store or self.root) / ".diagnostics" / "observation_catalog.json"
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


class TestAdvanceObservationGate(_ObsGateCase):
    """OBSERVATION WARNING lists only open/triaged/in-progress observations named in the advanced milestone."""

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
        self._init_plan("clean_obs_plan", "# Clean\n\nTests: `pytest tests/`\n\n## Milestone 1: Fix OBS-009\n- [ ] **a.py**: task\n")
        self.assertNotIn("OBSERVATION WARNING", self._advance("clean_obs_plan", 1))
        self.assertNotIn("OBSERVATION STORE", self._advance("clean_obs_plan", 1))


class _LinkedStoreBase(_ObsGateCase):
    """The store comes from FRONTIER_OBS_STORE, then `.diagnostics/observation_store`, then the repository."""

    def setUp(self):
        super().setUp()
        self._init_plan("linked_plan", _TWO_MILESTONE_PLAN)

    def _store(self, name: str, statuses: dict[str, str] | None = None) -> Path:
        store = self.root / "stores" / name
        store.mkdir(parents=True)
        if statuses is not None:
            self._write_catalog(statuses, store)
        return store

    def _link(self, text: str, encoding: str = "utf-8") -> None:
        link = self.root / ".diagnostics" / "observation_store"
        link.parent.mkdir(parents=True, exist_ok=True)
        link.write_text(text, encoding=encoding)

    def _resolve_line(self, out: str) -> list[str]:
        return shlex.split(next(line for line in out.splitlines() if "observations resolve --id" in line))


class TestLinkedObservationStore(_LinkedStoreBase):
    def test_linked_file_is_read_and_the_banner_names_that_store(self):
        self._write_catalog({"OBS-001": "resolved"})
        store = self._store("sidecar", {"OBS-001": "open"})
        self._link(f"{store}\n")
        out = self._advance("linked_plan", 1)
        self.assertIn("OBSERVATION WARNING", out)
        words = self._resolve_line(out)
        self.assertEqual(Path(words[words.index("--path") + 1]), store)

    def test_env_wins_over_the_linked_file(self):
        self._link(str(self._store("from_file", {"OBS-001": "open"})))
        os.environ["FRONTIER_OBS_STORE"] = str(self._store("from_env", {"OBS-001": "resolved", "OBS-003": "open"}))
        out = self._advance("linked_plan", 1)
        self.assertIn("observation(s): OBS-003", out)
        self.assertIn("from_env", out)
        self.assertNotIn("from_file", out)

    def test_relative_path_bom_and_spaces(self):
        store = self._store("my sidecar", {"OBS-001": "open"})
        self._link("stores/my sidecar\r\n", encoding="utf-8-sig")
        words = self._resolve_line(self._advance("linked_plan", 1))
        self.assertEqual(Path(words[words.index("--path") + 1]), store)

    def test_blank_link_means_not_linked(self):
        self._write_catalog({"OBS-001": "open"})
        self._link("\n")
        os.environ["FRONTIER_OBS_STORE"] = "  "
        words = self._resolve_line(self._advance("linked_plan", 1))
        self.assertEqual(words[words.index("--path") + 1], ".")

    def test_missing_linked_store_is_reported_and_never_replaced_by_the_local_one(self):
        self._write_catalog({"OBS-001": "open"})
        self._link(str(self.root / "gone"))
        out = self._advance("linked_plan", 1)
        self.assertIn("OBSERVATION STORE NOT READ", out)
        self.assertIn("gone", out)
        self.assertIn("OBS-001, OBS-003", out)
        self.assertNotIn("OBSERVATION WARNING", out)


class TestLinkedStoreErrors(_LinkedStoreBase):
    def test_unreadable_catalog_or_link_is_reported(self):
        store = self._store("broken", {})
        for content in ("{not json", "[]", "{}", '{"observations": 3}'):
            with self.subTest(content=content):
                (store / ".diagnostics" / "observation_catalog.json").write_text(content, encoding="utf-8")
                os.environ["FRONTIER_OBS_STORE"] = str(store)
                self.assertIn("OBSERVATION STORE NOT READ", self._advance("linked_plan", 1))
        del os.environ["FRONTIER_OBS_STORE"]
        self._link(str(store), encoding="utf-16")  # what `echo path > file` writes in Windows PowerShell 5
        self.assertIn("OBSERVATION STORE NOT READ", self._advance("linked_plan", 1))

    def test_linked_store_with_none_of_the_cited_ids_is_not_an_all_clear(self):
        os.environ["FRONTIER_OBS_STORE"] = str(self._store("wrong", {"OBS-900": "open"}))
        out = self._advance("linked_plan", 1)
        self.assertIn("OBSERVATION STORE NOT READ", out)
        self.assertIn("none of the cited observations", out)

    def test_missing_store_is_silent_when_the_plan_cites_nothing(self):
        self._init_plan("no_refs", "# Plain\n\nTests: `pytest tests/`\n\n## Milestone 1: Work\n- [ ] **a.py**: task\n")
        self._link(str(self.root / "gone"))
        self.assertNotIn("OBSERVATION", self._advance("no_refs", 1))

    def test_banner_command_runs_as_pasted(self):
        self._write_catalog({"OBS-001": "open"})
        words = self._resolve_line(self._advance("linked_plan", 1))
        self.assertEqual(words[0], "sh")
        for script in words[1:3]:
            self.assertTrue((self.root / script).is_file(), script)
        self.assertEqual(Path(words[2]).name, "diagnose.py")


class TestStoreLinkComments(unittest.TestCase):
    def test_first_non_empty_non_comment_line_wins(self):
        import plan_observations

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "ext_store"
            target.mkdir()
            link = root / ".diagnostics" / "observation_store"
            link.parent.mkdir(parents=True)
            link.write_text("\n# comment line\n   \n  ext_store  \n# ignored tail\n", encoding="utf-8-sig")
            with mock.patch.dict(os.environ, {"FRONTIER_OBS_STORE": ""}):
                store, source = plan_observations.resolve_store(root)
            self.assertEqual(store, target.resolve())
            self.assertEqual(source, ".diagnostics/observation_store")


if __name__ == "__main__":
    unittest.main()
