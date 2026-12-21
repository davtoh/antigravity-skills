#!/usr/bin/env python3
"""`diagnose.py runs list|status <id>|tail <id> --lines N` over the run-state ledger."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import run_state


def register_parser(sub: Any) -> None:
    p = sub.add_parser("runs", help="Inspect tracked runs (.diagnostics/runs/<id>/state.json)")
    p.add_argument("--root", "--path", dest="root", default=".", help="Repo root holding .diagnostics/ (default: cwd)")
    p.add_argument("--json", action="store_true", help="Output JSON")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", "--path", dest="root", default=argparse.SUPPRESS, help="Repo root holding .diagnostics/ (default: cwd)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output JSON")
    rs = p.add_subparsers(dest="runs_action")
    rs.add_parser("list", parents=[common], help="List runs, newest first")
    st = rs.add_parser("status", parents=[common], help="Show state.json for one run")
    st.add_argument("run_id")
    tl = rs.add_parser("tail", parents=[common], help="Print the last lines of output.log")
    tl.add_argument("run_id")
    tl.add_argument("--lines", type=int, default=40)


def _safe_run_dir(root: Path, run_id: str) -> Path | None:
    """Resolve `<runs_root>/<run_id>`; None when the id could escape the runs root."""
    if not run_id or ".." in run_id or "/" in run_id or "\\" in run_id:
        return None
    base = run_state.runs_root(root).resolve()
    run_dir = (base / run_id).resolve()
    return run_dir if run_dir != base and run_dir.is_relative_to(base) else None


def cmd_runs(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    action = args.runs_action or "list"
    if action == "list":
        runs = run_state.list_runs(root, reap_orphans=True)
        if args.json:
            print(json.dumps(runs, indent=2))
        else:
            for s in runs[:15]:
                tag = " [orphaned]" if s.get("stage") == "orphaned" else ""
                print(f"{s['id']}  {s['status']:<8} exit={s['exit_code']}  {s['command']}{tag}")
        return 0
    run_dir = _safe_run_dir(root, args.run_id)
    if run_dir is None:
        print(f"[runs] invalid run id (path separators or '..' not allowed): {args.run_id}")
        return 1
    if not (run_dir / "state.json").is_file():
        print(f"[runs] unknown run id: {args.run_id}")
        return 1
    if action == "status":
        print(json.dumps(run_state.read_state(run_dir), indent=2))
    else:
        print("\n".join(run_state.tail_lines(run_dir / "output.log", args.lines)))
    return 0
