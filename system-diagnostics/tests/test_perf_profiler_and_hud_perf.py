#!/usr/bin/env python3
"""Tests for `perf_profiler.py`, `observations attach-perf`, and `hud_perf.js` (`OBS-166`)."""

import io
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import diagnose
import observation_assets
import observation_cli
import observation_perf
import observation_store as store
import perf_profiler


_SAMPLE_SNAPSHOTS = [
    [
        {"thread": "worker-1", "thread_id": 10, "frames": [{"func": "encode", "file": "vid.py", "line": 42}, {"func": "loop", "file": "vid.py", "line": 18}]},
        {"thread": "main", "thread_id": 1, "frames": [{"func": "wait", "file": "main.py", "line": 9}]},
    ],
    [
        {"thread": "worker-1", "thread_id": 10, "frames": [{"func": "encode", "file": "vid.py", "line": 42}, {"func": "loop", "file": "vid.py", "line": 18}]},
        {"thread": "worker-1", "thread_id": 10, "frames": [{"func": "decode", "file": "vid.py", "line": 11}, {"func": "loop", "file": "vid.py", "line": 18}]},
    ],
]

_HUD_PERF_DRIVER = r"""
const vm = require('vm');
const fs = require('fs');
const bundle = fs.readFileSync(process.argv[2], 'utf8');
let rafCalls = 0, poCalls = 0, patchCalls = [], serverCalls = 0;
function makeEl(tag) {
  return {
    tagName: tag || 'DIV', id: '', className: '', innerHTML: '', textContent: '', hidden: false, style: {},
    children: [], attrs: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return this.attrs[k] || null; },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener() {},
    insertAdjacentHTML() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}
const origFetch = async function (url, opts) {
  if (String(url).includes('/api/diagnostics/perf')) {
    serverCalls++;
    return { status: 404, ok: false, json: async () => ({ error: 'not_found' }) };
  }
  if (opts && opts.method === 'PATCH') {
    patchCalls.push({ url, opts, body: JSON.parse(opts.body) });
    return { status: 200, ok: true, json: async () => ({ id: 'OBS-001' }) };
  }
  return { status: 200, ok: true, json: async () => ({ observations: [], total: 0 }) };
};
function OrigXhr() {}
OrigXhr.prototype.open = function () {};
OrigXhr.prototype.send = function () {};
const origXhrOpen = OrigXhr.prototype.open, origXhrSend = OrigXhr.prototype.send;
function OrigWs() { this.addEventListener = function () {}; }
const win = {
  __FRONTIER_DEBUG__: true,
  location: { pathname: '/app', search: '', href: 'http://localhost/app' },
  performance: { now: () => 100 },
  requestAnimationFrame: () => { rafCalls++; return 1; },
  cancelAnimationFrame: () => {},
  PerformanceObserver: function () { poCalls++; this.observe = () => {}; this.disconnect = () => {}; },
  fetch: origFetch, XMLHttpRequest: OrigXhr, WebSocket: OrigWs,
  document: { body: makeEl('BODY'), documentElement: makeEl('HTML'), createElement: makeEl, addEventListener() {}, querySelector() { return null; } },
  addEventListener() {},
};
vm.runInNewContext(bundle, { window: win, document: win.document, Date, JSON, Promise, Math, Object, String, Number, Array, RegExp, parseInt, encodeURIComponent });
const H = win.__FRONTIER_HUD__;
if (H.perfEnabled() || rafCalls !== 0 || poCalls !== 0 || serverCalls !== 0) throw new Error('must have zero overhead when disabled');
if (win.fetch !== origFetch || H.perfAttachBtnHtml('OBS-001') !== '') throw new Error('must stay inert when disabled');
if (!H.perfChipHtml({ perf_snapshot: { fps: 55, long_tasks: 2, fetch_p95_ms: 90 } }).includes('FPS 55')) throw new Error('chip missing FPS');
H.togglePerf(true);
if (!H.perfEnabled() || rafCalls !== 1 || poCalls !== 1) throw new Error('enable did not start collectors');
if (win.fetch === origFetch || OrigXhr.prototype.open === origXhrOpen || win.WebSocket === OrigWs) throw new Error('wrappers not installed');
if (!H.perfAttachBtnHtml('OBS-001').includes('data-da="attach-perf"')) throw new Error('attach button missing when enabled');
const rec = H.buildRecord('note', 'slow');
if (!rec.perf_snapshot || rec.perf_snapshot.source !== 'hud') throw new Error('buildRecord missing perf_snapshot');
Promise.resolve(H.sampleServerPerf()).then((srv) => {
  if (srv !== null || serverCalls !== 1) throw new Error('404 /perf must degrade to null');
  return H.attachPerfTo(null, 'OBS-001');
}).then(() => {
  if (patchCalls.length !== 1 || patchCalls[0].opts.headers['X-Diagnostics-Client'] !== 'hud') throw new Error('expected PATCH with HUD header');
  H.togglePerf(false);
  if (win.fetch !== origFetch || OrigXhr.prototype.open !== origXhrOpen || OrigXhr.prototype.send !== origXhrSend || win.WebSocket !== OrigWs) throw new Error('teardown did not restore globals');
  console.log('OK');
}).catch((err) => { console.error(err); process.exit(1); });
"""


class TestPerfProfiler(unittest.TestCase):
    def test_aggregate_frame_samples_groups_threads_and_chains(self):
        report = perf_profiler.aggregate_frame_samples(_SAMPLE_SNAPSHOTS, top=5)
        self.assertEqual(report["mode"], "sample-stacks")
        self.assertEqual(report["snapshot_count"], 2)
        self.assertEqual(report["thread_count"], 2)
        worker = report["threads"][0]
        self.assertEqual(worker["thread"], "worker-1")
        self.assertEqual(worker["samples"], 3)
        self.assertEqual(worker["top_frames"][0]["func"], "encode")
        self.assertEqual(worker["top_frames"][0]["count"], 2)
        self.assertIn("encode (vid.py:42) <- loop (vid.py:18)", worker["hot_chains"][0]["chain"])
        compact = perf_profiler.format_report(report, as_json=True)
        self.assertNotIn("\n", compact)
        self.assertEqual(json.loads(compact)["thread_count"], 2)

    def test_stack_sampler_context_and_sample_stacks(self):
        gate = threading.Event()
        worker = threading.Thread(target=lambda: gate.wait(0.5), name="test-waiter", daemon=True)
        worker.start()
        try:
            with perf_profiler.StackSampler(interval_ms=10, max_frames=5) as sampler:
                threading.Event().wait(0.04)
            snaps = sampler.stop()
            self.assertGreaterEqual(len(snaps), 1)
            report = perf_profiler.aggregate_frame_samples(snaps, top=5)
            names = {t["thread"] for t in report["threads"]}
            self.assertIn("test-waiter", names)
        finally:
            gate.set()
            worker.join(timeout=1.0)

        direct = perf_profiler.sample_stacks(interval_ms=5, samples=2, max_frames=4, top=3)
        self.assertEqual(direct["snapshot_count"], 2)
        self.assertGreaterEqual(direct["thread_count"], 1)

    def test_db_audit_detects_full_scan_vs_index_and_blocks_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "sample.db"
            conn = sqlite3.connect(db_path)
            try:
                conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, user_id INTEGER, kind TEXT)")
                conn.execute("CREATE INDEX idx_events_user ON events (user_id)")
                conn.executemany(
                    "INSERT INTO events (user_id, kind) VALUES (?, ?)",
                    [(i % 5, "click" if i % 2 == 0 else "view") for i in range(25)],
                )
                conn.commit()
            finally:
                conn.close()

            report = perf_profiler.audit_sqlite_db(
                db_path,
                queries=[
                    "SELECT * FROM events WHERE kind = 'click'",
                    "SELECT * FROM events WHERE user_id = 2",
                    "DELETE FROM events",
                ],
            )
            self.assertEqual(report["mode"], "db-audit")
            self.assertEqual(report["tables"][0]["table"], "events")
            self.assertEqual(report["tables"][0]["rows"], 25)
            self.assertEqual(report["tables"][0]["index_count"], 1)
            self.assertEqual(report["queries"][0]["full_scans"], ["events"])
            self.assertEqual(report["queries"][1]["full_scans"], [])
            self.assertIn("only single SELECT/WITH", report["queries"][2]["error"])
            self.assertEqual(report["full_scan_count"], 1)

            text = perf_profiler.format_report(report, as_json=False)
            self.assertIn("FULL SCAN: events", text)

    def test_diagnose_perf_cli_subcommands(self):
        buf = io.StringIO()
        with patch.object(sys, "argv", ["diagnose.py", "perf", "sample-stacks", "--samples", "2", "--interval-ms", "5", "--json"]), redirect_stdout(buf):
            rc = diagnose.main()
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["mode"], "sample-stacks")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cli.db"
            conn = sqlite3.connect(db_path)
            try:
                conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, label TEXT)")
                conn.execute("INSERT INTO items (label) VALUES ('a'), ('b')")
                conn.commit()
            finally:
                conn.close()

            buf2 = io.StringIO()
            with patch.object(
                sys, "argv",
                ["diagnose.py", "perf", "db-audit", "--db", str(db_path), "--query", "SELECT * FROM items WHERE label='a'", "--json"],
            ), redirect_stdout(buf2):
                rc2 = diagnose.main()
            self.assertEqual(rc2, 0)
            payload = json.loads(buf2.getvalue())
            self.assertEqual(payload["full_scan_count"], 1)


class TestAttachPerf(unittest.TestCase):
    def _run_obs(self, ws: Path, argv: list[str]) -> tuple[int, str]:
        args = diagnose.build_parser().parse_args(["observations", *argv, "--path", str(ws)])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = observation_cli.cmd_observations(args)
        return rc, buf.getvalue()

    def test_attach_perf_inline_and_file_and_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            entry, _ = store.add_observation(ws, {"kind": "note", "page_path": "/app", "message": "Frame drop"})
            oid = entry["id"]

            rc, out = self._run_obs(ws, [
                "attach-perf", "--id", oid, "--json",
                "--perf-json", json.dumps({
                    "fps": 41, "long_tasks": 3, "long_task_total_ms": 210,
                    "fetch_p95_ms": 180, "ws_msg_rate": 12.5,
                    "password": "secret", "server": {"authorization": "nope", "queue": 4},
                }),
            ])
            self.assertEqual(rc, 0, out)
            saved = store.get_observation(ws, oid)
            snap = saved["perf_snapshot"]
            self.assertEqual(snap["fps"], 41)
            self.assertNotIn("password", snap)
            self.assertEqual(snap["server"], {"queue": 4})

            perf_file = ws / "perf.json"
            perf_file.write_text(json.dumps({"fps": 59, "long_tasks": 0, "db": {"full_scan_count": 2}}), encoding="utf-8")
            rc2, out2 = self._run_obs(ws, ["attach-perf", "--id", oid, "--perf-file", str(perf_file)])
            self.assertEqual(rc2, 0, out2)
            self.assertIn("FPS 59", out2)
            self.assertIn("db scans 2", out2)

            rc3, show_out = self._run_obs(ws, ["show", "--id", oid])
            self.assertEqual(rc3, 0)
            self.assertIn("perf_snapshot:", show_out)

    def test_perf_snapshot_rejects_oversized_and_invalid(self):
        with self.assertRaises(ValueError):
            observation_perf.normalize_perf_snapshot({"unknown": 1})
        with self.assertRaises(ValueError):
            observation_perf.normalize_perf_snapshot({"label": "x" * (observation_perf.MAX_PERF_BYTES + 100)})
        self.assertIsNone(observation_perf.normalize_perf_snapshot(None))

    def test_post_add_preserves_perf_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            entry, _ = store.add_observation(ws, {
                "kind": "note", "page_path": "/", "message": "Janky scroll",
                "perf_snapshot": {"fps": 28, "long_tasks": 4, "password": "drop"},
            })
            self.assertEqual(entry["perf_snapshot"]["fps"], 28)
            self.assertNotIn("password", entry["perf_snapshot"])


class TestHudPerfBundle(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is required for HUD JS checks")
    def test_hud_perf_toggle_teardown_and_attach_chip(self):
        bundle = observation_assets.hud_bundle()
        with tempfile.TemporaryDirectory() as tmp:
            bpath = Path(tmp) / "bundle.js"
            bpath.write_text(bundle, encoding="utf-8")
            dpath = Path(tmp) / "driver.js"
            dpath.write_text(_HUD_PERF_DRIVER, encoding="utf-8")
            proc = subprocess.run(["node", str(dpath), str(bpath)], capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, f"stdout={proc.stdout}\nstderr={proc.stderr}")
            self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
