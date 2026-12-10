#!/usr/bin/env python3
"""End-of-plan retrospective digest: one deterministic command instead of a manual post-mortem.

Merges the plan ledger, ``retrospectives.json`` integrity checks, unresolved /learn candidates and
escalations, and (optionally) transcript telemetry from ``system-diagnostics`` into a compact report.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import argparse
import json
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from plan_rollup import sync_and_rollup_plan
from plan_transcripts import _dedupe_cids, _load_auditor, _resolve_one_cid, _transcript_rows, audit_single_cid, vendor_audit  # noqa: F401
from plan_state import bootstrap_plan, get_frontier_dir, load_json, reconcile_pending_commits, resolve_plan_path, save_json

_GRADE_ORDER = "ABCDF"
_IGNORED_ESCALATIONS = {"", "none", "n/a", "null"}


def _grade_cap(steps: int | None, retries: int | None) -> str:
    """Best grade the SKILL.md rubric allows for the observed steps/retries."""
    cap = "A"
    if (steps is not None and steps > 140) or (steps is not None and steps > 100 and retries is not None and retries >= 2) or (retries is not None and retries > 3):
        cap = "C"
    elif (steps is not None and steps > 60) or (retries is not None and retries >= 2):
        cap = "B"
    return cap


def _worse(grade: str, cap: str) -> bool:
    """True when ``grade`` is better than the rubric ``cap`` (i.e. inflated)."""
    raw = (grade or "A").strip().upper()[:1]
    base = raw if raw in _GRADE_ORDER else "A"
    return _GRADE_ORDER.index(base) < _GRADE_ORDER.index(cap)


def check_retro_integrity(entries: list[dict[str, Any]], completed_milestones: int = 0, scope: str = "") -> list[str]:
    """Return human-readable integrity warnings for retrospective entries."""
    issues: list[str] = []
    if completed_milestones > 0 and len(entries) < completed_milestones:
        prefix = f"{scope}: " if scope else ""
        issues.append(f"{prefix}missing retrospective entries ({len(entries)}/{completed_milestones} completed milestones logged)")
    for e in entries:
        tag = (f"{e['_plan']}:" if e.get("_plan") else "") + f"M{e.get('milestone_index')}"
        steps, retries = e.get("steps"), e.get("retries")
        if steps is None:
            issues.append(f"{tag}: --steps missing (grade cannot be validated; pass `transcript-audit` step count)")
        if retries is None:
            issues.append(f"{tag}: --retries missing")
        if not e.get("tool_reliability_scores"):
            issues.append(f"{tag}: empty tool_reliability_scores (unparsed --tri)")
        if not e.get("child_slug") and _worse(str(e.get("token_efficiency_grade", "A")), _grade_cap(steps, retries)):
            issues.append(f"{tag}: grade {e.get('token_efficiency_grade')} exceeds rubric cap {_grade_cap(steps, retries)}")
    return issues


def _clean_items(entries: list[dict[str, Any]], key: str) -> list[str]:
    """Return deduplicated non-placeholder strings for ``key`` across retrospective entries."""
    return list(dict.fromkeys(str(t).strip() for e in entries for t in (e.get(key) or []) if str(t).strip().lower() not in _IGNORED_ESCALATIONS))


def _unresolved(entries: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Deduplicated /learn candidates and meaningful escalations across entries."""
    return _clean_items(entries, "learn_candidates"), _clean_items(entries, "root_causes_escalated")


def _unresolved_skill_items(entries: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Deduplicated skill /learn candidates and tooling gaps across entries."""
    return _clean_items(entries, "skill_learn_candidates"), _clean_items(entries, "tool_gaps")


def _parse_iso(ts: str) -> datetime | None:
    """Parse an ISO-8601 timestamp into a timezone-aware datetime, else None."""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None
        return dt.replace(tzinfo=timezone.utc) if dt and not dt.tzinfo else dt
    except ValueError:
        return None


def _index_conversation(cid: str, log_path: Path, ta: Any) -> dict[str, Any]:
    """Extract timestamp bounds and command text from one transcript for backfill matching."""
    first_dt = last_dt = None
    retro_cmds, all_cmds = [], []
    for step in ta._iter_steps(log_path):
        if dt := _parse_iso(str(step.get("created_at") or "")):
            first_dt, last_dt = (first_dt or dt), dt
        for tc in (step.get("tool_calls") or []) if step.get("type") == "PLANNER_RESPONSE" else ():
            if tc.get("name") == "run_command":
                txt = str(tc.get("args") or "")
                all_cmds.append(txt)
                if "retrospective" in txt:
                    retro_cmds.append(txt)
    return {"cid": cid, "first": first_dt, "last": last_dt, "retro": "\n".join(retro_cmds), "cmds": "\n".join(all_cmds)}


def _match_entry_cid(e: dict[str, Any], idx_rows: list[dict[str, Any]], cids: list[str] | None, pos: int) -> str | None:
    """Resolve matching conversation ID by explicit/prefix cid, learn text, timestamp, or position."""
    if raw_cid := str(e.get("cid") or "").strip():
        low = raw_cid.lower()
        hits = [r["cid"] for r in idx_rows if r["cid"].lower().startswith(low)]
        return hits[0] if len(hits) == 1 else raw_cid
    lc = str((e.get("learn_candidates") or [""])[0]).strip()[:40]
    for field in ("retro", "cmds") if len(lc) >= 8 else ():
        if hits := [r["cid"] for r in idx_rows if lc in r[field]]:
            return hits[0]
    if dt := _parse_iso(str(e.get("timestamp") or "")):
        scored = [
            (0.0 if r["first"] <= dt <= r["last"] else min(abs((dt - r["first"]).total_seconds()), abs((dt - r["last"]).total_seconds())), r["cid"])
            for r in idx_rows if r["first"] and r["last"]
        ]
        if valid := [s for s in scored if s[0] <= 600.0]:
            return min(valid)[1]
    return cids[pos] if cids and pos < len(cids) else None


def _apply_backfill_row(e: dict[str, Any], row: dict[str, Any] | None) -> bool:
    """Populate missing telemetry fields from an audited transcript row and cap inflated grades."""
    before = dict(e)
    if row and not row.get("missing"):
        e["cid"] = row["cid"]
        if e.get("steps") is None:
            e["steps"] = row["steps"]
        if e.get("retries") is None:
            e["retries"] = row["total_failures"]
        if not e.get("tool_reliability_scores"):
            e["tool_reliability_scores"] = {"overall": 5 if row["total_failures"] == 0 else 4}
    cap = _grade_cap(e.get("steps"), e.get("retries"))
    if _worse(str(e.get("token_efficiency_grade", "A")), cap):
        e["token_efficiency_grade"] = cap
    if cap == "C" or (e.get("retries") or 0) > 1:
        e["went_well"] = [w for w in (e.get("went_well") or []) if not str(w).startswith("Completed within budget (steps=?,")]
    return e != before


def _dedupe_retro_rows(rows: list[Any]) -> tuple[list[Any], int]:
    """Drop incomplete or duplicate-CID retrospective entries when a complete entry exists."""
    complete_ms = {e.get("milestone_index") for e in rows if isinstance(e, dict) and e.get("steps") is not None}
    kept_rev: list[Any] = []
    seen_pairs: set[tuple[Any, str]] = set()
    removed = 0
    for e in reversed(rows):
        if not isinstance(e, dict):
            kept_rev.append(e)
            continue
        m_idx = e.get("milestone_index")
        cid = str(e.get("cid") or "").lower()
        if e.get("steps") is None and m_idx in complete_ms:
            removed += 1
            continue
        if cid and (m_idx, cid) in seen_pairs:
            removed += 1
            continue
        if cid:
            seen_pairs.add((m_idx, cid))
        kept_rev.append(e)
    kept_rev.reverse()
    return kept_rev, removed


def backfill_retrospectives(root: Path, ps: dict[str, Any], cids: list[str] | None = None, brain_dir: str | None = None) -> int:
    """Match retrospective entries missing telemetry to transcripts and persist updates."""
    if not (loaded := _load_auditor(brain_dir)):
        return 0
    ta, brain = loaded
    rel = Path(".system_generated") / "logs" / "transcript.jsonl"
    idx_rows: list[dict[str, Any]] | None = None
    slugs = [ps["slug"]] + [c.get("slug") for c in (ps.get("child_plans") or {}).values() if c.get("slug")]
    cache: dict[str, Any] = {}
    updated, pos = 0, 0
    for slug in slugs:
        rpath = get_frontier_dir(root) / "plans" / slug / "retrospectives.json"
        if not isinstance(rows := load_json(rpath, []), list):
            continue
        last_pos_for_cid = {str(r["cid"]).lower(): i for i, r in enumerate(rows) if isinstance(r, dict) and r.get("cid")}
        dirty = False
        for idx_i, e in enumerate(rows):
            if not isinstance(e, dict):
                continue
            row = None
            raw_cid = str(e.get("cid") or "").strip()
            if e.get("steps") is None or e.get("retries") is None or not e.get("tool_reliability_scores"):
                if idx_rows is None:
                    dirs = [brain / _resolve_one_cid(brain, c) for c in cids] if cids else (list(brain.iterdir()) if brain.is_dir() else [])
                    idx_rows = [_index_conversation(d.name, d / rel, ta) for d in dirs if (d / rel).is_file()]
                if idx_rows:
                    if cid := _match_entry_cid(e, idx_rows, cids, pos):
                        row = cache.setdefault(cid, ta.audit_conversation(brain, cid))
                    pos += 1
            elif raw_cid and last_pos_for_cid.get(raw_cid.lower()) == idx_i:
                full_cid = _resolve_one_cid(brain, raw_cid)
                row = cache.setdefault(full_cid, vendor_audit(ta, brain, full_cid))
            if _apply_backfill_row(e, row) or refresh_stale_retro_entry(e, row, _grade_cap, _worse):
                dirty, updated = True, updated + 1
        rows, dropped = _dedupe_retro_rows(rows)
        if dropped:
            dirty, updated = True, updated + dropped
        if dirty:
            save_json(rpath, rows)
    return updated


def _load_entries(root: Path, ps: dict[str, Any]) -> list[dict[str, Any]]:
    """Retrospective entries for the plan plus its child plans (tagged with ``_plan``)."""
    slugs = [ps["slug"]] + [c.get("slug") for c in (ps.get("child_plans") or {}).values() if c.get("slug")]
    entries: list[dict[str, Any]] = []
    for slug in slugs:
        rows = load_json(get_frontier_dir(root) / "plans" / slug / "retrospectives.json", [])
        entries += [{**e, "_plan": slug} for e in rows if isinstance(e, dict)] if isinstance(rows, list) else []
    return entries


def _merge_runtime_diagnostics(root: Path, escalations: list[str], tool_gaps: list[str]) -> None:
    """Fold active `.diagnostics/trace_catalog.json` crashes and timed-out `runs/` into digest lists."""
    tc_path = root / ".diagnostics" / "trace_catalog.json"
    if tc_path.is_file():
        issues = sorted([
            i for i in (load_json(tc_path, {}).get("issues") or [])
            if i.get("status") == "active" and i.get("origin") != "test"
            and not str(i.get("culprit_file") or "").replace("\\", "/").startswith("tests/")
            and "unittest/mock.py" not in str(i.get("culprit_file") or "").replace("\\", "/")
            and "MagicMock" not in str((i.get("sample_messages") or [""])[-1])
        ], key=lambda x: str(x.get("last_seen") or ""), reverse=True)
        for i in issues[:2]:
            msg = str((i.get("sample_messages") or [""])[-1])[:80]
            line = f"Runtime trace ({i.get('id')}): {i.get('exception_type')} at {i.get('culprit_file')}:{i.get('culprit_line')} — {msg}"
            if line not in escalations:
                escalations.append(line)
        if len(issues) > 2:
            more = f"Runtime traces: +{len(issues) - 2} additional active TRC-* issue(s) in .diagnostics/trace_catalog.json"
            if more not in escalations:
                escalations.append(more)
    runs_dir = root / ".diagnostics" / "runs"
    if runs_dir.is_dir():
        for sp in sorted(runs_dir.glob("*/state.json"), reverse=True)[:15]:
            st = load_json(sp, {})
            if st.get("status") == "timeout" or st.get("exit_code") == 124:
                gap = f"Tracked run timeout ({st.get('id')}): '{st.get('command')}' exited 124 (run `diagnose.py runs tail {st.get('id')}`)"
                if gap not in tool_gaps:
                    tool_gaps.append(gap)


def _persist_followup_cids(root: Path, ps: dict[str, Any], entry_cids: list[str], saved_followups: list[str], cids: list[str] | None, rows: list[dict[str, Any]] | None, backfill: bool) -> list[str]:
    """Persist new valid followup CIDs into active plan state when backfilling."""
    if not (backfill and cids and ps["status"] != "completed" and rows):
        return saved_followups
    merged = _dedupe_cids([*saved_followups, *[r["cid"] for r in rows if not r.get("missing") and r.get("cid") and r["cid"] not in entry_cids]])
    if merged != saved_followups:
        ps["followup_cids"] = merged
        save_json(get_frontier_dir(root) / "plans" / ps["slug"] / "state.json", ps)
    return merged


def build_digest(root: Path, plan: str | None, cids: list[str] | None = None, brain_dir: str | None = None, backfill: bool = False) -> dict[str, Any] | None:
    """Assemble the digest dict, or None when the plan cannot be resolved."""
    plan_p = resolve_plan_path(root, plan)
    if not plan_p:
        return None
    _ws, ps = bootstrap_plan(root, plan_p)
    reconcile_pending_commits(root, ps)
    backfilled = backfill_retrospectives(root, ps, cids, brain_dir) if backfill else 0
    if backfill:
        sync_and_rollup_plan(root, ps)
    entries = _load_entries(root, ps)
    learns, escalations = _unresolved(entries)
    skill_learns, tool_gaps = _unresolved_skill_items(entries)
    went_well = _clean_items(entries, "went_well")
    entry_cids = _dedupe_cids([str(e["cid"]) for e in entries if e.get("cid")])
    all_recorded = bool(entries) and all(e.get("cid") or e.get("child_slug") for e in entries)
    saved_followups = [str(c) for c in (ps.get("followup_cids") or []) if c]
    extra_cids = _dedupe_cids([*saved_followups, *([] if (ps["status"] == "completed" and all_recorded) else (cids or []))])
    rows = _transcript_rows(_dedupe_cids([*entry_cids, *extra_cids]), brain_dir)
    active_fcids = _persist_followup_cids(root, ps, entry_cids, saved_followups, cids, rows, backfill)
    promote_transcript_findings(rows, skill_learns, escalations)
    merge_debug_retro_items(root, learns, skill_learns, escalations, cids=_dedupe_cids([*entry_cids, *active_fcids]))
    _merge_runtime_diagnostics(root, escalations, tool_gaps)
    learns, skill_learns = triage_plan_candidates(root, learns, skill_learns)
    completed_count = sum(1 for m in ps["milestones"] if m["status"] == "completed") if not ps.get("child_plans") else 0
    return {
        "slug": ps["slug"], "title": ps["title"], "status": ps["status"],
        "milestones": [{"index": m["index"], "title": m["title"], "status": m["status"], "sha": m.get("commit_sha")} for m in ps["milestones"]],
        "children": [c.get("slug") for c in (ps.get("child_plans") or {}).values()],
        "retro_entries": len(entries), "backfilled_entries": backfilled, "integrity_issues": check_retro_integrity(entries, completed_count, ps["slug"]),
        "went_well": went_well, "learn_candidates": learns, "skill_learn_candidates": skill_learns,
        "tool_gaps": tool_gaps, "escalations": escalations,
        "latest_retro_at": max((str(e.get("timestamp") or "") for e in entries), default=""),
        "cids": _dedupe_cids([*entry_cids, *active_fcids]), "transcripts": rows, "transcripts_unavailable": rows is None,
        "next_step": "Run `diagnose.py scan` on touched packages, or invoke `/learn` to promote project/skill candidates.",
    }

from spike_engine import summary_lines  # noqa: E402
from plan_scaffold import (  # noqa: E402, F401
    _build_workspace_digest_core, _write_scaffold_file, format_digest, format_workspace_digest,
    merge_debug_retro_items, promote_transcript_findings, record_followup_cid,
    refresh_stale_retro_entry, triage_plan_candidates, write_learning_scaffold,
    write_workspace_scaffold,
)

def build_workspace_digest(root: Path, brain_dir: str | None = None, backfill: bool = False) -> dict[str, Any]:
    """Aggregate active and completed plans across the workspace into one /learn queue."""
    digest = _build_workspace_digest_core(root, brain_dir, backfill, build_digest)
    digest["spikes"] = summary_lines(root)
    from plan_status import portfolio_overrides
    digest["plans"] = portfolio_overrides(root, digest["plans"])
    return digest


def cmd_digest(root: Path, args: argparse.Namespace) -> int:
    """CLI handler for ``plan_engine.py digest``."""
    backfill, write_scaf = getattr(args, "backfill", False), getattr(args, "write_scaffold", False)
    if getattr(args, "all", False):
        w_digest = build_workspace_digest(root, getattr(args, "brain_dir", None), backfill)
        rendered = json.dumps(w_digest, indent=2) if getattr(args, "json", False) else format_workspace_digest(w_digest)
        if write_scaf:
            rel = write_workspace_scaffold(root, w_digest)
            if not getattr(args, "json", False):
                rendered += f"\n\n[plan_engine] Wrote workspace queue: {rel}"
        print(rendered)
        return 0
    digest = build_digest(root, args.plan, getattr(args, "cids", None), getattr(args, "brain_dir", None), backfill)
    if digest is None:
        print("[plan_engine] Error: No plan resolved.")
        return 1
    rendered = json.dumps(digest, indent=2) if getattr(args, "json", False) else format_digest(digest)
    if write_scaf:
        rel_path = _write_scaffold_file(root, digest)
        write_workspace_scaffold(root, build_workspace_digest(root, backfill=False))
        if not getattr(args, "json", False):
            rendered += f"\n\n[plan_engine] Wrote learning scaffold: {rel_path}"
    print(rendered)
    return 0


def register_digest_parser(sub: Any, plan_parent: argparse.ArgumentParser) -> None:
    """Register the ``digest`` subcommand on plan_engine's subparsers."""
    p = sub.add_parser("digest", parents=[plan_parent], help="End-of-plan retrospective digest (integrity, /learn candidates, telemetry)")
    p.add_argument("--all", action="store_true", help="Aggregate all workspace plans into one summary / .frontier/LEARN_QUEUE.md")
    p.add_argument("--cids", nargs="+", default=None, help="Conversation ids to include via transcript-audit")
    p.add_argument("--brain-dir", default=None, help="Override brain dir for transcript telemetry")
    p.add_argument("--backfill", action="store_true", help="Backfill missing --steps/--retries and re-cap grades in retrospectives.json from transcripts")
    p.add_argument("--write-scaffold", action="store_true", help="Write .frontier/plans/<slug>/LEARNING_SCAFFOLD.md (or .frontier/LEARN_QUEUE.md with --all)")
    p.add_argument("--json", action="store_true", help="Output JSON")
