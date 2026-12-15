#!/usr/bin/env python3
"""Read-only check of the commits made during audited sessions (wired into ``transcript-audit``).

Rules: ``plan-missing`` (``Plan:`` names a file the commit does not hold), ``todo-deleted`` (a ``.TODO`` file removed
with no tracked destination), ``file-list-body`` (bullets that repeat what git stores), ``milestone-unfinished``
(``Plan-Milestone`` for a milestone still open) and ``ledger-redundant`` (an export that adds nothing to its plan).
Every rule reads the commit's own tree, so a later fix does not hide the finding. Only commits reachable from HEAD count.
"""

import importlib.util
import json
import re
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

import transcript_sources as src
from regress_refs import git
from transcript_io import _LOG_REL

GRACE = timedelta(minutes=30)  # the user often commits from a terminal shortly after the session's last step
MAX_COMMITS = 500
_BULLET = re.compile(r"^\s*[-*]\s+`?(?P<path>[^\s`]+)`?(?:\s+\([A-Z?]{1,2}\))?\s*$")
_PLAN = re.compile(r"^Plan:\s*`?([^\s`#]+)(?:#[^\s`]*)?`?\s*$", re.M)  # older commits append "#milestone-5"
_MILESTONE = re.compile(r"^Plan-Milestone:\s*([\w-]+)#(\d+)\s*$", re.M)
_LEDGER = re.compile(r"^\.TODO/ledger/(?!_)[^/]+\.json$")


def _show(root: Path, sha: str, path: str) -> str | None:
    """Content of ``path`` in the commit's tree, or None when it is not there."""
    code, out = git(root, "show", f"{sha}:./{path}")
    return out if code == 0 else None


def _plan_paths(value: str) -> list[str]:
    if "/" in value or value.endswith(".md"):
        return [value]
    return [f".TODO/{value}.md", f".TODO/archive/{value}.md"]


def _changes(root: Path, sha: str) -> list[tuple[str, str]]:
    """``(status, path)`` per changed file; a rename reports only its destination."""
    _, out = git(root, "-c", "core.quotepath=off", "show", "--relative", "-M", "--name-status", "--format=", sha)
    rows = [line.split("\t") for line in out.splitlines() if "\t" in line]
    return [(r[0][:1], r[-1]) for r in rows]


def _check_plan(root: Path, sha: str, body: str) -> list[tuple[str, str]]:
    return [("plan-missing", f"Plan: {value} is not in this commit") for value in _PLAN.findall(body)
            if all(_show(root, sha, p) is None for p in _plan_paths(value))]


def _check_deleted(root: Path, sha: str, changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    gone = [p for status, p in changes if status == "D" and p.startswith(".TODO/") and p.endswith(".md")]
    if not gone:
        return []
    _, tree = git(root, "ls-tree", "-r", "--name-only", sha, ".TODO")
    kept = {PurePosixPath(p).name for p in tree.splitlines()}
    return [("todo-deleted", f"{p} deleted with no tracked copy") for p in gone if PurePosixPath(p).name not in kept]


def _check_bullets(body: str, changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    paths = [p for _, p in changes]
    listed = [m["path"] for line in body.splitlines() if (m := _BULLET.match(line))]
    same = [b for b in listed if b in paths or (b.endswith("/") and any(p.startswith(b) for p in paths))]
    return [("file-list-body", f"{len(same)} bullet(s) only repeat the changed files")] if same else []


def _plan_parser() -> Any:
    """frontier-architect's ``plan_parser`` when that skill sits next to this one, else None (rule skipped)."""
    path = Path(__file__).resolve().parents[2] / "frontier-architect" / "scripts" / "plan_parser.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_retro_plan_parser", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _check_milestone(root: Path, sha: str, body: str) -> list[tuple[str, str]]:
    found = _MILESTONE.findall(body)
    parser = _plan_parser() if found else None
    out: list[tuple[str, str]] = []
    for slug, index in found if parser else []:
        text = next((t for p in _plan_paths(slug) if (t := _show(root, sha, p)) is not None), None)
        if text is None:
            continue  # no tracked plan to compare with
        done = {m["index"] for m in parser.parse_plan_markdown(text)["milestones"] if m["is_complete"]}
        if int(index) not in done:
            out.append(("milestone-unfinished", f"Plan-Milestone: {slug}#{index}, but the plan shows it open"))
    return out


def _check_ledgers(root: Path, sha: str, changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for path in (p for status, p in changes if status != "D" and _LEDGER.match(p)):
        try:
            doc = json.loads(_show(root, sha, path) or "")
        except ValueError:
            continue
        learn = doc.get("learn") if isinstance(doc, dict) else None
        has_learn = any(learn.values()) if isinstance(learn, dict) else bool(learn)
        if isinstance(doc, dict) and not (doc.get("retrospectives") or doc.get("parent") or doc.get("parent_plan") or has_learn):
            out.append(("ledger-redundant", f"{path} adds nothing to its plan"))
    return out


def check_commit(root: Path, sha: str, message: str) -> list[dict[str, str]]:
    """Findings for one commit as ``{"sha", "rule", "detail"}``."""
    body, changes = message.partition("\n")[2], _changes(root, sha)
    hits = [*_check_plan(root, sha, body), *_check_deleted(root, sha, changes), *_check_bullets(body, changes),
            *_check_milestone(root, sha, body), *_check_ledgers(root, sha, changes)]
    return [{"sha": sha, "rule": rule, "detail": detail} for rule, detail in hits]


def _commits(root: Path) -> list[tuple[str, datetime, str]]:
    """``(sha, author date, message)``; the author date survives a rebase."""
    code, out = git(root, "log", f"-n{MAX_COMMITS}", "--no-merges", "--format=%h%x1f%aI%x1f%B%x1e")
    rows = [r.strip("\n").split("\x1f", 2) for r in out.split("\x1e")] if code == 0 else []
    return [(r[0], datetime.fromisoformat(r[1].replace("Z", "+00:00")), r[2]) for r in rows if len(r) == 3]


def _log_path(row: dict[str, Any], brain: Path, claude_dir: Path) -> Path | None:
    if row.get("vendor") == "claude":
        found = src.find_claude_sessions(str(row.get("session_id") or row["cid"]), claude_dir)
        return found[0] if len(found) == 1 else None
    path = brain / str(row["cid"]) / _LOG_REL
    return path if path.is_file() else None


def _step_times(log: Path, root: Path) -> list[datetime]:
    """Step timestamps of a session that mentions ``root``; empty for a session about another repository."""
    from transcript_list import _ts  # lazy: it imports this module's caller
    from transcript_io import _iter_steps
    try:
        blob = log.read_text(encoding="utf-8", errors="replace").replace("\\\\", "/").lower()
    except OSError:
        return []
    if root.as_posix().lower() not in blob:
        return []
    steps = (s for s in _iter_steps(log) if isinstance(s, dict))
    return [t for s in steps if (t := _ts(s.get("timestamp") or s.get("created_at")))]


def _owner(when: datetime, times: dict[int, list[datetime]]) -> int | None:
    """Row whose last step before ``when`` is the closest, within ``GRACE``."""
    last = {i: max((t for t in ts if t <= when), default=None) for i, ts in times.items()}
    near = {i: t for i, t in last.items() if t and when - t <= GRACE}
    return max(near, key=lambda i: near[i]) if near else None


def attach(rows: list[dict[str, Any]], root: Path, brain: Path, claude_dir: Path | None = None) -> None:
    """Add ``commit_check`` (``checked`` count and ``findings``) to each row whose session made commits in ``root``."""
    times: dict[int, list[datetime]] = {}
    for i, row in enumerate(rows):
        log = None if row.get("missing") else _log_path(row, brain, claude_dir or src.default_claude_dir())
        if log and (found := _step_times(log, root)):
            times[i] = found
    for sha, when, message in _commits(root) if times else []:
        if (i := _owner(when, times)) is None:
            continue
        check = rows[i].setdefault("commit_check", {"checked": 0, "findings": []})
        check["checked"] += 1
        check["findings"] += check_commit(root, sha, message)


def format_notes(rows: list[dict[str, Any]]) -> str:
    """Markdown lines for the audit table; empty when no session made a commit."""
    lines: list[str] = []
    for row in rows:
        if check := row.get("commit_check"):
            lines.append(f"- COMMITS {row['cid'][:8]}: {check['checked']} checked, {len(check['findings'])} record problem(s)")
            lines += [f"  - {f['sha']} {f['rule']}: {f['detail']}" for f in check["findings"]]
    return "\n".join(lines)
