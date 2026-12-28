#!/usr/bin/env python3
"""Independent collectors for `diagnose.py brief`. Each returns {"lines": [...], "data": ...}.

A collector may raise; `brief.py` turns that into `UNAVAILABLE (<reason>)` for its section only.
"""

from datetime import datetime, timezone
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import observation_store as store
import observation_correlate as correlate
import observation_link
import probe_history
import probe_runner

FINDING_KINDS = ("element", "error", "network", "note")
RUN_TIMEOUT = 60.0
DEFAULT_STALE_DAYS = 7
_COMMIT_GRACE_SECONDS = 60


class SectionUnavailable(Exception):
    """Raised by a collector when its data source does not exist (not an error in the app)."""


def _run(cmd: list[str], cwd: Path, timeout: float = 20.0) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def _upstream_line(ws: Path) -> str:
    ab = _run(["git", "rev-list", "--left-right", "--count", "@{upstream}...HEAD"], ws)
    if ab.returncode == 0 and len(ab.stdout.split()) == 2:
        behind, ahead = ab.stdout.split()
        return f"ahead {ahead} / behind {behind}"
    return "no upstream configured"


def git(ws: Path, _ctx: dict) -> dict[str, Any]:
    if _run(["git", "rev-parse", "--is-inside-work-tree"], ws).stdout.strip() != "true":
        raise SectionUnavailable("not a git repository")
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], ws)
    has_commits = branch.returncode == 0
    if not has_commits:  # HEAD resolves to nothing until the first commit; its branch name still exists
        branch = _run(["git", "symbolic-ref", "--short", "HEAD"], ws)
    lines = [f"branch: {branch.stdout.strip()}", _upstream_line(ws) if has_commits else "no commits yet"]
    status = [ln for ln in _run(["git", "status", "--short"], ws).stdout.splitlines() if ln.strip()]
    counts = {"untracked": sum(1 for s in status if s.startswith("??")), "modified": sum(1 for s in status if not s.startswith("??"))}
    lines.append(f"working tree: {counts['modified']} modified, {counts['untracked']} untracked" if status else "working tree: clean")
    return {"lines": lines, "data": {"branch": branch.stdout.strip(), **counts}}


def _plan_engine_candidates() -> list[Path]:
    here = Path(__file__).resolve().parent
    env_dir = os.environ.get("FRONTIER_ARCHITECT_DIR")
    rel = Path("scripts") / "plan_engine.py"
    return [c for c in (
        Path(env_dir) / rel if env_dir else None,
        here.parent.parent / "frontier-architect" / rel,
        Path.cwd() / ".claude" / "skills" / "frontier-architect" / rel,
        Path.home() / ".claude" / "skills" / "frontier-architect" / rel,
        Path.home() / ".gemini" / "config" / "skills" / "frontier-architect" / rel,
    ) if c]


def plans(ws: Path, _ctx: dict) -> dict[str, Any]:
    todo = ws / ".TODO"
    count = len(list(todo.glob("*.md"))) if todo.is_dir() else 0
    engine = next((c for c in _plan_engine_candidates() if c.is_file()), None)
    if engine is not None and not (ws / ".frontier").is_dir():
        # `plan_engine status` provisions .frontier/; brief is read-only, so do not trigger that.
        return {"lines": [f"{count} plan file(s) in .TODO; no .frontier ledger (register with plan_engine.py init)"], "data": {"plans": count, "engine": True}}
    if engine is None:
        return {"lines": [f"{count} plan file(s) in .TODO; frontier-architect not found"], "data": {"plans": count, "engine": False}}
    out = _run([sys.executable, str(engine), "status"], ws).stdout.splitlines()
    keep = [ln.strip() for ln in out if ln.startswith(("Plan:", "Slug:", "Progress:")) or "[▶]" in ln]
    return {"lines": keep or [f"{count} plan file(s) in .TODO; no active plan reported"], "data": {"plans": count, "engine": True}}


def spikes(ws: Path, _ctx: dict) -> dict[str, Any]:
    """Read-only SPIKE ledger summary from ``.frontier/spikes/*/state.json`` (stale = active past timebox)."""
    states: list[dict[str, Any]] = []
    for sp in sorted((ws / ".frontier" / "spikes").glob("*/state.json")):
        try:
            state = json.loads(sp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(state, dict):  # one malformed SPIKE (list/null/str JSON) must not poison the section
            states.append(state)
    if not states:
        return {"lines": ["no SPIKEs recorded"], "data": {"active": 0, "closed": 0, "promoted": 0, "stale": []}}
    counts = {k: sum(1 for st in states if st.get("status") == k) for k in ("active", "closed", "promoted")}
    now, stale = datetime.now(timezone.utc), []
    for st in states:
        created = _parse_utc(st.get("created"))
        try:
            days = float(st.get("timebox_days") or 7)
        except (TypeError, ValueError):
            days = 7.0
        if days != days or days <= 0:  # NaN / non-positive -> default timebox
            days = 7.0
        if st.get("status") == "active" and created and (now - created).total_seconds() > days * 86400:
            stale.append(str(st.get("slug", "?")))
    lines = [f"active={counts['active']} closed={counts['closed']} promoted={counts['promoted']} stale={len(stale)}"]
    lines += [f"! stale (past timebox): {slug}" for slug in stale]
    return {"lines": lines, "data": {**counts, "stale": stale}}


def _obs_line(entry: dict[str, Any], traces: list[str]) -> str:
    tail = f" traces: {', '.join(traces)}" if traces else ""
    return (f'{entry["id"]} {entry.get("page_path") or "-"} {entry.get("selector") or "-"} '
            f'"{entry.get("message", "")}" ({entry.get("occurrence_count", 1)}x){tail}')


def observations(ws: Path, _ctx: dict) -> dict[str, Any]:
    folder, source = observation_link.open_store(ws)
    if not (folder / ".diagnostics" / store.CATALOG_NAME).is_file():  # load_catalog would create .diagnostics/
        return {"lines": ["No active observations."], "data": {"findings": [], "ideas": []}}
    active = store.list_observations(folder, status="active", limit=0)
    traces_dir = folder / ".diagnostics" / "traces"
    findings, ideas = [], []
    for entry in active:
        ids = entry.get("correlated_traces") or (correlate.correlate(entry, traces_dir) if traces_dir.is_dir() else [])
        (ideas if entry["kind"] == "idea" else findings).append((entry, ids))
    lines = [f"Findings ({len(findings)}):"] + [f"  {_obs_line(e, t)}" for e, t in findings]
    lines += [f"Ideas ({len(ideas)}):"] + [f"  {_obs_line(e, t)}" for e, t in ideas]
    if not active:
        lines = ["No active observations."]
    if source:
        lines.insert(0, observation_link.describe(folder, source))
    return {"lines": lines, "data": {"findings": [dict(e, correlated_traces=t) for e, t in findings], "ideas": [e for e, _ in ideas]}}


def _parse_utc(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _catalog_timestamp(path: Path, payload: dict[str, Any]) -> datetime:
    for key in ("updated_at", "generated_at", "scanned_at", "last_updated"):
        dt = _parse_utc(payload.get(key))
        if dt is not None:
            return dt
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)


_DIAG_PREFIXES = (".diagnostics/", ".frontier/")


def _git_change_state(ws: Path) -> tuple[datetime | None, bool] | None:
    """Return (latest_commit_ts, has_dirty_non_diag_files), or None if not a git repo."""
    try:
        top = _run(["git", "rev-parse", "--is-inside-work-tree"], ws, timeout=5.0)
        if top.returncode != 0 or top.stdout.strip().lower() != "true":
            return None
        log = _run(["git", "log", "-1", "--format=%ct"], ws, timeout=5.0)
        commit_ts = (
            datetime.fromtimestamp(int(log.stdout.strip()), tz=timezone.utc)
            if log.returncode == 0 and log.stdout.strip().isdigit()
            else None
        )
        st = _run(["git", "status", "--porcelain"], ws, timeout=5.0)
    except Exception:
        return None
    dirty = False
    if st.returncode == 0:
        for ln in st.stdout.splitlines():
            rel = ln[3:].strip().replace("\\", "/")
            if rel and not rel.startswith(_DIAG_PREFIXES):
                dirty = True
                break
    return commit_ts, dirty


def _catalog_staleness(ws: Path, path: Path, payload: dict[str, Any], max_age_days: int = DEFAULT_STALE_DAYS) -> str | None:
    now = datetime.now(timezone.utc)
    cat_ts = _catalog_timestamp(path, payload)
    age_secs = max(0.0, (now - cat_ts).total_seconds())
    age_str = probe_history.age(cat_ts.isoformat(), now=now)
    git_state = _git_change_state(ws)
    if git_state is None:
        return f"stale: last updated {age_str} ago" if age_secs >= max_age_days * 86400 else None
    commit_ts, dirty = git_state
    predates_commit = commit_ts is not None and (commit_ts - cat_ts).total_seconds() > _COMMIT_GRACE_SECONDS
    if not predates_commit and not dirty:
        return None
    reason = "predates latest commit" if predates_commit else "uncommitted changes"
    return f"stale: last updated {age_str} ago; {reason}"


def _trace_message(issue: dict[str, Any]) -> str:
    raw = issue.get("message") or issue.get("summary")
    if not raw:
        samples = issue.get("sample_messages") or []
        raw = samples[-1] if samples else ""
    return " ".join(str(raw).split())[:80]


def _trace_location(issue: dict[str, Any]) -> str:
    if loc := issue.get("location"):
        return str(loc)
    file_path = issue.get("culprit_file") or issue.get("file") or ""
    line_no = issue.get("culprit_line") or issue.get("line") or 0
    if not file_path:
        return ""
    return f"{file_path}:{line_no}" if line_no else str(file_path)


def _trace_line(issue: dict[str, Any]) -> str:
    tid = issue.get("id", issue.get("fingerprint", "?"))
    exc_type = issue.get("exception_type", issue.get("type", "Exception"))
    loc = _trace_location(issue)
    count = int(issue.get("occurrence_count", 1) or 1)
    last_seen = str(issue.get("last_seen", "") or "")
    last_part = f", last {last_seen[:10]}" if last_seen else ""
    msg = _trace_message(issue) or str(issue.get("culprit_func") or "(no message)")
    loc_part = f" @ {loc}" if loc else ""
    return f"  {tid} {exc_type}{loc_part} ({count}x{last_part}): {msg}"


def defects(ws: Path, _ctx: dict) -> dict[str, Any]:
    path = ws / ".diagnostics" / "defect_catalog.json"
    if not path.is_file():
        raise SectionUnavailable("no .diagnostics/defect_catalog.json (run `diagnose.py scan`)")
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = [d for d in payload.get("defects", []) if d.get("status", "active") == "active"]
    stale = _catalog_staleness(ws, path, payload)
    header = f"{len(items)} open defect(s)" + (f" ({stale})" if stale else "")
    lines = [header] + [f'  {d.get("id", "?")} [{d.get("severity", "?")}] {d.get("file", d.get("path", ""))} {d.get("message", d.get("rule", ""))}' for d in items[:5]]
    if len(items) > 5:
        lines.append(f"  ... +{len(items) - 5} more (run diagnose.py scan)")
    return {"lines": lines, "data": {"open": len(items), "top": items[:5], "stale": bool(stale), "stale_reason": stale}}


def traces(ws: Path, _ctx: dict) -> dict[str, Any]:
    path = ws / ".diagnostics" / "trace_catalog.json"
    if not path.is_file():
        raise SectionUnavailable("no .diagnostics/trace_catalog.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    all_active = [i for i in payload.get("issues", []) if i.get("status", "active") == "active"]
    issues = [i for i in all_active if i.get("origin", "live") != "test"]
    test_count = len(all_active) - len(issues)
    issues.sort(key=lambda i: str(i.get("last_seen", "")), reverse=True)
    stale = _catalog_staleness(ws, path, payload)
    header = f"{len(issues)} active trace issue(s)" + (f" ({stale})" if stale else "")
    lines = [header] + [_trace_line(i) for i in issues[:5]]
    if len(issues) > 5:
        lines.append(f"  ... +{len(issues) - 5} more (run diagnose.py traces)")
    return {"lines": lines, "data": {"active": len(issues), "test_issues": test_count, "top": issues[:5], "stale": bool(stale), "stale_reason": stale}}


def probes(ws: Path, ctx: dict) -> dict[str, Any]:
    registered = probe_runner.list_probes(workspace_root=ws)
    if ctx.get("run_probes"):
        for p in registered:
            res = probe_runner.run_probe(p.name, python_bin=sys.executable, workspace_root=ws, timeout=RUN_TIMEOUT)
            probe_history.record(ws, res)
        label = "fresh"
    else:
        label = None
    history = probe_history.load(ws)
    lines, data = [f"{len(registered)} probe(s) registered"], []
    for p in registered:
        h = history.get(p.name)
        if not h:
            lines.append(f"  {p.name}: never run")
            data.append({"probe": p.name, "status": "never_run"})
            continue
        tag = label or f"last run {probe_history.age(h.get('ran_at', ''))} ago"
        lines.append(f"  {p.name}: {h['status']} ({tag}) {h.get('summary', '')}")
        data.append({"probe": p.name, **h, "source": label or "recorded"})
    return {"lines": lines, "data": data}


def architecture(ws: Path, _ctx: dict) -> dict[str, Any]:
    import arch_mapper
    rep = arch_mapper.scan_architecture(ws)
    viol = rep["modularity_violations"]
    over = viol["files_over_500"] + viol["files_350_to_499"]
    lines = [f"{rep['total_files']} files, {rep['total_lines']} lines; {len(over)} file(s) over 350 lines (test files not counted)"]
    lines += [f"  {f['path']} ({f['lines']}L)" for f in over[:3]]
    lines += [f"coupling: {pkg} -> {', '.join(deps[:3])}" for pkg, deps in list(rep["cross_package_coupling"].items())[:3]]
    return {"lines": lines, "data": {"files_over_350": len(over), "total_files": rep["total_files"]}}
