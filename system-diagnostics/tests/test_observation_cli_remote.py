"""Direct tests for observation_cli_remote.py (no network: pull/verify are stubbed)."""
import argparse
import contextlib
import io
import json
import tempfile
from unittest import mock
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import observation_cli_remote as rem


def ns(**kw):
    base = dict(url=None, allow_remote=False, timeout=1.0, token=None, status=None, kind=None, json=False, resolve=None)
    base.update(kw)
    return argparse.Namespace(**base)


def run(fn, a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(Path(tempfile.mkdtemp()).resolve(), a)
    return rc, buf.getvalue()


class ObservationCliRemoteTests(unittest.TestCase):
    def test_add_flags_and_handlers(self):
        p = argparse.ArgumentParser()
        rem.add_flags(p)
        a = p.parse_args(["--url", "http://127.0.0.1:1", "--timeout", "2"])
        self.assertEqual((a.url, a.timeout, a.allow_remote), ("http://127.0.0.1:1", 2.0, False))
        self.assertEqual(set(rem.HANDLERS), set(rem.ACTIONS))

    def test_missing_url_is_usage_error(self):
        for fn in (rem.HANDLERS["pull"], rem.HANDLERS["verify-connector"]):
            rc, out = run(fn, ns())
            self.assertEqual(rc, 2)
            self.assertIn("--url is required", out)

    def test_pull_json_and_errors(self):
        counts = {"new": 2, "updated": 1, "unchanged": 0, "conflicts": [], "resolved": [], "dropped_links": [{"id": "OBS-009", "link": "OBS-002"}], "truncated": False}
        with mock.patch.object(rem.pull, "check_url", return_value=None), \
             mock.patch.object(rem.pull, "pull", return_value=counts):
            rc, out = run(rem.HANDLERS["pull"], ns(url="u", json=True))
            self.assertEqual((rc, json.loads(out)["pulled"]), (0, 3))
            rc, out = run(rem.HANDLERS["pull"], ns(url="u"))
            self.assertIn("pulled 3 (new 2", out)
            self.assertIn("OBS-009 -> OBS-002", out)
        with mock.patch.object(rem.pull, "check_url", return_value=None), \
             mock.patch.object(rem.pull, "pull", side_effect=rem.pull.PullError("boom")):
            rc, out = run(rem.HANDLERS["pull"], ns(url="u"))
            self.assertEqual(rc, 1)
            self.assertIn("nothing written", out)
        with mock.patch.object(rem.pull, "check_url", side_effect=rem.pull.PullUsageError("remote")):
            self.assertEqual(run(rem.HANDLERS["pull"], ns(url="u"))[0], 2)

    def test_verify_conformant_and_not(self):
        res = [{"check": "c1", "result": "PASS", "detail": ""}]
        with mock.patch.object(rem.verify, "run", return_value=res), \
             mock.patch.object(rem.verify, "passed", return_value=True):
            rc, out = run(rem.HANDLERS["verify-connector"], ns(url="u"))
            self.assertEqual(rc, 0)
            self.assertIn("CONFORMANT", out)
        with mock.patch.object(rem.verify, "run", return_value=res), \
             mock.patch.object(rem.verify, "passed", return_value=False):
            rc, out = run(rem.HANDLERS["verify-connector"], ns(url="u", json=True))
            self.assertEqual((rc, json.loads(out)["ok"]), (1, False))


if __name__ == "__main__":
    unittest.main()
