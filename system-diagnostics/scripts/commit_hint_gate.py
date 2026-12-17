#!/usr/bin/env python3
"""Regress-audit gate for ``diagnose.py commit-hint``: run ``regress-audit --no-tests --uncommitted`` and show its findings.

Exit 0 -> ``CLEAN``, 1 -> ``FINDINGS``, anything else (2, timeout, missing engine) -> ``UNAVAILABLE``.
The commit message is never changed; the output is advisory (stderr and the ``regress_*`` JSON keys).
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from regress_origin import label

TAGS = {0: "CLEAN", 1: "FINDINGS"}
_DIAGNOSE = Path(__file__).resolve().parent / "diagnose.py"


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
