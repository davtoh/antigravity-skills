"""Direct tests for runtime_runner.py (process spawn is stubbed)."""
import argparse
import contextlib
import io
import os
from unittest import mock
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_runner as rr


class RuntimeRunnerTests(unittest.TestCase):
    def test_register_parser(self):
        p = argparse.ArgumentParser()
        rr.register_parser(p.add_subparsers(dest="cmd"))
        a = p.parse_args(["run", "--", "echo", "hi"])
        self.assertEqual(a.cmd, "run")
        self.assertEqual(a.command, ["--", "echo", "hi"])

    def test_no_command_returns_1(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(rr.cmd_run(argparse.Namespace(command=["--"])), 1)
        self.assertIn("No command specified", err.getvalue())

    def test_injects_bootstrap_into_pythonpath(self):
        with mock.patch.object(rr, "run_native", return_value=7) as rn, \
             mock.patch.dict(os.environ, {"PYTHONPATH": "/prev"}), contextlib.redirect_stdout(io.StringIO()):
            rc = rr.cmd_run(argparse.Namespace(command=["--", "echo", "hi"]))
        self.assertEqual(rc, 7)
        cmd = rn.call_args.args[0]
        self.assertEqual(cmd, ["echo", "hi"])
        pp = rn.call_args.kwargs["env"]["PYTHONPATH"].split(os.pathsep)
        self.assertEqual(Path(pp[0]).name, "bootstrap")
        self.assertEqual(pp[1], str(SCRIPTS_DIR))
        self.assertEqual(pp[-1], "/prev")

    def test_spawn_failure_returns_1(self):
        with mock.patch.object(rr, "run_native", side_effect=OSError("nope")), \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rr.cmd_run(argparse.Namespace(command=["x"])), 1)


if __name__ == "__main__":
    unittest.main()
