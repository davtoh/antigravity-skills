#!/usr/bin/env python3
"""Unit tests for Universal Runtime Diagnostic Trace Recorder & Catalog (trace_recorder.py)."""

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import trace_recorder


class TestTraceRecorder(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="sysdiag_trace_test_"))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_fingerprint_normalization_and_deduplication(self):
        # Two messages with different memory addresses or PIDs must yield the exact same fingerprint
        fp1 = trace_recorder.generate_trace_fingerprint(
            "ValueError", "services/worker.py", "process", "Failed on item at 0x0000021A87536660 (PID 1234)"
        )
        fp2 = trace_recorder.generate_trace_fingerprint(
            "ValueError", "services/worker.py", "process", "Failed on item at 0x0000021B98647771 (PID 5678)"
        )
        self.assertEqual(fp1, fp2)
        self.assertTrue(fp1.startswith("TRC-VALUEERR-"))

    def test_extract_trace_event(self):
        try:
            raise KeyError("test_key_missing")
        except KeyError as exc:
            event = trace_recorder.extract_trace_event(
                type(exc), exc, exc.__traceback__, context={"camera_id": "cam_01"}, workspace_root=self.temp_dir
            )

        self.assertEqual(event["exception_type"], "KeyError")
        self.assertIn("test_key_missing", event["message"])
        self.assertEqual(event["context"], {"camera_id": "cam_01"})
        self.assertTrue(len(event["traceback"]) >= 1)
        self.assertTrue(event["fingerprint"].startswith("TRC-KEYERROR-"))

    def test_catalog_enrichment_without_duplicates(self):
        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)

        # Record first occurrence
        event1 = {
            "fingerprint": "TRC-IOERROR-ABC123",
            "timestamp": "2026-11-06T12:00:00Z",
            "severity": "ERROR",
            "exception_type": "IOError",
            "message": "Connection refused on port 8000",
            "culprit_file": "client.py",
            "culprit_line": 42,
            "culprit_func": "connect",
            "traceback": ["line 42"],
            "environment": {"platform": "win32"},
            "context": {"port": 8000},
        }
        issue1 = mgr.record_trace(event1)
        self.assertEqual(issue1["id"], "TRC-001")
        self.assertEqual(issue1["occurrence_count"], 1)

        # Record second occurrence of the same issue
        event2 = dict(event1)
        event2["timestamp"] = "2026-11-06T12:05:00Z"
        event2["context"] = {"port": 8001}
        issue2 = mgr.record_trace(event2)

        self.assertEqual(issue2["id"], "TRC-001")
        self.assertEqual(issue2["occurrence_count"], 2)
        self.assertEqual(issue2["last_seen"], "2026-11-06T12:05:00Z")

        # Verify catalog summary and single enriched issue
        cat = mgr.load_catalog()
        self.assertEqual(cat["summary"]["total_events"], 2)
        self.assertEqual(cat["summary"]["unique_issues"], 1)
        self.assertEqual(len(cat["issues"]), 1)
        self.assertEqual(len(cat["issues"][0]["sample_contexts"]), 2)

        # Verify daily JSONL log wrote 2 raw lines
        daily_logs = list(mgr.traces_dir.glob("trace_*.jsonl"))
        self.assertEqual(len(daily_logs), 1)
        lines = daily_logs[0].read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(len(lines), 2)

    def test_cmd_traces_cli(self):
        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        mgr.record_trace({
            "fingerprint": "TRC-RUNTIME-112233",
            "timestamp": "2026-11-06T12:00:00Z",
            "severity": "ERROR",
            "exception_type": "RuntimeError",
            "message": "Buffer overflow",
            "culprit_file": "buf.py",
            "culprit_line": 10,
            "culprit_func": "push",
            "traceback": [],
            "environment": {},
            "context": {},
        })

        class Args:
            path = str(self.temp_dir)
            recent = 5
            json = True
            clear = False

        res = trace_recorder.cmd_traces(Args())
        self.assertEqual(res, 0)

        # Test clear
        Args.json = False
        Args.clear = True
        res_clear = trace_recorder.cmd_traces(Args())
        self.assertEqual(res_clear, 0)
        self.assertFalse(mgr.catalog_path.exists())

    def test_scaffold_connector(self):
        class Args:
            path = str(self.temp_dir)
            recent = 5
            json = False
            clear = False
            scaffold = "fastapi"
            dest = "services"

        res = trace_recorder.cmd_traces(Args())
        self.assertEqual(res, 0)
        bridge_file = self.temp_dir / "services" / "diagnostic_bridge.py"
        self.assertTrue(bridge_file.exists())
        self.assertIn("DiagnosticTraceMiddleware", bridge_file.read_text(encoding="utf-8"))

    def test_asgi_middleware(self):
        import asyncio
        from trace_middleware import DiagnosticTraceMiddleware

        async def faulty_app(scope, receive, send):
            raise KeyError("missing_param_in_request")

        middleware = DiagnosticTraceMiddleware(faulty_app, workspace_root=self.temp_dir)
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/infer",
            "client": ("127.0.0.1", 54321),
        }

        with self.assertRaises(KeyError):
            asyncio.run(middleware(scope, None, None))

        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        cat = mgr.load_catalog()
        self.assertEqual(cat["summary"]["total_events"], 1)
        issue = cat["issues"][0]
        self.assertEqual(issue["exception_type"], "KeyError")
        self.assertEqual(issue["sample_contexts"][0]["http_path"], "/api/v1/infer")
        self.assertEqual(issue["sample_contexts"][0]["http_method"], "POST")


class TestRecordingIdStamping(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp(prefix="sysdiag_rec_")).resolve()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _events(self):
        out = []
        for f in (self.temp_dir / ".diagnostics" / "traces").glob("trace_*.jsonl"):
            out += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        return out

    def test_asgi_stamps_recording_id(self):
        import asyncio
        import trace_middleware

        async def boom(scope, receive, send):
            raise RuntimeError("asgi boom")

        mw = trace_middleware.DiagnosticTraceMiddleware(boom, workspace_root=self.temp_dir)
        scope = {"type": "http", "path": "/x", "method": "GET", "client": ("127.0.0.1", 1),
                 "headers": [(b"X-Debug-Recording-Id", b"rec-8f3a2c")]}
        with self.assertRaises(RuntimeError):
            asyncio.run(mw(scope, None, None))
        self.assertEqual(self._events()[-1]["context"]["recording_id"], "rec-8f3a2c")

    def test_wsgi_stamps_and_rejects_bad_ids(self):
        import trace_middleware

        def boom(environ, start_response):
            raise RuntimeError("wsgi boom")

        mw = trace_middleware.DiagnosticWSGIMiddleware(boom, workspace_root=self.temp_dir)
        for rid in ("rec-abc123", "bad id!<script>", "x" * 200, "réc-1", ""):
            with self.assertRaises(RuntimeError):
                mw({"REQUEST_METHOD": "GET", "PATH_INFO": "/", "HTTP_X_DEBUG_RECORDING_ID": rid}, None)
        ctxs = [e["context"] for e in self._events()]
        self.assertTrue(any(c.get("recording_id") == "rec-abc123" for c in ctxs))
        self.assertFalse(any(c.get("recording_id") not in (None, "rec-abc123") for c in ctxs))

    def test_no_header_means_no_key(self):
        import trace_middleware

        def boom(environ, start_response):
            raise RuntimeError("plain")

        mw = trace_middleware.DiagnosticWSGIMiddleware(boom, workspace_root=self.temp_dir)
        with self.assertRaises(RuntimeError):
            mw({"REQUEST_METHOD": "GET", "PATH_INFO": "/"}, None)
        self.assertNotIn("recording_id", self._events()[-1]["context"])

    def test_traces_show_alias_and_id_filter(self):
        import contextlib, io, types
        import trace_cli

        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        mgr.record_trace({"fingerprint": "TRC-RT-1", "timestamp": "2026-11-06T12:00:00Z", "severity": "ERROR", "exception_type": "RuntimeError", "message": "first boom", "culprit_file": "a.py", "culprit_line": 1, "culprit_func": "f", "traceback": [], "environment": {}, "context": {}})
        mgr.record_trace({"fingerprint": "TRC-VE-2", "timestamp": "2026-11-06T12:01:00Z", "severity": "ERROR", "exception_type": "ValueError", "message": "second boom", "culprit_file": "b.py", "culprit_line": 2, "culprit_func": "g", "traceback": [], "environment": {}, "context": {}})

        buf = io.StringIO()
        args = types.SimpleNamespace(path=str(self.temp_dir), action="show", issue_id="TRC-002", json=True, clear=False, scaffold=None, with_observations=False, recent=5, note=None)
        with contextlib.redirect_stdout(buf):
            rc = trace_cli.cmd_traces(args, trace_recorder.TraceCatalogManager)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual([i["id"] for i in payload["issues"]], ["TRC-002"])

        miss_buf = io.StringIO()
        miss_args = types.SimpleNamespace(path=str(self.temp_dir), action="show", issue_id="TRC-999", json=False, clear=False, scaffold=None, with_observations=False, recent=5, note=None)
        with contextlib.redirect_stdout(miss_buf):
            rc_miss = trace_cli.cmd_traces(miss_args, trace_recorder.TraceCatalogManager)
        self.assertEqual(rc_miss, 1)

    def test_traces_numeric_action_and_limit_alias(self):
        import argparse, contextlib, io
        import trace_cli

        mgr = trace_recorder.TraceCatalogManager(self.temp_dir)
        for idx in range(3):
            mgr.record_trace({"fingerprint": f"TRC-N-{idx}", "timestamp": f"2026-11-06T12:0{idx}:00Z", "severity": "ERROR", "exception_type": "RuntimeError", "message": f"m{idx}", "culprit_file": "a.py", "culprit_line": idx + 1, "culprit_func": "f", "traceback": [], "environment": {}, "context": {}})

        p = argparse.ArgumentParser()
        sub = p.add_subparsers(dest="sub")
        trace_cli.register_parser(sub)
        parsed_num = p.parse_args(["traces", "2", "--path", str(self.temp_dir), "--json"])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = trace_cli.cmd_traces(parsed_num, trace_recorder.TraceCatalogManager)
        self.assertEqual(rc, 0)
        self.assertEqual(parsed_num.recent, 2)

        parsed_lim = p.parse_args(["traces", "--limit", "1", "-n", "1"])
        self.assertEqual(parsed_lim.recent, 1)

    def test_extract_trace_event_context_location_fallback(self):
        ev = trace_recorder.extract_trace_event(
            RuntimeError,
            RuntimeError("probe failed"),
            None,
            context={"pathname": str(self.temp_dir / "services" / "cam.py"), "lineno": 146, "logger": "cam_boot"},
            workspace_root=self.temp_dir,
        )
        self.assertEqual(ev["culprit_file"], "services/cam.py")
        self.assertEqual(ev["culprit_line"], 146)
        self.assertEqual(ev["culprit_func"], "cam_boot")


if __name__ == "__main__":
    unittest.main()

