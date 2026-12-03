#!/usr/bin/env python3
"""``Suggested Commit`` text for ``plan_engine advance`` (split out of plan_cli_helpers for budget)."""

import re
from typing import Any

_STATUS_TAIL = re.compile(
    r"\s*(?:—|--)\s*\*?(?:Active Execution Target|Deferred to (?:Next|Future) Turn(?:\s*/\s*Milestone)?|Completed|Pending|In Progress)\*?\s*$",
    re.IGNORECASE,
)
_BARE_ACTIVE = re.compile(r"\s+\*?Active\*?\s*$", re.IGNORECASE)


def clean_subject(title: str, fallback: str) -> str:
    """Make a milestone title shell- and commit-safe without gluing words together.

    Backticks and asterisks vanish; other punctuation (``&``, ``:``, quotes) becomes a space.
    Dots, slashes, underscores and hyphens survive so ``spike_engine.py`` stays readable.
    """
    text = _STATUS_TAIL.sub("", title)
    text = re.sub(r"\*?\([^)]*\)\*?", "", text)
    text = _BARE_ACTIVE.sub("", text)
    text = re.sub(r"[`*]", "", text)
    text = re.sub(r"[^\w\s./-]", " ", text)
    tokens = [t.rstrip("./-") for t in text.split()]
    tokens = [t for t in tokens if t and t not in ("-", ".", "/")]
    return " ".join(tokens).lower() or fallback


def build_commit_suggestion(ps: dict[str, Any], target_idx: int) -> str:
    """Build a conventional git commit suggestion for the completed milestone."""
    title = next((m["title"] for m in ps.get("milestones", []) if m.get("index") == target_idx), f"milestone {target_idx}")
    scope = ps.get("slug", "feature").replace("_plan", "").replace("_", "-")
    subject = clean_subject(title, f"complete milestone {target_idx}")
    return f'git commit -m "feat({scope}): {subject}"'


def with_trailers(hint: str, ps: dict[str, Any], target_idx: int) -> str:
    """Append the section 5 trailers under a real ``git commit`` hint; pass other hints (already committed, audit-only) through."""
    if not hint.startswith("git commit"):
        return hint
    body = "\n".join(build_commit_trailers(ps, target_idx))
    return f"{hint}\n  Commit body (AGENTS.md section 5; fill Verification with what you ran):\n{body}"


def build_commit_trailers(ps: dict[str, Any], target_idx: int) -> list[str]:
    """AGENTS.md section 5 trailer lines; verification stays a placeholder the agent must fill with what it ran."""
    plan_ref = ps.get("plan_path") or f".TODO/{ps.get('slug', 'plan')}.md"
    total = ps.get("total_milestones") or "?"
    return [
        f"  Plan: {plan_ref}#milestone-{target_idx}",
        f"  Milestone Status: Milestone {target_idx} of {total}",
        "  Verification: <exact command run>",
    ]
