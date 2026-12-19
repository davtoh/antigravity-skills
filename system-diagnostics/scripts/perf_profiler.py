#!/usr/bin/env python3
"""Reusable stdlib empirical bottleneck profiler (`diagnose.py perf`).

Provides:
- `sample-stacks`: `sys._current_frames()` thread-stack sampling grouped by thread + hot call chains.
- `db-audit --db <path>`: SQLite table row counts + `EXPLAIN QUERY PLAN` full-table-scan detector.
- `format_report`: compact JSON or human-readable report formatter.

Zero external dependencies; Python 3.10+ stdlib only.
"""

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import json
import re
import sqlite3
import sys
import threading
import time
from typing import Any
from urllib.parse import quote

DEFAULT_INTERVAL_MS = 25
DEFAULT_SAMPLES = 20
DEFAULT_MAX_FRAMES = 8
DEFAULT_TOP = 10
_SAFE_SQL_RE = re.compile(r"^\s*(?:SELECT|WITH)\b", re.IGNORECASE)
_SCAN_RE = re.compile(r"\bSCAN(?:\s+TABLE)?\s+([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
_INDEX_RE = re.compile(r"\bUSING\s+(?:COVERING\s+)?(?:INTEGER\s+PRIMARY\s+KEY|INDEX)\b", re.IGNORECASE)
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _extract_chain(frame: Any, max_frames: int) -> list[dict[str, Any]]:
    """Walk `f_back` from leaf frame up to *max_frames* entries."""
    chain: list[dict[str, Any]] = []
    cur = frame
    while cur is not None and len(chain) < max(1, max_frames):
        code = cur.f_code
        chain.append({
            "func": code.co_name,
            "file": Path(code.co_filename).name,
            "line": int(cur.f_lineno),
        })
        cur = cur.f_back
    return chain


def capture_thread_frames(max_frames: int = DEFAULT_MAX_FRAMES) -> list[dict[str, Any]]:
    """Capture one `sys._current_frames()` snapshot across all live threads."""
    thread_names = {t.ident: t.name for t in threading.enumerate() if t.ident is not None}
    frames = sys._current_frames()
    snap: list[dict[str, Any]] = []
    for tid, frame in frames.items():
        snap.append({
            "thread_id": tid,
            "thread": thread_names.get(tid, f"thread-{tid}"),
            "frames": _extract_chain(frame, max_frames),
        })
    return snap


def _fmt_frame(entry: dict[str, Any]) -> str:
    return f"{entry.get('func', '?')} ({entry.get('file', '?')}:{entry.get('line', 0)})"


def _summarize_thread(
    thread_name: str,
    thread_id: int | str,
    chains: list[list[dict[str, Any]]],
    top: int,
) -> dict[str, Any]:
    total = len(chains)
    leaf_counts: Counter[tuple[str, str, int]] = Counter()
    chain_counts: Counter[str] = Counter()
    for chain in chains:
        if not chain:
            continue
        leaf = chain[0]
        leaf_counts[(str(leaf.get("func", "?")), str(leaf.get("file", "?")), int(leaf.get("line", 0)))] += 1
        sig = " <- ".join(_fmt_frame(f) for f in chain)
        chain_counts[sig] += 1
    top_frames = [
        {"func": fn, "file": fl, "line": ln, "count": cnt, "share": round(cnt / total, 3)}
        for (fn, fl, ln), cnt in leaf_counts.most_common(top)
    ]
    hot_chains = [
        {"chain": sig, "count": cnt, "share": round(cnt / total, 3)}
        for sig, cnt in chain_counts.most_common(top)
    ]
    return {
        "thread": thread_name,
        "thread_id": thread_id,
        "samples": total,
        "top_frames": top_frames,
        "hot_chains": hot_chains,
    }


def aggregate_frame_samples(
    snapshots: list[list[dict[str, Any]]],
    top: int = DEFAULT_TOP,
) -> dict[str, Any]:
    """Aggregate raw thread-frame snapshots into per-thread hot frames and call chains."""
    grouped: dict[tuple[str, int | str], list[list[dict[str, Any]]]] = {}
    for snap in snapshots:
        for item in snap:
            if not isinstance(item, dict):
                continue
            key = (str(item.get("thread") or f"thread-{item.get('thread_id')}"), item.get("thread_id", 0))
            frames = item.get("frames") or []
            if isinstance(frames, list) and frames:
                grouped.setdefault(key, []).append(frames)
    threads = [
        _summarize_thread(name, tid, chains, max(1, top))
        for (name, tid), chains in grouped.items()
    ]
    threads.sort(key=lambda t: (-t["samples"], t["thread"]))
    return {
        "mode": "sample-stacks",
        "snapshot_count": len(snapshots),
        "thread_count": len(threads),
        "threads": threads,
    }


class StackSampler:
    """Context-managed background `sys._current_frames()` sampler."""

    def __init__(
        self,
        interval_ms: int = DEFAULT_INTERVAL_MS,
        max_frames: int = DEFAULT_MAX_FRAMES,
        max_samples: int = 2000,
    ) -> None:
        self.interval_s = max(0.005, interval_ms / 1000.0)
        self.max_frames = max(1, max_frames)
        self.max_samples = max(1, max_samples)
        self.stop_event = threading.Event()
        self._lock = threading.Lock()
        self._snapshots: list[list[dict[str, Any]]] = []
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        while not self.stop_event.is_set():
            snap = capture_thread_frames(self.max_frames)
            with self._lock:
                if len(self._snapshots) >= self.max_samples:
                    break
                self._snapshots.append(snap)
            self.stop_event.wait(self.interval_s)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self.stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="perf-stack-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> list[list[dict[str, Any]]]:
        self.stop_event.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None
        with self._lock:
            return list(self._snapshots)

    def __enter__(self) -> "StackSampler":
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.stop()


def sample_stacks(
    interval_ms: int = DEFAULT_INTERVAL_MS,
    samples: int = DEFAULT_SAMPLES,
    max_frames: int = DEFAULT_MAX_FRAMES,
    top: int = DEFAULT_TOP,
) -> dict[str, Any]:
    """Take *samples* thread-stack snapshots spaced by *interval_ms* and aggregate them."""
    count = max(1, samples)
    wait_s = max(0.0, interval_ms / 1000.0)
    gate = threading.Event()
    t0 = time.monotonic()
    snaps: list[list[dict[str, Any]]] = []
    for idx in range(count):
        snaps.append(capture_thread_frames(max_frames))
        if idx + 1 < count and wait_s > 0:
            gate.wait(wait_s)
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 2)
    report = aggregate_frame_samples(snaps, top=top)
    report["interval_ms"] = interval_ms
    report["elapsed_ms"] = elapsed_ms
    return report


def _is_full_table_scan(detail: str) -> str | None:
    """Return scanned table name if an `EXPLAIN QUERY PLAN` row is a full scan."""
    match = _SCAN_RE.search(detail)
    if not match or _INDEX_RE.search(detail):
        return None
    return match.group(1)


def _explain_query(conn: sqlite3.Connection, sql: str) -> dict[str, Any]:
    cleaned = sql.strip().rstrip(";")
    if not _SAFE_SQL_RE.match(cleaned) or ";" in cleaned:
        return {"sql": cleaned, "error": "only single SELECT/WITH queries are allowed", "full_scans": [], "plan": []}
    try:
        rows = conn.execute(f"EXPLAIN QUERY PLAN {cleaned}").fetchall()
    except sqlite3.Error as exc:
        return {"sql": cleaned, "error": str(exc), "full_scans": [], "plan": []}
    plan_lines = [str(r[-1]) for r in rows]
    scans = [tbl for line in plan_lines if (tbl := _is_full_table_scan(line))]
    return {"sql": cleaned, "plan": plan_lines, "full_scans": scans}


def _collect_table_stats(conn: sqlite3.Connection, max_tables: int) -> list[dict[str, Any]]:
    names = [
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    ]
    tables: list[dict[str, Any]] = []
    for name in names[:max(1, max_tables)]:
        if not _IDENT_RE.match(name):
            continue
        row_count = int(conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
        idx_rows = conn.execute(f'PRAGMA index_list("{name}")').fetchall()
        indexes = [str(r[1]) for r in idx_rows]
        tables.append({"table": name, "rows": row_count, "index_count": len(indexes), "indexes": indexes})
    tables.sort(key=lambda t: (-t["rows"], t["table"]))
    return tables


def audit_sqlite_db(
    db_path: str | Path,
    queries: list[str] | None = None,
    max_tables: int = 50,
) -> dict[str, Any]:
    """Audit a SQLite database read-only: row counts, indexes, and full-table-scan plans."""
    path = Path(db_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {path}")
    uri = f"file:{quote(path.as_posix())}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5.0)) as conn:
        tables = _collect_table_stats(conn, max_tables)
        query_reports = [_explain_query(conn, q) for q in (queries or []) if q and q.strip()]
    full_scan_count = sum(len(q.get("full_scans") or []) for q in query_reports)
    return {
        "mode": "db-audit",
        "db": path.name,
        "table_count": len(tables),
        "tables": tables,
        "queries": query_reports,
        "full_scan_count": full_scan_count,
    }


def format_report(report: dict[str, Any], as_json: bool = False) -> str:
    """Format a profiler report as compact JSON or concise human-readable text."""
    if as_json:
        return json.dumps(report, separators=(",", ":"), ensure_ascii=False)
    mode = report.get("mode")
    if mode == "sample-stacks":
        lines = [f"Stack samples: {report.get('snapshot_count', 0)} across {report.get('thread_count', 0)} thread(s)"]
        for th in report.get("threads", []):
            lines.append(f"  [{th['thread']}] samples={th['samples']}")
            for fr in th.get("top_frames", [])[:3]:
                lines.append(f"    - {fr['func']} ({fr['file']}:{fr['line']}) {fr['count']}x ({int(fr['share']*100)}%)")
        return "\n".join(lines)
    lines = [f"SQLite audit: {report.get('db')} ({report.get('table_count', 0)} table(s), {report.get('full_scan_count', 0)} full scan(s))"]
    for t in report.get("tables", [])[:15]:
        lines.append(f"  - {t['table']}: {t['rows']} rows, {t['index_count']} index(es)")
    for q in report.get("queries", []):
        flag = f"FULL SCAN: {','.join(q['full_scans'])}" if q.get("full_scans") else (q.get("error") or "indexed")
        lines.append(f"  query [{flag}]: {q['sql'][:100]}")
    return "\n".join(lines)


def _read_queries(args: Any) -> list[str]:
    queries = list(getattr(args, "query", None) or [])
    qfile = getattr(args, "queries_file", None)
    if qfile:
        text = Path(qfile).read_text(encoding="utf-8")
        queries.extend(line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#"))
    return queries


def register_parser(sub: Any) -> None:
    """Register the `perf` subparser on `diagnose.py`."""
    p = sub.add_parser("perf", help="Stdlib thread-stack sampling and SQLite query-plan audit")
    p.set_defaults(subcommand="perf")
    p.add_argument("action", choices=("sample-stacks", "db-audit"), help="Profiler mode")
    p.add_argument("--db", default=None, help="db-audit: path to SQLite database")
    p.add_argument("--query", action="append", default=None, help="db-audit: SELECT/WITH query to EXPLAIN (repeatable)")
    p.add_argument("--queries-file", dest="queries_file", default=None, help="db-audit: file with one SQL query per line")
    p.add_argument("--interval-ms", dest="interval_ms", type=int, default=DEFAULT_INTERVAL_MS, help="sample-stacks: delay between snapshots (ms)")
    p.add_argument("--samples", type=int, default=DEFAULT_SAMPLES, help="sample-stacks: number of snapshots")
    p.add_argument("--max-frames", dest="max_frames", type=int, default=DEFAULT_MAX_FRAMES, help="sample-stacks: max call-stack depth")
    p.add_argument("--top", type=int, default=DEFAULT_TOP, help="Maximum hot entries per thread")
    p.add_argument("--json", action="store_true", help="Compact JSON output")


def cmd_perf(args: argparse.Namespace) -> int:
    """CLI handler for `diagnose.py perf`."""
    try:
        if args.action == "sample-stacks":
            report = sample_stacks(
                interval_ms=max(0, args.interval_ms),
                samples=max(1, args.samples),
                max_frames=max(1, args.max_frames),
                top=max(1, args.top),
            )
        else:
            if not args.db:
                print("[diagnose perf db-audit] Error: --db is required", flush=True)
                return 2
            report = audit_sqlite_db(args.db, queries=_read_queries(args))
    except (FileNotFoundError, sqlite3.Error, OSError, ValueError) as exc:
        print(f"[diagnose perf {args.action}] Error: {exc}", flush=True)
        return 1
    print(format_report(report, as_json=bool(args.json)))
    return 0
