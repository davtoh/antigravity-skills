#!/usr/bin/env python3
"""Unit tests for run_state.py / runs_cli.py state transitions."""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import run_state
import runs_cli


class TestRunState(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def _only_state(self) -> dict:
        runs = run_state.list_runs(self.root)
        self.assertEqual(len(runs), 1)
        return runs[0]

    def test_done(self) -> None:
        def fn(run):
            run.update(stage="work")
            print("hello")
            return 0
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(run_state.run_tracked(self.root, "audit", fn), 0)
        s = self._only_state()
        self.assertEqual((s["status"], s["exit_code"]), ("done", 0))
        log = run_state.runs_root(self.root) / s["id"] / "output.log"
        self.assertIn("hello", log.read_text(encoding="utf-8"))
        self.assertIn("hello", buf.getvalue())

    def test_error_nonzero_and_exception(self) -> None:
        self.assertEqual(run_state.run_tracked(self.root, "a", lambda r: 3), 3)
        def boom(run):
            raise ValueError("bad")
        self.assertEqual(run_state.run_tracked(self.root, "b", boom), 1)
        statuses = {s["command"]: s for s in run_state.list_runs(self.root)}
        self.assertEqual(statuses["a"]["status"], "error")
        self.assertEqual(statuses["b"]["status"], "error")
        log = run_state.runs_root(self.root) / statuses["b"]["id"] / "output.log"
        self.assertIn("ValueError: bad", log.read_text(encoding="utf-8"))

    def test_killed(self) -> None:
        def fn(run):
            raise KeyboardInterrupt
        self.assertEqual(run_state.run_tracked(self.root, "k", fn), 143)
        self.assertEqual(self._only_state()["status"], "killed")

    def test_quiet_summary_is_bounded_and_log_is_full(self) -> None:
        def fn(run):
            for i in range(200):
                print(f"line {i}")
            return 0
        buf = io.StringIO()
        run_state.run_tracked(self.root, "q", fn, quiet=True, summary_out=buf)
        out = buf.getvalue().splitlines()
        self.assertLessEqual(len(out), run_state.SUMMARY_MAX_LINES)
        self.assertTrue(any("log:" in ln and "output.log" in ln for ln in out))
        s = self._only_state()
        log = run_state.runs_root(self.root) / s["id"] / "output.log"
        self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 200)

    def test_timeout_in_subprocess(self) -> None:
        code = (
            "import sys,time;sys.path.insert(0,sys.argv[1]);import run_state;from pathlib import Path;"
            "run_state.run_tracked(Path(sys.argv[2]),'slow',lambda r:time.sleep(30),timeout=0.5)"
        )
        start = time.time()
        proc = subprocess.run([sys.executable, "-c", code, str(SCRIPTS_DIR), str(self.root)],
                              capture_output=True, text=True, timeout=20)
        self.assertLess(time.time() - start, 15)
        self.assertEqual(proc.returncode, 124)
        s = self._only_state()
        self.assertEqual((s["status"], s["exit_code"]), ("timeout", 124))
        tc = json.loads((self.root / ".diagnostics" / "trace_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(tc["issues"][0]["exception_type"], "TimeoutError")

    def test_list_runs_skips_corrupt_state(self) -> None:
        run_state.run_tracked(self.root, "good", lambda r: 0)
        for name, body in (("20000101-000000-bad", "{not json"), ("20000101-000001-arr", "[1, 2]")):
            d = run_state.runs_root(self.root) / name
            d.mkdir()
            (d / "state.json").write_text(body, encoding="utf-8")
        runs = run_state.list_runs(self.root)
        self.assertEqual([r["command"] for r in runs], ["good"])

    def test_quiet_timeout_summary_goes_to_caller_stdout(self) -> None:
        code = (
            "import sys,time;sys.path.insert(0,sys.argv[1]);import run_state;from pathlib import Path;"
            "run_state.run_tracked(Path(sys.argv[2]),'slow',lambda r:time.sleep(30),quiet=True,timeout=0.5)"
        )
        proc = subprocess.run([sys.executable, "-c", code, str(SCRIPTS_DIR), str(self.root)],
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(proc.returncode, 124)
        self.assertIn("timeout (exit 124)", proc.stdout)
        self.assertNotIn("timeout (exit 124)", proc.stderr)
        log = run_state.runs_root(self.root) / self._only_state()["id"] / "output.log"
        self.assertNotIn("timeout (exit 124)", log.read_text(encoding="utf-8"))

    def test_nested_run_tracked_restores_prior_active(self) -> None:
        seen = {}
        def inner(run):
            seen["inner"] = run_state.ACTIVE is run
            return 0
        def outer(run):
            run_state.run_tracked(self.root, "inner", inner)
            seen["outer"] = run_state.ACTIVE is run
            return 0
        run_state.run_tracked(self.root, "outer", outer)
        self.assertEqual(seen, {"inner": True, "outer": True})
        self.assertIsNone(run_state.ACTIVE)

    def test_exit_124_records_timeout_status(self) -> None:
        self.assertEqual(run_state.run_tracked(self.root, "tests", lambda r: 124), 124)
        s = self._only_state()
        self.assertEqual((s["status"], s["exit_code"]), ("timeout", 124))
        tc = json.loads((self.root / ".diagnostics" / "trace_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(tc["issues"][0]["exception_type"], "TimeoutError")

    def test_run_records_pid_and_reaps_dead_pid_orphan(self) -> None:
        from unittest.mock import patch
        run_state.run_tracked(self.root, "ok", lambda r: 0)
        self.assertEqual(self._only_state().get("pid"), os.getpid())
        dead_dir = run_state.runs_root(self.root) / "20260101-000000-dead01"
        dead_dir.mkdir(parents=True)
        (dead_dir / "state.json").write_text(json.dumps({
            "id": "20260101-000000-dead01", "command": "tests", "status": "running",
            "stage": "running", "exit_code": None, "pid": 999999,
            "started_at": run_state._now(), "last_progress_at": run_state._now(),
        }), encoding="utf-8")
        live_dir = run_state.runs_root(self.root) / "20260101-000001-live01"
        live_dir.mkdir(parents=True)
        (live_dir / "state.json").write_text(json.dumps({
            "id": "20260101-000001-live01", "command": "ci", "status": "running",
            "stage": "running", "exit_code": None, "pid": os.getpid(),
            "started_at": run_state._now(), "last_progress_at": run_state._now(),
        }), encoding="utf-8")
        with patch.object(run_state, "_is_pid_alive", side_effect=lambda p: p == os.getpid()):
            runs = {r["id"]: r for r in run_state.list_runs(self.root)}
        dead = runs["20260101-000000-dead01"]
        self.assertEqual((dead["status"], dead["stage"], dead["exit_code"], dead["reaped"]), ("killed", "orphaned", 137, True))
        persisted = run_state.read_state(dead_dir)
        self.assertEqual(persisted["status"], "killed")
        self.assertEqual(runs["20260101-000001-live01"]["status"], "running")

    def test_legacy_running_without_pid_reaped_only_when_stale(self) -> None:
        old_dir = run_state.runs_root(self.root) / "20200101-000000-old001"
        fresh_dir = run_state.runs_root(self.root) / "20261220-000000-fresh1"
        for d, ts in ((old_dir, "2020-01-01T00:00:00Z"), (fresh_dir, run_state._now())):
            d.mkdir(parents=True)
            (d / "state.json").write_text(json.dumps({
                "id": d.name, "command": "scan", "status": "running",
                "stage": "running", "exit_code": None, "started_at": ts, "last_progress_at": ts,
            }), encoding="utf-8")
        runs = {r["id"]: r for r in run_state.list_runs(self.root, stale_seconds=60)}
        self.assertEqual((runs[old_dir.name]["status"], runs[old_dir.name]["stage"]), ("killed", "orphaned"))
        self.assertEqual(runs[fresh_dir.name]["status"], "running")


class TestRunsCli(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def _cli(self, **kw) -> tuple[int, str]:
        ns = argparse.Namespace(root=str(self.root), json=False, **kw)
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = runs_cli.cmd_runs(ns)
        return rc, buf.getvalue()

    def test_runs_cli(self) -> None:
        run_state.run_tracked(self.root, "audit", lambda r: print("x\ny\nz") or 0)
        rid = run_state.list_runs(self.root)[0]["id"]
        rc, out = self._cli(runs_action="list")
        self.assertIn(rid, out)
        rc, out = self._cli(runs_action="status", run_id=rid)
        self.assertIn('"status": "done"', out)
        rc, out = self._cli(runs_action="tail", run_id=rid, lines=2)
        self.assertEqual(out.strip().splitlines(), ["y", "z"])
        self.assertEqual(self._cli(runs_action="status", run_id="nope")[0], 1)

    def test_runs_cli_list_marks_orphaned_run(self) -> None:
        from unittest.mock import patch
        dead_dir = run_state.runs_root(self.root) / "20260101-000000-dead02"
        dead_dir.mkdir(parents=True)
        (dead_dir / "state.json").write_text(json.dumps({
            "id": dead_dir.name, "command": "ci", "status": "running",
            "stage": "running", "exit_code": None, "pid": 888888,
            "started_at": run_state._now(), "last_progress_at": run_state._now(),
        }), encoding="utf-8")
        with patch.object(run_state, "_is_pid_alive", return_value=False):
            rc, out = self._cli(runs_action="list")
        self.assertEqual(rc, 0)
        self.assertIn("killed", out)
        self.assertIn("[orphaned]", out)

    def test_runs_cli_rejects_traversal_ids(self) -> None:
        outside = self.root / ".diagnostics" / "secret"
        outside.mkdir(parents=True)
        (outside / "state.json").write_text('{"id": "secret"}', encoding="utf-8")
        run_state.runs_root(self.root).mkdir(parents=True, exist_ok=True)
        for bad in ("../secret", "..", "a/b", "a\\b", ""):
            rc, out = self._cli(runs_action="status", run_id=bad)
            self.assertEqual(rc, 1, bad)
            self.assertIn("invalid run id", out)
            self.assertNotIn('"secret"', out)

    def test_runs_subparsers_accept_root_and_json_after_action(self) -> None:
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        runs_cli.register_parser(sub)
        for argv in (
            ["runs", "list", "--root", str(self.root), "--json"],
            ["runs", "list", "--path", str(self.root), "--json"],
            ["runs", "--root", str(self.root), "--json", "list"],
            ["runs", "--path", str(self.root), "list"],
            ["runs", "status", "rid1", "--root", str(self.root), "--json"],
            ["runs", "tail", "rid1", "--lines", "10", "--root", str(self.root)],
        ):
            args = parser.parse_args(argv)
            self.assertEqual(args.root, str(self.root), argv)
            if "--json" in argv:
                self.assertTrue(args.json, argv)


if __name__ == "__main__":
    unittest.main()
