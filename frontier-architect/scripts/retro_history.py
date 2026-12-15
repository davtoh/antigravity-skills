#!/usr/bin/env python3
"""Append-only continuous retrospective history ledger (`.frontier/retro_history.jsonl`)."""

import argparse
import json
from pathlib import Path
from typing import Any

from retro_issues import (
    close_issue,
    filter_issues,
    format_issues_lines,
    load_issues,
    parse_metrics,
    record_corrective,
    sync_from_record,
)

HISTORY_REL = Path(".frontier") / "retro_history.jsonl"


def history_path(root: Path) -> Path:
    return root / HISTORY_REL


def load_entries(root: Path) -> list[dict[str, Any]]:
    p = history_path(root)
    if not p.is_file():
        return []
    out: list[dict[str, Any]] = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict):
                out.append(obj)
        except json.JSONDecodeError:
            continue
    return out


def _write_entries(root: Path, entries: list[dict[str, Any]]) -> Path:
    p = history_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)
    p.write_bytes(body.encode("utf-8"))
    return p


def _split_tokens(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in values or []:
        for tok in raw.replace(",", " ").split():
            tok = tok.strip()
            if tok and tok not in out:
                out.append(tok)
    return out


def record_entry(root: Path, entry: dict[str, Any], force: bool = False) -> tuple[bool, Path]:
    entries = load_entries(root)
    scope = str(entry.get("scope") or "").strip()
    if not force and scope and any(e.get("scope") == scope for e in entries):
        return False, history_path(root)
    entries.append(entry)
    return True, _write_entries(root, entries)


def _scopes_by_tag(entries: list[dict[str, Any]], field: str) -> dict[str, list[str]]:
    """Map each tag in ``field`` to the retros that reported it (a retro counts once per tag)."""
    counts: dict[str, list[str]] = {}
    for e in entries:
        scope = str(e.get("scope") or e.get("date") or "unknown")
        for tag in dict.fromkeys(str(t) for t in e.get(field) or []):
            counts.setdefault(tag, []).append(scope)
    return counts


def build_proposals(findings: dict[str, list[str]], practices: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Proposals for tags seen in two or more retros. Nothing is applied: the user decides."""
    kinds = (
        ("fix", findings, "fix the shared tool or add a rule so it cannot recur"),
        ("adopt", practices, "adopt it as a rule or a tool default"),
    )
    return [
        {"kind": kind, "tag": tag, "count": len(scopes), "scopes": scopes, "proposal": text}
        for kind, counts, text in kinds
        for tag, scopes in sorted(counts.items(), key=lambda kv: (-len(kv[1]), kv[0])) if len(scopes) >= 2
    ]


def compute_trend(entries: list[dict[str, Any]], window: int = 5) -> dict[str, Any]:
    sliced = entries[-window:] if window > 0 else entries
    counts, practices = _scopes_by_tag(sliced, "findings"), _scopes_by_tag(sliced, "practices")
    escalations = sorted(
        [{"finding": tag, "count": len(scopes), "scopes": scopes} for tag, scopes in counts.items() if len(scopes) >= 2],
        key=lambda x: (-x["count"], x["finding"]),
    )
    freq = {k: len(v) for k, v in sorted(counts.items(), key=lambda kv: (-len(kv[1]), kv[0]))}
    return {"window": window, "total_entries": len(entries), "inspected": len(sliced), "frequencies": freq, "escalations": escalations,
            "practices": {k: len(v) for k, v in sorted(practices.items(), key=lambda kv: (-len(kv[1]), kv[0]))}, "proposals": build_proposals(counts, practices)}


def register_retro_history_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    p = sub.add_parser("retro-history", parents=[root_parent], help="Append-only retrospective history and recurrence trend tracker")
    rsub = p.add_subparsers(dest="retro_action")
    rec = rsub.add_parser("record", parents=[root_parent], help="Append a retrospective record")
    rec.add_argument("--date", required=True, help="ISO date (YYYY-MM-DD)")
    rec.add_argument("--scope", required=True, help="Retrospective scope/slug")
    rec.add_argument("--cids", nargs="+", required=True, help="Audited conversation IDs")
    rec.add_argument("--findings", nargs="*", default=[], help="Normalized defect/finding tags")
    rec.add_argument("--practices", nargs="*", default=[], help="Normalized tags for practices that worked well")
    rec.add_argument("--metrics", nargs="*", default=[], help="Per-finding baseline metrics (e.g. cli_ergonomics_gap=5/11)")
    rec.add_argument("--steps-avg", type=float, default=None, help="Mean execution steps")
    rec.add_argument("--fails-avg", type=float, default=None, help="Mean execution failures")
    rec.add_argument("--audit-json", default="", help="transcript-audit --json output; fills --steps-avg/--fails-avg when omitted")
    rec.add_argument("--notes", default="", help="Optional summary notes")
    rec.add_argument("--force", action="store_true", help="Append even if scope was already recorded")
    rec.add_argument("--json", action="store_true", help="Output JSON")
    shw = rsub.add_parser("show", parents=[root_parent], help="Show recent retrospective records")
    shw.add_argument("--limit", type=int, default=10, help="Max records to display (default: 10)")
    shw.add_argument("--json", action="store_true", help="Output JSON")
    trd = rsub.add_parser("trend", parents=[root_parent], help="Aggregate finding frequencies and escalate >=2 recurrences")
    trd.add_argument("--window", type=int, default=5, help="Trailing record window (default: 5)")
    trd.add_argument("--json", action="store_true", help="Output JSON")
    iss = rsub.add_parser("issues", parents=[root_parent], help="List tracked recurring issues, metric history, and clean streaks")
    iss.add_argument("--status", default="active", choices=["active", "open", "monitoring", "regressed", "closed", "all"], help="Filter issues by status (default: active)")
    iss.add_argument("--json", action="store_true", help="Output JSON")
    cor = rsub.add_parser("corrective", parents=[root_parent], help="Record a corrective action against a tracked issue tag")
    cor.add_argument("--tag", required=True, help="Issue tag (e.g. cli_ergonomics_gap)")
    cor.add_argument("--action", required=True, help="Corrective action applied")
    cor.add_argument("--date", default="", help="ISO date (YYYY-MM-DD, defaults to today UTC)")
    cor.add_argument("--scope", default="", help="Optional retro scope/slug")
    cor.add_argument("--commit", default="", help="Optional commit SHA")
    cor.add_argument("--files", nargs="*", default=[], help="Optional modified files")
    cor.add_argument("--json", action="store_true", help="Output JSON")
    cls = rsub.add_parser("close", parents=[root_parent], help="Close a tracked issue once clean_streak meets threshold")
    cls.add_argument("--tag", required=True, help="Issue tag to close")
    cls.add_argument("--note", default="", help="Optional closure evidence note")
    cls.add_argument("--force", action="store_true", help="Force closure even if clean_streak < close_threshold")
    cls.add_argument("--json", action="store_true", help="Output JSON")


def audit_averages(path: str) -> tuple[float | None, float | None]:
    """Mean (steps, total_failures) over the rows of a ``transcript-audit --json`` file; (None, None) if unreadable."""
    try:
        rows = [r for r in json.loads(Path(path).read_text(encoding="utf-8")) if isinstance(r, dict) and not r.get("missing")]
    except (OSError, ValueError, TypeError):
        return None, None
    if not rows:
        return None, None
    mean = lambda key: round(sum(float(r.get(key) or 0) for r in rows) / len(rows), 2)  # noqa: E731
    return mean("steps"), mean("total_failures")


def _cmd_record(root: Path, args: argparse.Namespace) -> int:
    if getattr(args, "audit_json", ""):
        steps, fails = audit_averages(args.audit_json)
        args.steps_avg = steps if args.steps_avg is None else args.steps_avg
        args.fails_avg = fails if args.fails_avg is None else args.fails_avg
    entry: dict[str, Any] = {
        "date": args.date,
        "scope": args.scope,
        "cids": _split_tokens(args.cids),
        "findings": _split_tokens(args.findings),
        "practices": _split_tokens(args.practices),
        "steps_avg": args.steps_avg,
        "fails_avg": args.fails_avg,
        "notes": args.notes,
    }
    written, path = record_entry(root, entry, force=args.force)
    if written:
        sync_from_record(root, entry, parse_metrics(getattr(args, "metrics", [])))
    payload = {"recorded": written, "path": str(path), "entry": entry}
    if getattr(args, "json", False):
        print(json.dumps(payload, indent=2))
    elif written:
        print(f"[retro_history] Recorded '{args.scope}' -> {path}")
    else:
        print(f"[retro_history] Scope '{args.scope}' already recorded; pass --force to append.")
    return 0


def _cmd_show(root: Path, args: argparse.Namespace) -> int:
    entries = load_entries(root)[-max(1, args.limit) :]
    if getattr(args, "json", False):
        print(json.dumps(entries, indent=2))
        return 0
    if not entries:
        print("[retro_history] No retrospective entries recorded yet.")
        return 0
    for e in entries:
        tags = ", ".join(e.get("findings") or []) or "-"
        print(f"{e.get('date', '?')} | {e.get('scope', '?')} | cids={len(e.get('cids') or [])} | steps={e.get('steps_avg')} | fails={e.get('fails_avg')} | findings=[{tags}] | practices=[{', '.join(e.get('practices') or []) or '-'}]")
    return 0


def _cmd_trend(root: Path, args: argparse.Namespace) -> int:
    report = compute_trend(load_entries(root), window=args.window)
    active_issues = filter_issues(load_issues(root), "active")
    report["tracked_issues"] = active_issues
    if getattr(args, "json", False):
        print(json.dumps(report, indent=2))
        return 0
    print(f"[retro_history] Trend across {report['inspected']}/{report['total_entries']} record(s) (window={report['window']}):")
    if not report["frequencies"]:
        print("  No finding tags recorded.")
    else:
        for tag, cnt in report["frequencies"].items():
            flag = "  ESCALATE (recurrence >= 2: fix SSOT tool or recipe rule)" if cnt >= 2 else ""
            print(f"  {tag:<32} {cnt}{flag}")
    for tag, cnt in report["practices"].items():
        print(f"  + {tag:<30} {cnt}  (practice)")
    if report["proposals"]:
        print("[retro_history] Proposals (nothing is applied; you decide):")
        for p in report["proposals"]:
            print(f"  [{p['kind']}] {p['tag']} ({p['count']}x: {', '.join(p['scopes'])}): {p['proposal']}")
    if active_issues:
        print(f"[retro_history] Active tracked issues ({len(active_issues)}):")
        for ln in format_issues_lines(active_issues):
            print(ln)
    return 0


def _cmd_issues(root: Path, args: argparse.Namespace) -> int:
    items = filter_issues(load_issues(root), getattr(args, "status", "active"))
    if getattr(args, "json", False):
        print(json.dumps(items, indent=2))
        return 0
    if not items:
        print(f"[retro_history] No tracked issues matching status='{args.status}'.")
        return 0
    print(f"[retro_history] Tracked issues ({len(items)}, status={args.status}):")
    for ln in format_issues_lines(items):
        print(ln)
    return 0


def _cmd_corrective(root: Path, args: argparse.Namespace) -> int:
    from datetime import datetime, timezone
    date = (args.date or "").strip() or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rec = record_corrective(root, args.tag, args.action, date, scope=args.scope, commit=args.commit, files=args.files)
    if getattr(args, "json", False):
        print(json.dumps(rec, indent=2))
        return 0
    print(f"[retro_history] Recorded corrective for '{rec['tag']}' (status={rec['status']}, fixes={len(rec['correctives'])}).")
    return 0


def _cmd_close(root: Path, args: argparse.Namespace) -> int:
    ok, msg = close_issue(root, args.tag, note=args.note, force=getattr(args, "force", False))
    if getattr(args, "json", False):
        print(json.dumps({"closed": ok, "message": msg}, indent=2))
    else:
        print(f"[retro_history] {msg}")
    return 0 if ok else 1


def cmd_retro_history(root: Path, args: argparse.Namespace) -> int:
    action = getattr(args, "retro_action", None) or "show"
    dispatch = {"record": _cmd_record, "trend": _cmd_trend, "issues": _cmd_issues, "corrective": _cmd_corrective, "close": _cmd_close}
    handler = dispatch.get(action, _cmd_show)
    return handler(root, args)
