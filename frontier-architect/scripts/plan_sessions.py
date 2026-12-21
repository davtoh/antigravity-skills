#!/usr/bin/env python3
"""Session ledger writer: ``.frontier/sessions.jsonl`` (decision D6), read by ``transcript-audit --plan``.

Line contract: ``{"v":1,"ts":ISO-UTC,"plan":slug,"milestone":int|null,"event":"advance|retrospective|handoff|manual",
"vendor":"claude|gemini","session_id":id,"inferred":false,"branch":"<optional>"}``.
Only a known session id is recorded (``CLAUDE_CODE_SESSION_ID`` under Claude Code); an unknown id is
never guessed: no line is written and a one-line notice goes to stderr. Failures never break the caller.
"""

from datetime import datetime, timezone
from pathlib import Path
import json
import os
import subprocess
import sys

from plan_state import get_frontier_dir

EVENTS = ("advance", "retrospective", "handoff", "manual")


def current_session() -> tuple[str, str]:
    """``(vendor, session_id)`` of the running agent; empty id when it cannot be known."""
    if claude_id := os.getenv("CLAUDE_CODE_SESSION_ID", "").strip():
        return ("claude", claude_id)
    if agy_id := os.getenv("AGY_CONVERSATION_ID", "").strip():
        return ("gemini", agy_id)
    return ("", "")


def _branch(root: Path) -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=root, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _already(path: Path, line: dict) -> bool:
    """True when the same plan/milestone/event/session was already recorded (hooks are idempotent)."""
    try:
        existing = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    keys = ("plan", "milestone", "event", "session_id")
    for raw in existing:
        try:
            old = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(old, dict) and all(old.get(k) == line[k] for k in keys):
            return True
    return False


def _recent_transcripts(brain: Path, log_rel: Path, max_age_sec: float) -> list[tuple[float, str, Path]]:
    """Return recent ``(mtime, cid, log_path)`` entries in ``brain`` newest first."""
    import time
    now = time.time()
    cands: list[tuple[float, str, Path]] = []
    for entry in brain.iterdir():
        log = entry / log_rel
        if not entry.is_dir() or not log.is_file():
            continue
        try:
            mtime = log.stat().st_mtime
        except OSError:
            continue
        if max_age_sec <= 0 or (now - mtime) <= max_age_sec:
            cands.append((mtime, entry.name, log))
    cands.sort(key=lambda item: item[0], reverse=True)
    return cands


def find_workspace_session_cid(
    root: Path, slug: str = "", milestone: int | None = None,
    brain_dir: str | None = None, max_age_sec: float = 7200.0,
) -> str | None:
    """Resolve active non-Claude session CID strictly scoped to ``root`` (never picks foreign/pathless logs)."""
    from plan_transcripts import _LOG_REL, _load_auditor, norm_transcript_text, session_ledger_cid
    if led_cid := session_ledger_cid(root, slug, milestone):
        return led_cid
    loaded = _load_auditor(brain_dir)
    if not loaded or not loaded[1].is_dir():
        return None
    root_low = root.resolve().as_posix().lower()
    slug_low = (slug or "").lower()
    if len(root_low) < 4:
        return None
    root_hit = ""
    for _mtime, cid, log in _recent_transcripts(loaded[1], _LOG_REL, max_age_sec)[:12]:
        try:
            blob = norm_transcript_text(log.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if root_low not in blob:
            continue
        if slug_low and len(slug_low) >= 4 and slug_low in blob:
            return cid
        if not root_hit:
            root_hit = cid
    return root_hit or None


def record_session(
    root: Path, plan: str, milestone: int | None, event: str = "manual",
    session_id: str | None = None, vendor: str | None = None, inferred: bool = False,
) -> bool:
    """Append one ledger line for the current session; returns True when a line was written."""
    cur_vendor, cur_sid = current_session()
    sid = (session_id or "").strip() or cur_sid
    resolved_vendor = vendor or (cur_vendor if sid == cur_sid and cur_vendor else "gemini")
    if not sid:
        if os.getenv("CLAUDECODE"):
            print("[plan_engine] session ledger: no session id (CLAUDE_CODE_SESSION_ID unset); nothing recorded.", file=sys.stderr)
        return False
    line = {"v": 1, "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "plan": plan,
            "milestone": milestone if isinstance(milestone, int) else None, "event": event if event in EVENTS else "manual",
            "vendor": resolved_vendor, "session_id": sid, "inferred": bool(inferred)}
    if branch := _branch(root):
        line["branch"] = branch
    path = get_frontier_dir(root) / "sessions.jsonl"
    try:
        if _already(path, line):
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(line) + "\n")
    except OSError:
        return False
    return True
