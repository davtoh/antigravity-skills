#!/usr/bin/env python3
"""Retrospective integrity/grade helpers extracted from plan_digest (budget split)."""

from typing import Any

from plan_gap_close import is_closed_gap

_GRADE_ORDER = "ABCDF"
_IGNORED_ESCALATIONS = {"", "none", "n/a", "null"}


def _grade_cap(steps: int | None, retries: int | None) -> str:
    """Best grade the plan-contracts.md rubric allows (SSOT for telemetry and digest checks)."""
    cap = "A"
    if (steps is not None and steps > 140) or (steps is not None and steps > 100 and retries is not None and retries >= 2) or (retries is not None and retries > 3):
        cap = "C"
    elif (steps is not None and steps > 60) or (retries is not None and retries >= 2):
        cap = "B"
    return cap


def _worse(grade: str, cap: str) -> bool:
    """True when ``grade`` is better than the rubric ``cap`` (i.e. inflated)."""
    raw = (grade or "A").strip().upper()[:1]
    base = raw if raw in _GRADE_ORDER else "A"
    return _GRADE_ORDER.index(base) < _GRADE_ORDER.index(cap)


def check_retro_integrity(
    entries: list[dict[str, Any]], completed_milestones: int = 0, scope: str = "",
    foreign_cids: set[str] | None = None,
) -> list[str]:
    """Return human-readable integrity warnings for retrospective entries."""
    issues: list[str] = []
    if completed_milestones > 0 and len(entries) < completed_milestones:
        prefix = f"{scope}: " if scope else ""
        issues.append(f"{prefix}missing retrospective entries ({len(entries)}/{completed_milestones} completed milestones logged)")
    for e in entries:
        tag = (f"{e['_plan']}:" if e.get("_plan") else "") + f"M{e.get('milestone_index')}"
        steps, retries = e.get("steps"), e.get("retries")
        if steps is None:
            issues.append(f"{tag}: --steps missing (grade cannot be validated; pass `transcript-audit` step count)")
        if retries is None:
            issues.append(f"{tag}: --retries missing")
        if not e.get("tool_reliability_scores"):
            issues.append(f"{tag}: empty tool_reliability_scores (unparsed --tri)")
        if not e.get("child_slug") and _worse(str(e.get("token_efficiency_grade", "A")), _grade_cap(steps, retries)):
            issues.append(f"{tag}: grade {e.get('token_efficiency_grade')} exceeds rubric cap {_grade_cap(steps, retries)}")
        cid = str(e.get("cid") or "").strip()
        if foreign_cids and cid.lower() in foreign_cids:
            issues.append(f"{tag}: cid {cid[:8]} does not reference this workspace (cross-repo session mismatch)")
    return issues


def _clean_items(entries: list[dict[str, Any]], key: str) -> list[str]:
    """Return deduplicated non-placeholder strings for ``key`` across retrospective entries."""
    return list(dict.fromkeys(str(t).strip() for e in entries for t in (e.get(key) or []) if str(t).strip().lower() not in _IGNORED_ESCALATIONS))


def _unresolved(entries: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Deduplicated /learn candidates and meaningful escalations across entries."""
    return _clean_items(entries, "learn_candidates"), _clean_items(entries, "root_causes_escalated")


def _unresolved_skill_items(entries: list[dict[str, Any]]) -> tuple[list[str], list[str]]:
    """Deduplicated skill /learn candidates and open tooling gaps across entries."""
    return _clean_items(entries, "skill_learn_candidates"), [g for g in _clean_items(entries, "tool_gaps") if not is_closed_gap(g)]
