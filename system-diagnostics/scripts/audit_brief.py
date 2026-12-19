#!/usr/bin/env python3
"""`diagnose.py audit-brief`: one-call audit baseline composed from existing collectors (no new data collection)."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import brief
import brief_sections as sec
import observation_store as store

SCHEMA_VERSION = 1
AUDIT_TIMEOUT = 120.0
_HERE = Path(__file__).resolve().parent


def register_parser(sub: Any) -> None:
    p = sub.add_parser("audit-brief", help="One-call audit baseline: brief + observations by kind + audit + plan portfolio (UNAVAILABLE sections are UNVERIFIED)")
    p.add_argument("--path", "--root", dest="path", default=None, help="Workspace root (default: current directory)")
    p.add_argument("--json", action="store_true", help="Machine-readable output (schema: references/audit-brief.schema.json)")
    p.add_argument("--run-probes", dest="run_probes", action="store_true", help="Run every workspace probe fresh")
    p.add_argument("--pull", default=None, metavar="URL", help="Pull remote observations first (loopback only)")
    p.add_argument("--skip-audit", dest="skip_audit", action="store_true", help="Skip the static audit stage (faster)")


def _unavailable(key: str, reason: str) -> dict[str, Any]:
    return {"key": key, "status": "unavailable", "reason": reason, "lines": [f"UNAVAILABLE({reason})"], "data": None}


def observations_by_kind(ws: Path) -> dict[str, Any]:
    if not (ws / ".diagnostics" / store.CATALOG_NAME).is_file():
        return {"key": "observations_by_kind", "status": "ok", "lines": ["no observation catalog (nothing logged)"], "data": {}}
    counts: dict[str, int] = {}
    for e in store.list_observations(ws, status="active", limit=0):
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    lines = [f"{k}: {n}" for k, n in sorted(counts.items())] or ["no active observations"]
    return {"key": "observations_by_kind", "status": "ok", "lines": lines, "data": counts}


def _json_cmd(argv: list[str], ws: Path, key: str, timeout: float = 60.0) -> Any:
    proc = subprocess.run(argv, cwd=str(ws), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise sec.SectionUnavailable(f"{key}: no JSON output (exit {proc.returncode})")


def plan_portfolio(ws: Path) -> dict[str, Any]:
    engine = next((c for c in sec._plan_engine_candidates() if c.is_file()), None)
    if engine is None:
        return _unavailable("plan_portfolio", "frontier-architect not found")
    if not (ws / ".TODO").is_dir():
        return _unavailable("plan_portfolio", "no .TODO directory")
    rep = _json_cmd([sys.executable, str(engine), "plan-status", "--json", "--root", str(ws)], ws, "plan-status")
    counts = rep.get("counts", {})
    lines = [f"{rep.get('total', 0)} plan(s): " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())), f"drifted: {rep.get('drifted', 0)}"]
    return {"key": "plan_portfolio", "status": "ok", "lines": lines, "data": {"total": rep.get("total"), "counts": counts, "drifted": rep.get("drifted", 0)}}


def _typecheck_failures(rep: dict[str, Any]) -> list[str]:
    raw_logs = rep.get("typecheck_logs", [])
    if not isinstance(raw_logs, list):
        return []
    markers = ("fail", "error", "found ", "timed out", "timeout")
    return [str(entry).strip() for entry in raw_logs if str(entry).strip() and any(m in str(entry).lower() for m in markers)]


def audit_summary(ws: Path) -> dict[str, Any]:
    rep = _json_cmd([sys.executable, str(_HERE / "diagnose.py"), "audit", "--json", "--path", str(ws)], ws, "audit", AUDIT_TIMEOUT)
    if not isinstance(rep, dict):
        return _unavailable("audit", "audit output was not a JSON object")
    findings = rep.get("findings", rep.get("issues", []))
    n = len(findings) if isinstance(findings, list) else 0
    audit_status = str(rep.get("status") or "PASS")
    tc_failures = _typecheck_failures(rep)
    if audit_status == "DEFECTS_FOUND" or tc_failures:
        parts = [f"{n} static audit finding(s)"]
        if tc_failures:
            parts.append(f"{len(tc_failures)} typecheck failure(s)")
        reason = f"{audit_status}: " + ", ".join(parts)
        return {
            "key": "audit",
            "status": "unavailable",
            "reason": reason,
            "lines": [f"UNAVAILABLE({reason})"],
            "data": {"findings": n, "audit_status": audit_status, "typecheck_failures": len(tc_failures)},
        }
    return {"key": "audit", "status": "ok", "lines": [f"{n} static audit finding(s)"], "data": {"findings": n, "audit_status": audit_status}}


def _guard(key: str, fn: Any, *a: Any) -> dict[str, Any]:
    try:
        return fn(*a)
    except Exception as exc:  # one failing source never hides the others
        return _unavailable(key, str(exc) or type(exc).__name__)


def build(ws: Path, run_probes: bool = False, pull_url: str | None = None, skip_audit: bool = False) -> dict[str, Any]:
    base = brief.build(ws, run_probes, pull_url, max_lines=400)
    sections = []
    for s in base["sections"]:
        if s["status"] == "unavailable":
            reason = s["lines"][0].removeprefix("UNAVAILABLE (").removesuffix(")")
            s = {**s, "reason": reason, "lines": [f"UNAVAILABLE({reason})"]}
        sections.append(s)
    sections.append(_guard("observations_by_kind", observations_by_kind, ws))
    sections.append(_unavailable("audit", "skipped (--skip-audit)") if skip_audit else _guard("audit", audit_summary, ws))
    sections.append(_guard("plan_portfolio", plan_portfolio, ws))
    return {"version": SCHEMA_VERSION, "workspace": str(ws), "offline": pull_url is None, "sections": sections}


def render(report: dict[str, Any]) -> str:
    out = []
    for s in report["sections"]:
        out.append(f"## {s['key']}" + (" [UNVERIFIED]" if s["status"] != "ok" else ""))
        out.extend(s["lines"])
    return "\n".join(out)


def cmd_audit_brief(args: Any) -> int:
    ws = Path(args.path).resolve() if args.path else Path.cwd().resolve()
    report = build(ws, args.run_probes, args.pull, args.skip_audit)
    print(json.dumps(report, indent=2, default=str) if args.json else render(report), flush=True)
    return 0
