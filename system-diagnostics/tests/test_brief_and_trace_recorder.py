#!/usr/bin/env python3
"""Unit tests for hardened `brief_sections` trace rendering, staleness warnings, and test-trace isolation."""

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brief
import brief_sections as sec
import trace_recorder


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


class TestBriefTracesAndStaleness(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def _trace_issue(self, idx: int, last_seen: str, origin: str = "live", **extra) -> dict:
        issue = {
            "id": f"TRC-{idx:03d}",
            "fingerprint": f"TRC-ERR-{idx:06d}",
            "exception_type": "RuntimeError",
            "origin": origin,
            "culprit_file": f"services/mod_{idx}.py",
            "culprit_line": 10 + idx,
            "culprit_func": f"run_{idx}",
            "first_seen": last_seen,
            "last_seen": last_seen,
            "occurrence_count": idx,
            "status": "active",
            "sample_messages": [f"failure message #{idx}"],
            "sample_contexts": [],
        }
        issue.update(extra)
        return issue

    def test_brief_traces_renders_location_message_count_last_seen_and_overflow(self):
        now = datetime.now(timezone.utc)
        issues = [
            self._trace_issue(i, (now - timedelta(hours=20 - i)).isoformat())
            for i in range(1, 8)
        ]
        # Add an 8th issue representing TRC-018 as the most recent live trace
        issues.append(self._trace_issue(18, now.isoformat(), sample_messages=["critical camera failure"]))
        _write_json(
            self.ws / ".diagnostics" / "trace_catalog.json",
            {"schema_version": "1.0", "updated_at": now.isoformat(), "issues": issues},
        )

        res = sec.traces(self.ws, {})
        lines = res["lines"]
        self.assertEqual(res["data"]["active"], 8)
        self.assertFalse(res["data"]["stale"])
        self.assertIn("8 active trace issue(s)", lines[0])
        # Most recent trace (TRC-018) must appear first with location, count, last_seen, and sample message
        self.assertIn("TRC-018", lines[1])
        self.assertIn("services/mod_18.py:28", lines[1])
        self.assertIn("18x", lines[1])
        self.assertIn(now.isoformat()[:10], lines[1])
        self.assertIn("critical camera failure", lines[1])
        # Overflow indicator for remaining 3 active traces beyond top 5
        self.assertIn("+3 more", lines[-1])

    def test_brief_defects_and_traces_flag_stale_age(self):
        old_ts = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        _write_json(
            self.ws / ".diagnostics" / "defect_catalog.json",
            {"updated_at": old_ts, "defects": []},
        )
        _write_json(
            self.ws / ".diagnostics" / "trace_catalog.json",
            {"updated_at": old_ts, "issues": []},
        )

        d_res = sec.defects(self.ws, {})
        t_res = sec.traces(self.ws, {})
        self.assertTrue(d_res["data"]["stale"])
        self.assertIn("stale: last updated 10d ago", d_res["lines"][0])
        self.assertIn("0 open defect(s)", d_res["lines"][0])
        self.assertTrue(t_res["data"]["stale"])
        self.assertIn("stale: last updated 10d ago", t_res["lines"][0])

    def test_brief_flags_catalog_predating_latest_git_commit(self):
        # Create a real git repo with a fresh commit and an older defect catalog
        subprocess.run(["git", "init"], cwd=str(self.ws), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(self.ws), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=str(self.ws), check=True, capture_output=True)
        (self.ws / "app.py").write_text("print('ok')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(self.ws), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(self.ws), check=True, capture_output=True)

        older_ts = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        _write_json(
            self.ws / ".diagnostics" / "defect_catalog.json",
            {"updated_at": older_ts, "defects": []},
        )

        d_res = sec.defects(self.ws, {})
        self.assertTrue(d_res["data"]["stale"])
        self.assertIn("stale: last updated", d_res["lines"][0])
        self.assertIn("predates latest commit", d_res["lines"][0])

    def test_paused_clean_git_repo_is_not_flagged_stale_even_after_30_days(self):
        subprocess.run(["git", "init"], cwd=str(self.ws), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(self.ws), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=str(self.ws), check=True, capture_output=True)
        (self.ws / "app.py").write_text("print('ok')\n", encoding="utf-8")
        subprocess.run(["git", "add", "app.py"], cwd=str(self.ws), check=True, capture_output=True)
        old_commit_date = (datetime.now(timezone.utc) - timedelta(days=35)).isoformat()
        env = dict(os.environ, GIT_AUTHOR_DATE=old_commit_date, GIT_COMMITTER_DATE=old_commit_date)
        subprocess.run(["git", "commit", "-m", "old commit"], cwd=str(self.ws), env=env, check=True, capture_output=True)

        # Catalog was generated 30 days ago (AFTER the 35-day-old commit) and tree is clean
        cat_ts = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        _write_json(
            self.ws / ".diagnostics" / "defect_catalog.json",
            {"updated_at": cat_ts, "defects": []},
        )

        d_res = sec.defects(self.ws, {})
        self.assertFalse(d_res["data"]["stale"])
        self.assertEqual(d_res["lines"][0], "0 open defect(s)")

        # Now modify a tracked file -> should immediately flag stale due to uncommitted changes
        (self.ws / "app.py").write_text("print('changed')\n", encoding="utf-8")
        dirty_res = sec.defects(self.ws, {})
        self.assertTrue(dirty_res["data"]["stale"])
        self.assertIn("uncommitted changes", dirty_res["lines"][0])

    def test_brief_traces_excludes_test_origin_from_live_issues(self):
        now = datetime.now(timezone.utc).isoformat()
        issues = [
            self._trace_issue(1, now, origin="live", sample_messages=["real prod error"]),
            self._trace_issue(2, now, origin="test", sample_messages=["WinError 32 tempfile cleanup"]),
        ]
        _write_json(
            self.ws / ".diagnostics" / "trace_catalog.json",
            {"updated_at": now, "issues": issues},
        )

        by = {s["key"]: s for s in brief.build(self.ws)["sections"]}
        t_sec = by["traces"]
        self.assertEqual(t_sec["data"]["active"], 1)
        self.assertEqual(t_sec["data"]["test_issues"], 1)
        joined = "\n".join(t_sec["lines"])
        self.assertIn("real prod error", joined)
        self.assertNotIn("WinError 32", joined)


class TestTraceTestIsolation(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.ws = Path(self._td.name).resolve()

    def test_record_exception_skips_default_workspace_under_test_runner(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DIAGNOSTICS_TRACE_IN_TESTS", None)
            res = trace_recorder.record_exception(RuntimeError("synthetic unittest error"))
        self.assertTrue(res.get("skipped"))
        self.assertEqual(res.get("reason"), "test_runner_active")
        self.assertFalse(trace_recorder.install_trace_recorder(self.ws))

    def test_pytest_and_it_trace_test_mode_env_flags(self):
        with mock.patch.dict(os.environ, {"PYTEST_CURRENT_TEST": "tests/test_x.py::test_fn"}, clear=False):
            os.environ.pop("DIAGNOSTICS_TRACE_IN_TESTS", None)
            self.assertTrue(trace_recorder._is_test_runner_active())
            self.assertEqual(trace_recorder.detect_trace_origin("app.py"), "test")

        with mock.patch.dict(os.environ, {"IT_TRACE_TEST_MODE": "1", "DIAGNOSTICS_TRACE_IN_TESTS": "1"}, clear=False):
            self.assertEqual(trace_recorder.detect_trace_origin("app.py"), "test")

    def test_synthetic_test_and_tempfile_culprits_tagged_as_test_origin(self):
        with mock.patch.dict(os.environ, {"DIAGNOSTICS_TRACE_IN_TESTS": "1"}, clear=False):
            os.environ.pop("IT_TRACE_TEST_MODE", None)
            self.assertEqual(trace_recorder.detect_trace_origin("tests/test_worker.py"), "test")
            self.assertEqual(trace_recorder.detect_trace_origin("C:/Python312/Lib/tempfile.py"), "test")
            self.assertEqual(trace_recorder.detect_trace_origin("services/camera_worker.py"), "live")

    def test_explicit_workspace_tags_origin_test_under_unittest(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DIAGNOSTICS_TRACE_IN_TESTS", None)
            issue = trace_recorder.record_exception(
                ValueError("isolated test error"), workspace_root=self.ws
            )
        self.assertEqual(issue["origin"], "test")
        cat = trace_recorder.TraceCatalogManager(self.ws).load_catalog()
        self.assertEqual(cat["issues"][0]["origin"], "test")

    def test_numpy_importing_unittest_does_not_suppress_live_traces(self):
        fake_main = type(sys)("__main__")
        fake_main.__file__ = "dashboard/app.py"
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTEST_CURRENT_TEST", "IT_TRACE_TEST_MODE", "DIAGNOSTICS_TRACE_IN_TESTS")}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "argv", ["dashboard/app.py"]), \
                mock.patch.dict(sys.modules, {"__main__": fake_main, "unittest": unittest}):
            self.assertFalse(trace_recorder._is_test_runner_active())
            self.assertEqual(trace_recorder.detect_trace_origin("dashboard/app.py"), "live")

    def test_test_underscore_boundary_does_not_suppress_live_scripts(self):
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTEST_CURRENT_TEST", "IT_TRACE_TEST_MODE", "DIAGNOSTICS_TRACE_IN_TESTS")}
        for live_path in ("services/latest_app.py", "workers/contest_worker.py"):
            fake_main = type(sys)("__main__")
            fake_main.__file__ = live_path
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(sys, "argv", [live_path]), \
                    mock.patch.dict(sys.modules, {"__main__": fake_main}):
                self.assertFalse(trace_recorder._is_test_runner_active(), live_path)
                self.assertEqual(trace_recorder.detect_trace_origin(live_path), "live")
        fake_test = type(sys)("__main__")
        fake_test.__file__ = "test_foo.py"
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "argv", ["test_foo.py"]), \
                mock.patch.dict(sys.modules, {"__main__": fake_test}):
            self.assertTrue(trace_recorder._is_test_runner_active())
            self.assertEqual(trace_recorder.detect_trace_origin("test_foo.py"), "test")


if __name__ == "__main__":
    unittest.main()
