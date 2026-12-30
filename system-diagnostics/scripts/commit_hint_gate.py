#!/usr/bin/env python3
"""Regress-audit gate for ``diagnose.py commit-hint``: run ``regress-audit --no-tests --uncommitted`` and show its findings.

Exit 0 -> ``CLEAN``, 1 -> ``FINDINGS``, anything else (2, timeout, missing engine) -> ``UNAVAILABLE``.
When skill docs or workflows changed it also runs their contract tests, the ones ``ci --checks`` runs.
The commit message is never changed; the output is advisory (stderr and the ``regress_*`` / ``contract_tests`` JSON keys).
"""

import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from mini_ci_checks import contract_step
from regress_origin import label

TAGS = {0: "CLEAN", 1: "FINDINGS"}
_FAILED_LINE_RE = re.compile(r"^\s*(?:FAILED \S+\.py\b|\| (?:(?:FAIL|ERROR): |\w*(?:Error|Exception): )).*")
_DIAGNOSE = Path(__file__).resolve().parent / "diagnose.py"
_DEBUG_SUBJECT_RE = re.compile(
    r"\b(?:debug|bug|crash|regression|hotfix|rca|broken|overflow|freeze|hang|leak|deadlock|traceback|exception)\b",
    re.I,
)
_DEBUG_BRANCH_RE = re.compile(r"^(?:fix|bugfix|hotfix|debug)/", re.I)
_RETRO_DATE_RE = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\]", re.M)


def regress_result(root: Path, timeout: int = 60) -> tuple[str, list[dict[str, Any]]]:
    """``(CLEAN | FINDINGS | UNAVAILABLE, findings)`` for the branch plus uncommitted files at ``root`` (never raises)."""
    cmd = [sys.executable, str(_DIAGNOSE), "regress-audit", "--root", str(root), "--no-tests", "--uncommitted", "--json"]
    try:
        res = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False)
        tag = TAGS.get(res.returncode, "UNAVAILABLE")
        found = json.loads(res.stdout)["findings"] if tag == "FINDINGS" else []
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return "UNAVAILABLE", []
    return tag, [f for f in found if f["severity"] != "info"]


def contract_result(root: Path, timeout: int = 60) -> tuple[str | None, list[str]]:
    """``(PASSED | FAILED | UNAVAILABLE, failure lines)`` of the contract tests; ``None`` when no skill doc or workflow changed."""
    steps = contract_step(root, sys.executable)
    if not steps:
        return None, []
    try:
        res = subprocess.run(steps[0], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return "UNAVAILABLE", []
    if res.returncode == 0:
        return "PASSED", []
    return "FAILED", [ln.strip().lstrip("| ") for ln in res.stdout.splitlines() if _FAILED_LINE_RE.match(ln)]


def contract_notes(tag: str | None, failures: list[str]) -> list[str]:
    """Stderr lines for ``contract_result``; a failure is a warning and does not block the hint."""
    if tag is None:
        return []
    if tag == "UNAVAILABLE":
        return ["# Contract tests: UNVERIFIED (they did not finish). Run `diagnose.py ci --root . --checks`."]
    if tag == "PASSED":
        return ["# Contract tests: PASSED."]
    return ["# WARNING: contract tests of the changed skill docs or workflows FAILED; GitHub runs them too. Fix before committing:",
            *(f"#   {line}" for line in failures)]


def recorded_in(root: Path, finding_id: str) -> str | None:
    """Live ``.TODO`` plan that already names the finding (archived plans are closed, so they do not count)."""
    for path in sorted((root / ".TODO").glob("*.md")):
        try:
            if finding_id in path.read_text(encoding="utf-8", errors="replace"):
                return f".TODO/{path.name}"
        except OSError:
            continue
    return None


def gate_notes(root: Path, tag: str, findings: list[dict[str, Any]]) -> list[str]:
    """Stderr lines: the tag, then every finding with its origin and what is still owed for it."""
    if tag == "UNAVAILABLE":
        return ["# Regress-audit: UNAVAILABLE (engine exited non-0/1; commit hint unchanged)."]
    if tag != "FINDINGS":
        return [f"# Regress-audit: {tag}."]
    lines = [f"# Regress-audit: FINDINGS ({len(findings)})"]
    open_count = 0
    for f in findings:
        where = recorded_in(root, f["id"])
        open_count += where is None
        lines += [f"#   [{f['severity']}] {f['id']} {f['evidence']['file']}: {f['detail']}",
                  f"#     introduced by: {label(f)}",
                  f"#     {'recorded in ' + where if where else 'OPEN: fix it, or record it'}"]
    if open_count:
        lines.append(f"# {open_count} open: fix each one before committing, or record it as a task that names its RA- id in a .TODO/*.md backlog.")
    return lines


def has_recent_debug_retro(root: Path, max_age_sec: float = 7200.0) -> bool:
    """True when ``.frontier/DEBUG_RETRO.md`` or ``.diagnostics/DEBUG_RETRO.md`` has a fresh recent entry."""
    now = time.time()
    today = datetime.now(timezone.utc).date()
    for rel in (Path(".frontier") / "DEBUG_RETRO.md", Path(".diagnostics") / "DEBUG_RETRO.md"):
        path = root / rel
        if not path.is_file():
            continue
        try:
            if (now - path.stat().st_mtime) > max_age_sec:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = _RETRO_DATE_RE.search(text)
        if match and abs((today - date.fromisoformat(match.group(1))).days) <= 1:
            return True
    return False


def _env_debug_session_missing_retro() -> bool:
    """Inspect only an explicitly configured active session env var (safe in unit tests)."""
    agy_cid = os.getenv("ANTIGRAVITY_CONVERSATION_ID", "").strip() or os.getenv("AGY_CONVERSATION_ID", "").strip()
    claude_sid = os.getenv("CLAUDE_CODE_SESSION_ID", "").strip()
    if not agy_cid and not claude_sid:
        return False
    try:
        if agy_cid:
            import transcript_auditor as ta
            row = ta.audit_conversation(ta.default_brain_dir(), agy_cid)
            return bool(row.get("is_debug_session") and not row.get("has_debug_retro"))
        import transcript_router as tr
        row = tr.audit(claude_sid, "claude")
        return bool(row.get("is_debug_session") and not row.get("has_debug_retro"))
    except Exception:
        return False


def _git_branch(root: Path) -> str:
    try:
        res = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=root, capture_output=True, text=True, timeout=5, check=False)
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def debug_retro_warning(
    root: Path, subject: str = "", plan_ref: str = "n/a", explicit_debug: bool = False, max_age_sec: float = 7200.0,
) -> str | None:
    """Advisory closeout reminder when a debug session invokes ``commit-hint`` without a recent ``debug-retro``."""
    if has_recent_debug_retro(root, max_age_sec=max_age_sec):
        return None
    has_retro_file = (root / ".frontier" / "DEBUG_RETRO.md").is_file() or (root / ".diagnostics" / "DEBUG_RETRO.md").is_file()
    is_fix_subject = plan_ref == "n/a" and subject.lower().startswith(("fix(", "fix:"))
    is_debug = explicit_debug or _env_debug_session_missing_retro() or (
        is_fix_subject and (bool(_DEBUG_BRANCH_RE.match(_git_branch(root))) or bool(_DEBUG_SUBJECT_RE.search(subject)) or has_retro_file)
    )
    if not is_debug:
        return None
    return (
        'WARNING (debug-retro missing): No recent DEBUG_RETRO.md entry found for this debug session. '
        'Run `diagnose.py debug-retro --symptom "<symptom>" --cause "<cause>" --status verified --cid <cid>` before closing.'
    )
