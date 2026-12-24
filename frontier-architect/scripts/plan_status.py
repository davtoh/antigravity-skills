#!/usr/bin/env python3
"""Read-only portfolio overview: which plans are not started, in progress or completed.

Derives each plan's state from its checkboxes and ledger, plus drift reasons. The prose ``**Status:**``
header counts only for plans without checkboxes; otherwise a contradiction is an info note. Never writes and never creates ``.frontier/``.
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any

from plan_commit_resolve import reachable_commits, trailer_milestones, unreachable_milestones
from plan_parser import discover_plans, parse_plan_markdown, slugify
from spike_engine import summarize, summary_lines

HEADER_LINE = re.compile(r"^\s*>?\s*\**\s*status\b", re.IGNORECASE)
ARTIFACT_SLUG = re.compile(r"^learning_proposal|_report$|_execution_report$")
STATE_ORDER = ("in_progress", "not_started", "completed", "stale", "unknown", "artifact")


def header_status(text: str) -> str | None:
    """Map the first ``Status`` line in the file head to a normalized claim."""
    for line in text.splitlines()[:12]:
        if not HEADER_LINE.match(line):
            continue
        up = line.upper()
        if "NOT IMPLEMENTED" in up or "NOT STARTED" in up:
            return "not_started"
        if "COMPLETED" in up or "DONE" in up:
            return "completed"
        if "IN PROGRESS" in up or "IN_PROGRESS" in up:
            return "in_progress"
    return None


def classify_kind(slug: str) -> str:
    """Name-based kind: artifact (notes and reports), backlog, or plan."""
    if ARTIFACT_SLUG.search(slug):
        return "artifact"
    return "backlog" if "backlog" in slug else "plan"


def _load_ledgers(root: Path) -> dict[str, dict[str, Any]]:
    """Read every ``.frontier/plans/*/state.json`` without creating directories."""
    out: dict[str, dict[str, Any]] = {}
    for sp in sorted((root / ".frontier" / "plans").glob("*/state.json")):
        try:
            ps = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out[ps.get("slug") or sp.parent.name] = ps
    return out


def _count_tasks(text: str) -> tuple[int, int, int]:
    """Return (checked, total_checkbox, plain_bullets) across all milestones."""
    tasks = [t for m in parse_plan_markdown(text)["milestones"] for t in m["tasks"]]
    boxed = [t for t in tasks if t.get("has_checkbox")]
    return sum(1 for t in boxed if t["checked"]), len(boxed), len(tasks) - len(boxed)


def derive_state(ledger: str, header: str | None, done: int, total: int) -> str:
    """Checkboxes and a completed ledger decide; the header counts only when there are no checkboxes."""
    if total:
        if ledger == "completed" or done == total:
            return "completed"
        return "in_progress" if done else "not_started"
    if "completed" in (ledger, header):
        return "completed"
    return header or "unknown"


def drift_reasons(ledger: str, done: int, total: int, plain: int) -> list[str]:
    """List contradictions between the ledger and the checkboxes."""
    reasons: list[str] = []
    if ledger == "completed" and total and done < total:
        reasons.append(f"ledger_completed_unchecked:{total - done}")
    if plain:
        reasons.append(f"uncheckboxed_bullets:{plain}")
    return reasons


def header_notes(header: str | None, state: str, total: int) -> list[str]:
    """One info note when a prose header contradicts a checkbox plan; never drift."""
    if not total or not header or header == state:
        return []
    return [f"header says {header}, checkboxes say {state}"]


def ledger_lag(ps: dict[str, Any], committed: set[int]) -> list[str]:
    """``ledger_lag:<n>``: n milestones have a commit but are not recorded as completed in an open ledger."""
    if not ps or ps.get("status") == "completed":
        return []
    recorded = {int(m.get("index", 0)) for m in ps.get("milestones", []) if m.get("status") == "completed"}
    lag = committed - recorded
    return [f"ledger_lag:{len(lag)}"] if lag else []


def unreachable_drift(root: Path, ps: dict[str, Any], reachable: dict[str, list[str]] | None) -> list[str]:
    """``unreachable_sha:<i,j>`` when milestone shas were rewritten away (reset, rebase, squash)."""
    lost = unreachable_milestones(root, ps, reachable) if reachable else []
    return [f"unreachable_sha:{','.join(str(i) for i, _ in lost)}"] if lost else []


def _row(root: Path, slug: str, ps: dict[str, Any], plan_p: Path | None, reachable: dict[str, list[str]] | None = None, committed: set[int] | None = None) -> dict[str, Any]:
    """Build one status row."""
    ledger = ps.get("status") or "untracked"
    kind = classify_kind(slug)
    rel = plan_p.relative_to(root).as_posix() if plan_p and plan_p.is_relative_to(root) else (ps.get("plan_path") or "-")
    row: dict[str, Any] = {"slug": slug, "kind": kind, "ledger": ledger, "header": None, "done": 0, "total": 0, "path": rel}
    if not plan_p:
        return {**row, "state": "stale", "drift": ["ledger_without_plan_file"], "notes": []}
    text = plan_p.read_text(encoding="utf-8", errors="replace")
    done, total, plain = _count_tasks(text)
    header = header_status(text)
    state = "artifact" if kind == "artifact" else derive_state(ledger, header, done, total)
    row.update(header=header, done=done, total=total, state=state)
    if kind == "artifact":
        return {**row, "drift": [], "notes": []}
    drift = drift_reasons(ledger, done, total, plain) + unreachable_drift(root, ps, reachable) + ledger_lag(ps, committed or set())
    return {**row, "drift": drift, "notes": header_notes(header, state, total)}


def collect_rows(root: Path) -> list[dict[str, Any]]:
    """Merge discovered plan files with ledger entries into status rows."""
    files = {slugify(p.stem): p for p in discover_plans(root) if "ledger" not in p.parent.parts}
    ledgers = _load_ledgers(root)
    reachable = reachable_commits(root) if any(ps.get("milestones") for ps in ledgers.values()) else None
    committed = trailer_milestones(root) if ledgers else {}
    rows = []
    for slug in sorted(set(files) | set(ledgers)):
        plan_p = files.get(slug)
        if not plan_p and (rel := ledgers.get(slug, {}).get("plan_path")):
            cand = (root / rel).resolve()
            if not cand.is_file():  # plan moved to <dir>/archive/ by the hygiene archive step
                cand = (root / Path(rel).parent / "archive" / Path(rel).name).resolve()
            plan_p = cand if cand.is_file() else None
        rows.append(_row(root, slug, ledgers.get(slug, {}), plan_p, reachable, committed.get(slug)))
    return rows


def portfolio_overrides(root: Path, plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-label digest plan rows with the ``plan-status`` state so queue and portfolio never disagree."""
    by_slug = {r["slug"]: r for r in collect_rows(root)}
    out = []
    for p in plans:
        r = by_slug.get(p["slug"])
        if r and r["state"] in ("completed", "in_progress", "not_started", "unknown"):
            if r["total"] and (r["state"] != p["status"] or r["done"] != p.get("done") or r["total"] != p.get("total")):
                p = {**p, "status": r["state"], "done": r["done"], "total": r["total"]}
            elif not r["total"] and r["state"] in ("not_started", "unknown") and r["state"] != p["status"]:
                p = {**p, "status": r["state"]}
        out.append(p)
    return out


def render_table(rows: list[dict[str, Any]], counts: dict[str, int]) -> str:
    """Group rows by state with a one-line summary header."""
    lines = ["=== Plan Portfolio Status ===", "  ".join(f"{s}: {counts[s]}" for s in STATE_ORDER if counts.get(s))]
    for state in STATE_ORDER:
        group = [r for r in rows if r["state"] == state]
        if not group:
            continue
        lines.append(f"\n{state.upper()} ({len(group)})")
        for r in group:
            prog = f"{r['done']}/{r['total']}" if r["total"] else "-"
            warn = f"  ! {', '.join(r['drift'])}" if r["drift"] else ""
            warn += "".join(f"  (note: {n})" for n in r["notes"])
            lines.append(f"  {r['slug']:<58} {prog:>7}{warn}")
    return "\n".join(lines)


def cmd_plan_status(root: Path, args: argparse.Namespace) -> int:
    """CLI handler for ``plan_engine.py plan-status``."""
    rows = collect_rows(root)
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["state"]] = counts.get(r["state"], 0) + 1
    drifted = sum(1 for r in rows if r["drift"])
    shown = [r for r in rows if (args.all or r["state"] != "artifact") and (not args.state or r["state"] == args.state)]
    if plan_q := getattr(args, "plan", None):
        q_slug, q_low = slugify(plan_q), plan_q.lower()
        shown = [r for r in shown if q_slug in r["slug"] or q_low in r["slug"].lower()]
    if args.json:
        print(json.dumps({"total": len(rows), "counts": counts, "drifted": drifted, "plans": shown, "spikes": summarize(root)}, indent=2))
    else:
        print(render_table(shown, counts))
        hidden = counts.get("artifact", 0) if not args.all and not args.state else 0
        for line in summary_lines(root):
            print(line)
        print(f"\n{len(rows)} plan(s), {drifted} with drift." + (f" {hidden} artifact(s) hidden (--all)." if hidden else ""))
        if drifted:
            print("Next: `plan_engine.py reconcile` (dry run) lists fixes; `plan-doctor` will apply them.")
    return 1 if args.strict and drifted else 0


def register_plan_status_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    """Register the ``plan-status`` subcommand on plan_engine."""
    p = sub.add_parser("plan-status", aliases=["plans", "portfolio"], parents=[root_parent], help="Read-only overview of ALL plans (plural): not started, in progress, completed, drift. One plan: `status <slug>`")
    p.set_defaults(subcommand="plan-status")
    p.add_argument("plan", nargs="?", default=None, help="Optional plan slug filter")
    p.add_argument("--state", choices=STATE_ORDER, default=None, help="Show only plans in this derived state")
    p.add_argument("--all", action="store_true", help="Include artifacts (learning proposals, reports)")
    p.add_argument("--json", action="store_true", help="Output JSON")
    p.add_argument("--strict", action="store_true", help="Exit 1 when any plan has drift")
