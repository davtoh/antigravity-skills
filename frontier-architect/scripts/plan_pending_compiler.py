#!/usr/bin/env python3
"""Compile gitignored local pending state into a portable Git-tracked .TODO/ backlog plan."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import argparse
import json
import re
import shlex
import subprocess

from plan_ledger_export import export_plan
from plan_parser import slugify
from plan_reconcile import inspect_workspace_plans
from plan_retro_integrity import check_retro_integrity
from plan_state import bootstrap_plan, get_frontier_dir, load_json

_QUEUE_SECTIONS = {
    "unresolved project /learn candidates": "learn_project",
    "skill & tooling /learn candidates": "learn_skill",
    "tooling & script gaps": "tool_gaps",
    "unadopted proposals": "proposals",
    "escalated root causes": "escalations",
}
_USER_PATH_RE = re.compile(r"(?:file:///)?(?:/Users/[^/\s]+|/home/[^/\s]+|[A-Za-z]:[/\\]Users[/\\][^/\\\s]+)")
_WIN_SCRIPTS_RE = re.compile(r"\.venv[/\\]Scripts[/\\]python(?:\.exe)?", re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r"^(?:none|\.\.\.\s*\(\+\d+\s+more.*)$", re.IGNORECASE)


def _sanitize_portable(root: Path, text: str) -> str:
    """Strip machine-local paths, file:/// URIs, and Windows venv paths for portable output."""
    cleaned = " ".join(str(text or "").split()).strip()
    if not cleaned:
        return ""
    for candidate in (root.resolve(), root):
        prefixes = [candidate.as_posix(), str(candidate)]
        if candidate.is_absolute():
            prefixes.insert(0, candidate.as_uri())
        for prefix in prefixes:
            if prefix and prefix in cleaned:
                cleaned = cleaned.replace(prefix, "").lstrip("/\\")
    cleaned = _USER_PATH_RE.sub("<local>", cleaned).replace("file:///", "")
    return _WIN_SCRIPTS_RE.sub(".venv/bin/python", cleaned).replace("\\", "/")


def _collect_learn_queue(root: Path) -> dict[str, list[str]]:
    """Parse unresolved candidates, tool gaps, proposals, and escalations from LEARN_QUEUE.md."""
    out: dict[str, list[str]] = {v: [] for v in _QUEUE_SECTIONS.values()}
    qpath = get_frontier_dir(root) / "LEARN_QUEUE.md"
    if not qpath.is_file():
        return out
    section_key: str | None = None
    for line in qpath.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            heading = stripped[3:].strip().lower()
            section_key = next((v for k, v in _QUEUE_SECTIONS.items() if heading.startswith(k)), None)
            continue
        if not section_key or not stripped.startswith("- "):
            continue
        item = _sanitize_portable(root, stripped[2:])
        if item and not _PLACEHOLDER_RE.match(item):
            out[section_key].append(item)
    return out


def _collect_traces(root: Path) -> list[dict[str, Any]]:
    """Return active TRC-* entries from .diagnostics/trace_catalog.json."""
    data = load_json(root / ".diagnostics" / "trace_catalog.json", {})
    rows: list[dict[str, Any]] = []
    for item in data.get("issues") or []:
        if not isinstance(item, dict) or str(item.get("status") or "").lower() != "active":
            continue
        msgs = item.get("sample_messages") or []
        msg = _sanitize_portable(root, str(msgs[0] if msgs else item.get("exception_type") or "active trace"))
        rows.append({
            "id": str(item.get("id") or "TRC"),
            "exception_type": str(item.get("exception_type") or "Error"),
            "file": _sanitize_portable(root, str(item.get("culprit_file") or "unknown")),
            "line": int(item.get("culprit_line") or 0),
            "message": msg,
        })
    return rows


def _collect_defects(root: Path, exclude_ids: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Partition active DEFECT-* entries into (active, excluded) based on exclude_ids."""
    data = load_json(root / ".diagnostics" / "defect_catalog.json", {})
    active, excluded = [], []
    for item in data.get("defects") or []:
        if not isinstance(item, dict) or str(item.get("status") or "").lower() != "active":
            continue
        did = str(item.get("id") or "DEFECT")
        entry = {
            "id": did, "rule_id": str(item.get("rule_id") or "RULE"),
            "severity": str(item.get("severity") or "MEDIUM"),
            "file": _sanitize_portable(root, str(item.get("file") or "unknown")),
            "line": int(item.get("line") or 0),
            "message": _sanitize_portable(root, str(item.get("message") or "")),
        }
        (excluded if did.upper() in exclude_ids else active).append(entry)
    return active, excluded


def _collect_reconcile_drift(root: Path) -> list[dict[str, Any]]:
    """Collect flagged workspace plan drift rows using plan_reconcile."""
    return [
        {
            "slug": str(r.get("slug") or ""), "status": str(r.get("status") or ""),
            "path": _sanitize_portable(root, str(r.get("path") or "-")),
            "issues": [_sanitize_portable(root, str(i)) for i in (r.get("issues") or [])],
        }
        for r in inspect_workspace_plans(root) if r.get("issues")
    ]


def _collect_retro_integrity(root: Path) -> list[str]:
    """Collect missing or malformed retrospective warnings across .frontier/plans/*/."""
    plans_dir = get_frontier_dir(root) / "plans"
    if not plans_dir.is_dir():
        return []
    warnings: list[str] = []
    for sp in sorted(plans_dir.glob("*/state.json")):
        ps = load_json(sp, {})
        if not isinstance(ps, dict) or ps.get("child_plans"):
            continue
        slug = str(ps.get("slug") or sp.parent.name)
        done = sum(1 for m in (ps.get("milestones") or []) if isinstance(m, dict) and m.get("status") == "completed")
        entries = load_json(sp.parent / "retrospectives.json", [])
        if not isinstance(entries, list):
            entries = []
        for w in check_retro_integrity(entries, done, scope=slug):
            msg = w if w.startswith(f"{slug}:") else f"{slug}: {w}"
            warnings.extend([_sanitize_portable(root, msg)])
    return warnings


def _count_unpushed_commits(root: Path) -> tuple[int, str]:
    """Return (unpushed_count, status) where status is 'ok', 'no_upstream', or 'not_git'."""
    try:
        inside = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True, timeout=5)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return 0, "not_git"
        res = subprocess.run(["git", "-C", str(root), "rev-list", "--count", "@{u}..HEAD"], capture_output=True, text=True, timeout=5)
        if res.returncode != 0:
            return 0, "no_upstream"
        return int(res.stdout.strip() or "0"), "ok"
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0, "not_git"


def collect_pending_state(root: Path, exclude_defects: set[str] | None = None) -> dict[str, Any]:
    """Gather all gitignored local pending items for ``root`` into a portable summary dict."""
    excluded_ids = {d.strip().upper() for d in (exclude_defects or set()) if d.strip()}
    queue = _collect_learn_queue(root)
    traces = _collect_traces(root)
    active_defects, excluded_defects = _collect_defects(root, excluded_ids)
    drift = _collect_reconcile_drift(root)
    retro_warnings = _collect_retro_integrity(root)
    unpushed, git_state = _count_unpushed_commits(root)
    total = sum(len(v) for v in queue.values()) + len(traces) + len(active_defects) + len(drift) + len(retro_warnings)
    return {
        "total_pending": total, "unpushed_commits": unpushed, "git_state": git_state, **queue,
        "active_traces": traces, "active_defects": active_defects, "excluded_defects": excluded_defects,
        "reconcile_drift": drift, "retro_integrity": retro_warnings,
    }


def _build_task_lines(state: dict[str, Any]) -> list[str]:
    """Convert collected pending items into portable Milestone 1 markdown checkboxes."""
    lines: list[str] = []
    for key, target in (
        ("learn_project", "AGENTS.md"),
        ("learn_skill", "SKILL.md"),
        ("tool_gaps", "tooling"),
        ("proposals", "backlog"),
        ("escalations", "debugging"),
    ):
        for item in state.get(key) or []:
            lines.append(f"- [ ] **{target}**: {item}")
    for tr in state.get("active_traces") or []:
        loc = f"{tr['file']}:{tr['line']}" if tr["line"] else tr["file"]
        lines.append(f"- [ ] **{loc}**: Resolve `{tr['id']}` ({tr['exception_type']}) — {tr['message']}")
    for df in state.get("active_defects") or []:
        loc = f"{df['file']}:{df['line']}" if df["line"] else df["file"]
        lines.append(f"- [ ] **{loc}**: Fix `{df['id']}` [{df['severity']}] `{df['rule_id']}` — {df['message']}")
    for dr in state.get("reconcile_drift") or []:
        lines.append(f"- [ ] **{dr['path']}**: Reconcile `{dr['slug']}` [{dr['status']}] ({', '.join(dr['issues'])})")
    for warn in state.get("retro_integrity") or []:
        lines.append(f"- [ ] **retrospective**: Resolve integrity warning — {warn}")
    return lines


def _pick_verifier(root: Path) -> str:
    """Choose a portable verifier command matching the target repository layout."""
    if (root / "frontier-architect" / "scripts" / "plan_engine.py").is_file():
        return "sh frontier-architect/scripts/py.sh frontier-architect/scripts/plan_engine.py reconcile"
    if (root / "scripts" / "plan_engine.py").is_file():
        return "sh scripts/py.sh scripts/plan_engine.py reconcile"
    if (root / ".venv" / "bin" / "python").is_file():
        return ".venv/bin/python -m unittest discover"
    return "pytest"  # ``init`` refuses a bare python verifier


def render_pending_plan(root: Path, state: dict[str, Any], slug: str, date_str: str | None = None) -> str:
    """Render a portable Git-tracked ``.TODO/<slug>.md`` backlog plan from pending state."""
    day = date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    unpushed = state.get("unpushed_commits", 0)
    git_note = f"{unpushed} unpushed commit(s)" if state.get("git_state") == "ok" else state.get("git_state", "unknown")
    lines = [
        f"# Pending Work Handoff Backlog ({day})",
        "",
        f"Slug: `{slug}` | Pending items: {state['total_pending']} | Git state: {git_note}.",
        "Compiled from gitignored `.frontier/` and `.diagnostics/` state for portable cross-machine handoff.",
        "",
        "## Milestone 1: Resolve Pending Local Work",
        "",
        *_build_task_lines(state),
        "",
        f"Verifier: `{_pick_verifier(root)}`",
    ]
    excluded = state.get("excluded_defects") or []
    if excluded:
        lines += ["", "## Excluded Upstream / External Items", ""]
        lines.append("Tracked outside this repo (upstream tooling ownership; excluded from active checkboxes):")
        for df in excluded:
            loc = f"{df['file']}:{df['line']}" if df["line"] else df["file"]
            lines.append(f"- `{df['id']}` [{df['severity']}] `{df['rule_id']}` at `{loc}` — {df['message']}")
    return "\n".join(lines) + "\n"


def _emit_summary(state: dict[str, Any], slug: str, plan_rel: str, rendered: str, wrote: bool, inited: bool) -> None:
    """Print human-readable dry-run or written-plan output."""
    if state["total_pending"] == 0:
        print(f"[plan_engine] Clean repo: 0 pending items (unpushed commits: {state['unpushed_commits']}, git: {state['git_state']}).")
        return
    mode = "Wrote" if wrote else "Dry-run preview"
    print(f"[plan_engine] {mode}: {plan_rel} ({state['total_pending']} pending item(s), unpushed: {state['unpushed_commits']})")
    if inited:
        print(f"[plan_engine] Initialized plan ledger for slug '{slug}'.")
    if not wrote:
        print("\n" + rendered.rstrip())


def _format_compile_cmd(repo_path: Path, excluded_ids: set[str]) -> str:
    """Build a portable one-command compile-pending invocation for a repo path."""
    cmd = f"plan_engine.py compile-pending --root {shlex.quote(repo_path.as_posix())} --write --init"
    if excluded_ids:
        cmd += " --exclude-defect " + " ".join(sorted(excluded_ids))
    return cmd


def _format_git_note(entry: dict[str, Any]) -> str:
    """Format unpushed commit or git state label for summary output."""
    return f"{entry['unpushed_commits']} unpushed commit(s)" if entry["git_state"] == "ok" else str(entry["git_state"])


def summarize_repos(
    root: Path,
    repo_args: list[str],
    exclude_defects: set[str] | None = None,
) -> dict[str, Any]:
    """Summarize unpushed commits and gitignored pending counts across repositories."""
    excluded_ids = {d.strip().upper() for d in (exclude_defects or set()) if d.strip()}
    rows: list[dict[str, Any]] = []
    for raw in repo_args:
        candidate = Path(raw)
        repo_path = (candidate if candidate.is_absolute() else (root / candidate)).resolve()
        if not repo_path.is_dir():
            rows.append({
                "name": repo_path.name or raw, "repo": repo_path.as_posix(), "exists": False,
                "total_pending": 0, "unpushed_commits": 0, "git_state": "missing",
                "counts": {}, "compile_command": None,
            })
            continue
        st = collect_pending_state(repo_path, excluded_ids)
        counts = {k: len(st.get(k) or []) for k in (
            "learn_project", "learn_skill", "tool_gaps", "proposals", "escalations",
            "active_traces", "active_defects", "excluded_defects", "reconcile_drift", "retro_integrity",
        )}
        rows.append({
            "name": repo_path.name or raw, "repo": repo_path.as_posix(), "exists": True,
            "total_pending": st["total_pending"], "unpushed_commits": st["unpushed_commits"],
            "git_state": st["git_state"], "counts": counts,
            "compile_command": _format_compile_cmd(repo_path, excluded_ids) if st["total_pending"] > 0 else None,
        })
    return {
        "mode": "multi_repo_summary", "repos": rows,
        "total_pending": sum(r["total_pending"] for r in rows),
        "total_unpushed": sum(r["unpushed_commits"] for r in rows),
        "repos_needing_compile": sum(1 for r in rows if r["total_pending"] > 0),
    }


def _emit_multi_repo_summary(summary: dict[str, Any]) -> None:
    """Print human-readable multi-repo handoff summary and compile commands."""
    repos = summary["repos"]
    print(f"[plan_engine] Multi-repo handoff summary ({len(repos)} repo(s), {summary['total_pending']} pending item(s), {summary['total_unpushed']} unpushed commit(s)):")
    for entry in repos:
        state_txt = "missing" if not entry["exists"] else f"{entry['total_pending']} pending"
        print(f"  - {entry['name']} ({entry['repo']}): {state_txt}, {_format_git_note(entry)}")
        if entry["compile_command"]:
            print(f"    Next: {entry['compile_command']}")


def cmd_compile_pending(root: Path, args: argparse.Namespace) -> int:
    """CLI handler for ``plan_engine.py compile-pending``."""
    do_write = bool(getattr(args, "write", False))
    do_init = bool(getattr(args, "init", False))
    repos = list(getattr(args, "repos", None) or [])
    exclude_set = set(getattr(args, "exclude_defect", None) or [])
    if repos:
        if do_write or do_init:
            print("[plan_engine] Error: --repos is summary-only and cannot be combined with --write or --init.")
            return 1
        summary = summarize_repos(root, repos, exclude_set)
        if getattr(args, "json", False):
            print(json.dumps(summary, indent=2))
        else:
            _emit_multi_repo_summary(summary)
        return 0
    if do_init and not do_write:
        print("[plan_engine] Error: --init requires --write (dry-run does not modify workspace state).")
        return 1
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    slug = slugify(getattr(args, "slug", None) or f"pending_handoff_{day}")
    state = collect_pending_state(root, exclude_set)
    plan_rel = f".TODO/{slug}.md"
    rendered = render_pending_plan(root, state, slug) if state["total_pending"] > 0 else ""
    wrote = inited = False
    if do_write and state["total_pending"] > 0:
        target = root / ".TODO" / f"{slug}.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8", newline="\n")
        wrote = True
        if do_init:
            bootstrap_plan(root, target)
            exported = export_plan(root, slug)
            inited = True
    if getattr(args, "json", False):
        payload = {**state, "slug": slug, "plan_path": plan_rel if wrote or state["total_pending"] > 0 else None, "wrote": wrote, "initialized": inited, "exported": exported if inited else False}
        print(json.dumps(payload, indent=2))
        return 0
    _emit_summary(state, slug, plan_rel, rendered, wrote, inited)
    return 0
