#!/usr/bin/env python3
"""Advisory (warn-only) plan checks shared by ``plan_engine next`` and ``plan-doctor``.

Never writes. Three advisories: milestone targets absent from this workspace (likely another
repository), prose bullets mixed into a checkbox task list, and a ``Deferred`` label on the
milestone that is actually next. Also hosts the portfolio hint printed by bare ``status``.
"""

import re
from pathlib import Path
from typing import Any

from plan_parser import discover_plans, parse_plan_markdown

_PATH_RE = re.compile(r"(?:\*\*|`)([A-Za-z0-9_.-]+/[A-Za-z0-9_./-]*)(?:\*\*|`)")
_DEFERRED_RE = re.compile(r"deferred to", re.IGNORECASE)
_NOT_PATH_PAIRS = {"pass/fail", "and/or", "yes/no", "true/false", "on/off", "read/write", "input/output", "ci/cd", "ui/ux"}
_MIME_TOPS = {"text", "application", "image", "audio", "video", "multipart", "font", "message", "model"}


def _is_path_like(token: str) -> bool:
    """Reject placeholders (``TBD/``), ratios (``1/2``), slash-pairs (``CI/CD``) and MIME types."""
    parts = [p for p in token.split("/") if p]
    if not parts or parts[0].upper() == "TBD" or all(re.fullmatch(r"[\d.]+", p) for p in parts):
        return False
    low = token.lower().rstrip("/")
    if low in _NOT_PATH_PAIRS or (parts[0].lower() in _MIME_TOPS and len(parts) == 2 and "." not in parts[1]):
        return False
    return not (len(parts) == 2 and all(p.isalpha() and p.isupper() for p in parts))


def target_paths(milestone: dict[str, Any]) -> list[str]:
    """Repo-relative path-like tokens named in the milestone's task text."""
    found: list[str] = []
    for task in milestone.get("tasks", []):
        found += [p for p in _PATH_RE.findall(task["text"]) if _is_path_like(p) and p not in found]
    return found


def missing_target_warning(root: Path, milestone: dict[str, Any]) -> str | None:
    """Warn when a target path's top-level folder does not exist in this workspace.

    New files under an existing folder pass, and dot-folders (``.frontier/``) are created on demand;
    ``dashboard/...`` in a repo without ``dashboard/`` warns (all missing = likely another repository).
    """
    paths = target_paths(milestone)
    missing = [p for p in paths if not p.startswith(".") and not (root / p.split("/")[0]).exists()]
    if not missing:
        return None
    shown = ", ".join(missing[:3]) + (f" (+{len(missing) - 3} more)" if len(missing) > 3 else "")
    scope = "all" if len(missing) == len(paths) else f"{len(missing)} of {len(paths)}"
    return (f"[plan_engine] TARGET REPO WARNING: {scope} target path(s) of Milestone {milestone['index']} have no matching folder in "
            f"{root.name}/ ({shown}). The work may belong to another repository; confirm before editing.")


def mixed_bullet_warning(milestone: dict[str, Any]) -> str | None:
    """Warn when prose bullets sit inside a checkbox task list (they count as tasks)."""
    tasks = milestone.get("tasks", [])
    prose = [t for t in tasks if not t.get("has_checkbox")]
    if prose and len(prose) < len(tasks):
        return (f"[plan_engine] PLAN FORMAT WARNING: Milestone {milestone['index']} mixes {len(tasks) - len(prose)} checkbox task(s) "
                f"with {len(prose)} prose bullet(s) that are counted as tasks. Move scope notes outside the task list.")
    return None


def deferred_active_warning(parsed: dict[str, Any], active_idx: int) -> str | None:
    """Warn when the next milestone still carries a ``Deferred to Next Turn`` label."""
    m = next((m for m in parsed["milestones"] if m["index"] == active_idx), None)
    if m and not m["is_complete"] and _DEFERRED_RE.search(m["title"]):
        return f"[plan_engine] PLAN LABEL WARNING: Milestone {active_idx} is next but is still labeled 'Deferred to Next Turn / Milestone'."
    return None


def milestone_warnings(root: Path, parsed: dict[str, Any], active_idx: int) -> list[str]:
    """All advisories for the active milestone."""
    m = next((m for m in parsed["milestones"] if m["index"] == active_idx), None)
    if not m:
        return []
    found = [missing_target_warning(root, m), mixed_bullet_warning(m), deferred_active_warning(parsed, active_idx)]
    return [w for w in found if w]


def plan_advisories(root: Path, plan_p: Path) -> list[str]:
    """Advisories for the first incomplete milestone of one plan file."""
    parsed = parse_plan_markdown(plan_p.read_text(encoding="utf-8", errors="replace"))
    active = next((m["index"] for m in parsed["milestones"] if not m["is_complete"]), None)
    return milestone_warnings(root, parsed, active) if active is not None else []


def portfolio_hint(root: Path) -> str | None:
    """One-line pointer to the portfolio view when the workspace holds several plans."""
    count = len(discover_plans(root))
    if count < 2:
        return None
    return (f"\nNote: this shows ONE plan. {count} plans exist here; "
            "run `plan_engine.py plan-status` (aliases: `plans`, `portfolio`) for all of them.")
