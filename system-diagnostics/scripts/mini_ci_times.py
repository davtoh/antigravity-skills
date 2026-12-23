#!/usr/bin/env python3
"""How long each test file took last time, so the slowest start first, and the time targets of `diagnose.py ci`.

Stored in `.diagnostics/ci_times.json` (local, git-ignored). Losing the file only costs a less even split of the next run.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

TIMES = Path(".diagnostics") / "ci_times.json"
TARGET_SECONDS = {"checks": 10, "fast": 120}


def load(root: Path) -> dict[str, float]:
    """Seconds per test file; {} when there is no readable record."""
    try:
        data = json.loads((root / TIMES).read_text(encoding="utf-8"))
        return {str(name): float(seconds) for name, seconds in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def save(root: Path, seconds: dict[str, float]) -> None:
    """Add the times of this run and drop files that are gone. A failure to write never fails the test run."""
    kept = {name: round(value, 2) for name, value in {**load(root), **seconds}.items() if (root / name).is_file()}
    tmp_name = ""
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=".ci_times_", suffix=".tmp", dir=str((root / TIMES).parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(kept, indent=1, sort_keys=True) + "\n")
        os.replace(tmp_name, root / TIMES)
    except OSError:
        if tmp_name:
            Path(tmp_name).unlink(missing_ok=True)


def summary(tier: str, seconds: float) -> str:
    """One line with the total time; it warns over the target, and a slow run still passes."""
    target = TARGET_SECONDS[tier]
    late = f" WARNING: over the target of {target} s; `{TIMES.as_posix()}` has the time of each test file" if seconds > target else f" (target {target} s)"
    return f"[mini-ci] Time: {seconds:.0f} s{late}"
