import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import audit_brief
import brief
import brief_compact
import observation_store as store


class AuditBriefTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def by_key(self, report):
        return {s["key"]: s for s in report["sections"]}

    def test_unavailable_sections_are_tagged_and_never_ok(self):
        rep = audit_brief.build(self.ws, skip_audit=True)
        by = self.by_key(rep)
        for key in ("git", "traces", "audit", "plan_portfolio"):
            self.assertEqual(by[key]["status"], "unavailable", key)
            self.assertTrue(by[key]["lines"][0].startswith("UNAVAILABLE("), key)
            self.assertTrue(by[key]["reason"])
        self.assertIn("[UNVERIFIED]", audit_brief.render(rep))

    def test_offline_mode_and_schema_keys(self):
        rep = audit_brief.build(self.ws, skip_audit=True)
        self.assertTrue(rep["offline"])
        self.assertEqual(rep["version"], 1)
        schema = json.loads((SCRIPTS.parent / "references" / "audit-brief.schema.json").read_text(encoding="utf-8"))
        allowed = set(schema["properties"]["sections"]["items"]["properties"]["key"]["enum"])
        self.assertLessEqual({s["key"] for s in rep["sections"]}, allowed)

    def test_no_observation_catalog_does_not_create_diagnostics(self):
        sec = audit_brief.observations_by_kind(self.ws)
        self.assertEqual(sec["status"], "ok")
        self.assertFalse((self.ws / ".diagnostics").exists())

    def test_observations_counted_by_kind(self):
        with mock.patch.object(store, "list_observations", return_value=[{"kind": "error"}, {"kind": "error"}, {"kind": "idea"}]):
            (self.ws / ".diagnostics").mkdir()
            (self.ws / ".diagnostics" / store.CATALOG_NAME).write_text("{}", encoding="utf-8")
            sec = audit_brief.observations_by_kind(self.ws)
        self.assertEqual(sec["data"], {"error": 2, "idea": 1})

    def test_pull_guard_preserved_and_failure_isolated(self):
        rep = audit_brief.build(self.ws, pull_url="http://example.com:9", skip_audit=True)
        self.assertFalse(rep["offline"])
        obs = self.by_key(rep)["observations"]["lines"][0]
        self.assertTrue(obs.startswith("pull failed"), obs)

    def test_privacy_no_network_without_pull(self):
        with mock.patch("socket.socket.connect", side_effect=AssertionError("network used")):
            audit_brief.build(self.ws, skip_audit=True)

    def test_audit_failure_becomes_unavailable(self):
        with mock.patch.object(audit_brief, "audit_summary", side_effect=RuntimeError("boom")):
            self.assertEqual(self.by_key(audit_brief.build(self.ws))["audit"]["reason"], "boom")

    def test_audit_summary_propagates_defects_and_typecheck_failures(self):
        rep = {"status": "DEFECTS_FOUND", "issues": [], "typecheck_logs": ["[ruff] found 2 error(s)"]}
        with mock.patch.object(audit_brief, "_json_cmd", return_value=rep):
            sec = audit_brief.audit_summary(self.ws)
        self.assertEqual(sec["status"], "unavailable")
        self.assertIn("DEFECTS_FOUND", sec["reason"])
        self.assertIn("typecheck failure", sec["reason"])


class BriefCompactTests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def test_compact_under_cap_and_handles_empty_workspace(self):
        text = brief_compact.build(self.ws)
        self.assertLessEqual(len(text.encode()), brief_compact.MAX_BYTES)
        for prefix in ("plan:", "drift:", "git:", "obs:", "ci:"):
            self.assertIn(prefix, text)
        self.assertIn("ci: no recorded run", text)

    def test_brief_compact_flag_parses(self):
        import argparse
        sub = argparse.ArgumentParser().add_subparsers()
        brief.register_parser(sub)
        self.assertTrue(sub.choices["brief"].parse_args(["--compact"]).compact)

    def test_compact_with_json_emits_structured_json(self):
        import argparse
        import io
        from contextlib import redirect_stdout
        sub = argparse.ArgumentParser().add_subparsers()
        brief.register_parser(sub)
        args = sub.choices["brief"].parse_args(["--path", str(self.ws), "--compact", "--json"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = brief.cmd_brief(args)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertIn("compact", payload)
        self.assertIsInstance(payload["compact"], str)
        self.assertIn("plan:", payload["compact"])


if __name__ == "__main__":
    unittest.main()
