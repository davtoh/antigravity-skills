#!/usr/bin/env python3
"""Regress-audit tag for ``diagnose.py commit-hint``: run ``regress-audit --no-tests`` and map its exit code.

Exit 0 -> ``CLEAN``, 1 -> ``FINDINGS``, anything else (2, timeout, missing engine) -> ``UNAVAILABLE``.
The commit message is never changed; the tag is advisory output only (stderr and the ``regress_audit`` JSON key).
"""

import subprocess
import sys
from pathlib import Path

TAGS = {0: "CLEAN", 1: "FINDINGS"}
_DIAGNOSE = Path(__file__).resolve().parent / "diagnose.py"


def regress_tag(root: Path, timeout: int = 60) -> str:
    """Return CLEAN / FINDINGS / UNAVAILABLE for the branch at ``root`` (never raises)."""
    cmd = [sys.executable, str(_DIAGNOSE), "regress-audit", "--root", str(root), "--no-tests", "--json"]
    try:
        res = subprocess.run(cmd, cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return "UNAVAILABLE"
    return TAGS.get(res.returncode, "UNAVAILABLE")


def tag_note(tag: str) -> str:
    """One-line stderr note for the tag."""
    if tag == "FINDINGS":
        return "# Regress-audit: FINDINGS: run `diagnose.py regress-audit` and review before committing."
    return f"# Regress-audit: {tag}" + (" (engine exited non-0/1; commit hint unchanged)." if tag == "UNAVAILABLE" else ".")
