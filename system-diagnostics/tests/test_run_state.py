#!/usr/bin/env python3
"""Unit tests for run_state.py / runs_cli.py state transitions."""

from __future__ import annotations

import argparse
import io
import os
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

    def test_runs_cli(self) -> None:
        run_state.run_tracked(self.root, "audit", lambda r: print("x\ny\nz") or 0)
        rid = self._only_state()["id"]
        def call(**kw):
            ns = argparse.Namespace(root=str(self.root), json=False, **kw)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = runs_cli.cmd_runs(ns)
            return rc, buf.getvalue()
        rc, out = call(runs_action="list")
        self.assertIn(rid, out)
        rc, out = call(runs_action="status", run_id=rid)
        self.assertIn('"status": "done"', out)
        rc, out = call(runs_action="tail", run_id=rid, lines=2)
        self.assertEqual(out.strip().splitlines(), ["y", "z"])
        self.assertEqual(call(runs_action="status", run_id="nope")[0], 1)


if __name__ == "__main__":
    unittest.main()
