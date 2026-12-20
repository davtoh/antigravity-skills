#!/usr/bin/env python3
"""Read-only check of the commits made during audited sessions (wired into ``transcript-audit``).

Rules: ``plan-missing`` (``Plan:`` names a file the commit does not hold), ``todo-deleted`` (a ``.TODO`` file removed
with no tracked destination), ``file-list-body`` (bullets that repeat what git stores), ``milestone-unfinished``
(``Plan-Milestone`` for a milestone still open), ``ledger-redundant`` (an export that adds nothing to its plan),
``file-list-subject`` (changed file names used as the subject), ``verification-failed`` (a ``Verification: FAILED ...``
trailer), ``verification-unrecorded`` (a ``Verification:`` command the session never ran), ``conventional-prefix``
(mangled/unknown commit type prefix such as ``eat(``), and ``collapsed-trailer`` (``Verification:`` and
``Plan-Milestone:`` collapsed onto one line). A commit outside the
grace window still belongs to the session that advanced its ``Plan-Milestone``. Every rule reads the commit's own tree,
so a later fix does not hide the finding. Only commits reachable from HEAD count.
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
_VERIFY = re.compile(r"^Verification:\s*(.+?)\s*$", re.M)
_VERIFY_RUN = re.compile(r"plan_engine\.py\s+verify\s+([\w-]+)\b")
_ADVANCE = re.compile(r"plan_engine\.py\s+advance\s+([\w-]+)\s+--milestone[ =](\d+)")
_SHARED_SCRIPT_INV = re.compile(r"/[\w.-]+/scripts/[^\s\"'&;|)]+")
_EDIT_TOOLS = frozenset({"edit_file", "write_file", "Edit", "Write"})
_SUBJECT_TAG = re.compile(r"^[\w-]+(?:\([^)]*\))?!?:\s*(?:\[[^\]]*\]\s*)?")
_MORE = re.compile(r"\band \d+ more\b")
_NOT_RUN = re.compile(r"^(?:not run|none|n/a|skipped)\b", re.I)
_FAILED_VERIFY = re.compile(r"^FAILED\b", re.I)
_LEDGER = re.compile(r"^\.TODO/ledger/(?!_)[^/]+\.json$")
_CONVENTIONAL_TYPES = frozenset({"feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert"})
_PREFIX_RE = re.compile(r"^([A-Za-z][\w-]*)(?:\([^)]*\))?!?:\s")
_COLLAPSED_TRAILER = re.compile(r"^Verification:[^\n]+[ \t]+(Plan-Milestone:[ \t]*[\w-]+#\d+)", re.M)
_SKILLS_PREFIX = re.compile(r"(?:^|(?<=[\s'\"=;]))skills/")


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


def _check_subject(subject: str, changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """A subject that names changed files (``update a, b and 2 more``) says what git already stores."""
    text = _SUBJECT_TAG.sub("", subject)
    named: set[str] = set()
    for _, p in changes:
        fp = PurePosixPath(p)
        for n in sorted({fp.name, fp.stem}, key=len, reverse=True):
            if len(n) >= 4 and re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w.-])", text):
                named.add(n)
                break
    matched = sorted(named)
    if len(matched) >= 2 or (matched and _MORE.search(text)):
        return [("file-list-subject", f"subject names changed file(s): {', '.join(matched[:3])}")]
    return []


def _check_conventional_prefix(subject: str) -> list[tuple[str, str]]:
    """Flag mangled or unknown conventional commit prefixes (e.g. ``eat(`` or ``ocs(``)."""
    match = _PREFIX_RE.match(subject)
    if match and match.group(1).lower() not in _CONVENTIONAL_TYPES:
        return [("conventional-prefix", f"unknown or mangled conventional prefix: {match.group(1)!r}")]
    return []


def _check_collapsed_trailers(body: str) -> list[tuple[str, str]]:
    """Flag ``Verification:`` and ``Plan-Milestone:`` collapsed onto a single line."""
    if _COLLAPSED_TRAILER.search(body):
        return [("collapsed-trailer", "Verification: and Plan-Milestone: trailers are collapsed onto one line")]
    return []


def _normalize_cmd(text: str) -> str:
    """Normalize slashes and strip leading ``skills/`` prefixes for verification matching."""
    return _SKILLS_PREFIX.sub("", text.replace("\\", "/"))


def _check_verification(body: str, ran: str | None) -> list[tuple[str, str]]:
    """``Verification:`` must not report a failure and must show a command the session ran."""
    line = _VERIFY.search(body)
    if not line:
        return []
    raw = re.sub(r"[ \t]+Plan-Milestone:[ \t]*.*$", "", line.group(1)).strip()
    if _FAILED_VERIFY.match(raw):
        return [("verification-failed", f"Verification: {raw[:80]} records a failed check")]
    if ran is None:
        return []
    ran_norm = _normalize_cmd(ran)
    claim = re.sub(r"\s*\([^()]*\)\s*$", "", raw).strip()
    cmds = [" ".join(_normalize_cmd(c).split()) for c in claim.split(";") if c.strip()]
    if not cmds or _NOT_RUN.match(claim) or any(c in ran_norm for c in cmds):
        return []
    verified_slugs = set(_VERIFY_RUN.findall(ran_norm))
    if any(slug in verified_slugs for slug, _ in _MILESTONE.findall(body)):
        return []
    return [("verification-unrecorded", f"Verification: {claim[:80]} was not run in the session")]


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


def check_commit(root: Path, sha: str, message: str, ran: str | None = None) -> list[dict[str, str]]:
    """Findings for one commit as ``{"sha", "rule", "detail"}``; ``ran`` is the owning session's normalized log."""
    subject, _, body = message.partition("\n")
    changes = _changes(root, sha)
    hits = [*_check_conventional_prefix(subject), *_check_collapsed_trailers(body),
            *_check_plan(root, sha, body), *_check_deleted(root, sha, changes), *_check_bullets(body, changes),
            *_check_subject(subject, changes), *_check_milestone(root, sha, body), *_check_ledgers(root, sha, changes),
            *_check_verification(body, ran)]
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


def _blob(log: Path) -> str:
    """The session log as one string with JSON escapes of paths and quotes undone; '' when unreadable."""
    try:
        return log.read_text(encoding="utf-8", errors="replace").replace("\\\\", "/").replace('\\"', '"')
    except OSError:
        return ""


def _is_under_root(path_val: Any, root_l: str) -> bool:
    """True when ``path_val`` is ``root_l`` or sits inside it (case-insensitive POSIX comparison)."""
    if not path_val:
        return False
    norm = str(path_val).replace("\\", "/").rstrip("/").lower()
    return norm == root_l or norm.startswith(root_l + "/")


def _has_edit_in_root(steps: list[dict[str, Any]], root_l: str) -> bool:
    """True when any edit/write tool call targets a file inside ``root_l``."""
    for step in steps:
        for call in step.get("tool_calls") or []:
            if isinstance(call, dict) and call.get("name") in _EDIT_TOOLS:
                args = call.get("args") or call.get("input") or {}
                if isinstance(args, dict) and any(_is_under_root(args.get(k), root_l) for k in ("Path", "file_path", "TargetFile")):
                    return True
        msg = step.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in _EDIT_TOOLS:
                inp = block.get("input") or {}
                if isinstance(inp, dict) and any(_is_under_root(inp.get(k), root_l) for k in ("file_path", "path", "Path")):
                    return True
    return False


def _belongs_to_repo(steps: list[dict[str, Any]], root: Path, blob: str) -> bool:
    """True when the session works in ``root`` (not merely invoking ``root/<skill>/scripts/`` from another repo)."""
    root_l = root.as_posix().rstrip("/").lower()
    if root_l not in blob.lower():
        return False
    cwds = [s["cwd"] for s in steps if s.get("cwd")]
    if cwds:
        return any(_is_under_root(c, root_l) for c in cwds) or _has_edit_in_root(steps, root_l)
    if _has_edit_in_root(steps, root_l):
        return True
    stripped = re.sub(re.escape(root_l) + _SHARED_SCRIPT_INV.pattern, "", blob.lower())
    return root_l in stripped


def _step_times(log: Path, root: Path, blob: str) -> list[datetime]:
    """Step timestamps of a session that belongs to ``root``; empty for a session about another repository."""
    from transcript_list import _ts  # lazy: it imports this module's caller
    from transcript_io import _iter_steps
    if root.as_posix().rstrip("/").lower() not in blob.lower():
        return []
    steps = [s for s in _iter_steps(log) if isinstance(s, dict)]
    if not _belongs_to_repo(steps, root, blob):
        return []
    return [t for s in steps if (t := _ts(s.get("timestamp") or s.get("created_at")))]


def _started_by(when: datetime, ts: list[datetime]) -> bool:
    """True when ``ts`` has at least one step at or before ``when`` (commit not from an earlier session)."""
    return bool(ts) and when >= min(ts)


def _owner(when: datetime, times: dict[int, list[datetime]]) -> int | None:
    """Row whose last step before ``when`` is the closest, within ``GRACE``."""
    last = {i: max((t for t in ts if t <= when), default=None) for i, ts in times.items() if _started_by(when, ts)}
    near = {i: t for i, t in last.items() if t and when - t <= GRACE}
    return max(near, key=lambda i: near[i]) if near else None


def _advancer(
    message: str, blobs: dict[int, str], when: datetime | None = None, times: dict[int, list[datetime]] | None = None,
) -> int | None:
    """Row whose session started by ``when`` and ran ``plan_engine.py advance`` for a ``Plan-Milestone`` in ``message``."""
    wanted = {(slug, int(n)) for slug, n in _MILESTONE.findall(message)}
    for i, blob in blobs.items():
        if when is not None and times is not None and not _started_by(when, times.get(i) or []):
            continue
        if wanted & {(slug, int(n)) for slug, n in _ADVANCE.findall(blob)}:
            return i
    return None


def attach(rows: list[dict[str, Any]], root: Path, brain: Path, claude_dir: Path | None = None) -> None:
    """Add ``commit_check`` (``checked`` count and ``findings``) to each row whose session made commits in ``root``."""
    times: dict[int, list[datetime]] = {}
    blobs: dict[int, str] = {}
    for i, row in enumerate(rows):
        log = None if row.get("missing") else _log_path(row, brain, claude_dir or src.default_claude_dir())
        blob = _blob(log) if log else ""
        if log and (found := _step_times(log, root, blob)):
            times[i], blobs[i] = found, blob
    for sha, when, message in _commits(root) if times else []:
        i = _owner(when, times)
        if i is None:
            i = _advancer(message, blobs, when, times)
        if i is None:
            continue
        check = rows[i].setdefault("commit_check", {"checked": 0, "findings": []})
        check["checked"] += 1
        check["findings"] += check_commit(root, sha, message, " ".join(blobs[i].split()))


def format_notes(rows: list[dict[str, Any]]) -> str:
    """Markdown lines for the audit table; empty when no session made a commit."""
    lines: list[str] = []
    for row in rows:
        if check := row.get("commit_check"):
            lines.append(f"- COMMITS {row['cid'][:8]}: {check['checked']} checked, {len(check['findings'])} record problem(s)")
            lines += [f"  - {f['sha']} {f['rule']}: {f['detail']}" for f in check["findings"]]
    return "\n".join(lines)
