#!/usr/bin/env python3
"""Unit tests for credential redaction in trace_redact, trace_recorder, and trace_cli."""

import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import trace_cli
import trace_recorder
import trace_redact


class TestTraceCredentialRedaction(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="sysdiag_redact_")).resolve()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _raw_event(self, msg: str, ctx: dict | None = None, tb: list[str] | None = None) -> dict:
        return {
            "fingerprint": "TRC-RT-SEC1",
            "timestamp": "2026-12-27T12:00:00Z",
            "severity": "ERROR",
            "exception_type": "RuntimeError",
            "message": msg,
            "culprit_file": "net.py",
            "culprit_line": 12,
            "culprit_func": "connect",
            "traceback": tb or [],
            "environment": {},
            "context": ctx or {},
        }

    def test_extract_and_record_scrub_uris_bearer_query_and_context(self):
        msg = (
            "fail rtsp://admin:s3cr3t@10.0.0.1:554/stream "
            "and https://alice:p@ss@api.example.com/v1?token=tok1&password=pw2&api_key=ak3&page=2 "
            "hdr Authorization: Bearer eyJhbGci.123.xyz"
        )
        ev1 = trace_recorder.extract_trace_event(
            RuntimeError, RuntimeError(msg), None,
            context={"url": "http://u:p@host/x?API_KEY=k9&access_token=a1", "Authorization": "Bearer secret-tok"},
            workspace_root=self.temp_dir,
        )
        ev2 = trace_recorder.extract_trace_event(
            RuntimeError, RuntimeError(msg.replace("s3cr3t", "other9").replace("tok1", "tok2")), None,
            workspace_root=self.temp_dir,
        )
        self.assertEqual(ev1["fingerprint"], ev2["fingerprint"])
        blob = json.dumps(ev1)
        for secret in ("admin:s3cr3t", "alice:p@ss", "tok1", "pw2", "ak3", "eyJhbGci.123.xyz", "u:p@", "k9", "a1", "secret-tok"):
            self.assertNotIn(secret, blob)
        self.assertIn("rtsp://<redacted>@10.0.0.1:554/stream", ev1["message"])
        self.assertIn("token=<redacted>&password=<redacted>&api_key=<redacted>&page=2", ev1["message"])
        self.assertIn("Authorization: Bearer <redacted>", ev1["message"])
        self.assertEqual(ev1["context"]["Authorization"], "<redacted>")

        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        mgr.record_trace(self._raw_event(msg, {"password": "pw_ctx"}, ["url = 'rtsp://r:p@1.2.3.4/s'"]))
        for p in [mgr.catalog_path, *mgr.traces_dir.glob("trace_*.jsonl")]:
            txt = p.read_text(encoding="utf-8")
            for secret in ("admin:s3cr3t", "tok1", "pw_ctx", "r:p@"):
                self.assertNotIn(secret, txt)

    def test_cli_render_scrubs_legacy_unredacted_catalog_and_keeps_prose(self):
        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        legacy = {
            "schema_version": "1.0", "workspace": str(self.temp_dir), "updated_at": "2026-12-27T00:00:00Z",
            "summary": {"total_events": 1, "unique_issues": 1, "active": 1, "resolved": 0},
            "issues": [{
                "id": "TRC-001", "fingerprint": "TRC-OLD-1", "exception_type": "IOError",
                "culprit_file": "c.py", "culprit_line": 9, "culprit_func": "f",
                "first_seen": "2026-12-27T00:00:00Z", "last_seen": "2026-12-27T00:00:00Z",
                "occurrence_count": 1, "status": "active",
                "sample_messages": ["Bearer token expired at http://example.com:8080/users/@alice rtsp://cam:pw@10.0.0.2/s?token=leg1 Authorization: Bearer leg.tok"],
                "sample_contexts": [{"api_key": "leg_key", "note": "ok"}],
            }],
        }
        mgr.catalog_path.write_text(json.dumps(legacy), encoding="utf-8")
        for as_json in (False, True):
            buf = io.StringIO()
            args = types.SimpleNamespace(path=str(self.temp_dir), action="list", issue_id=None, json=as_json, clear=False, scaffold=None, with_observations=False, recent=5, note=None)
            with contextlib.redirect_stdout(buf):
                self.assertEqual(trace_cli.cmd_traces(args, trace_recorder.TraceCatalogManager), 0)
            out = buf.getvalue()
            for secret in ("cam:pw@", "leg1", "leg.tok", "leg_key"):
                self.assertNotIn(secret, out)
            self.assertIn("Bearer token expired", out)
            self.assertIn("/users/@alice", out)
            self.assertIn("<redacted>", out)

    def test_idempotency_and_bare_bearer_token(self):
        once = trace_redact.redact_text(
            "got Bearer eyJhbGci.123.xyz and https://u:p@h/x?token=abc&api_key=def"
        )
        self.assertNotIn("eyJhbGci.123.xyz", once)
        self.assertNotIn("u:p@", once)
        self.assertNotIn("abc", once)
        self.assertNotIn("def", once)
        self.assertEqual(trace_redact.redact_text(once), once)
        # Non-mutating check
        original = {"Authorization": "Bearer secret-1", "nested": [{"password": "p1", "ok": "v"}]}
        scrubbed = trace_redact.redact_value(original)
        self.assertEqual(original["Authorization"], "Bearer secret-1")
        self.assertEqual(scrubbed["Authorization"], "<redacted>")
        self.assertEqual(scrubbed["nested"][0]["password"], "<redacted>")
        self.assertEqual(scrubbed["nested"][0]["ok"], "v")


if __name__ == "__main__":
    unittest.main()
