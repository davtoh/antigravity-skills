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
    total = ps.get("total_milestones") or "?"
    return f'git commit -m "feat({scope}): [M{target_idx}/{total}] {subject}"'


def milestone_commit_context(parsed: dict[str, Any], slug: str, target_idx: int) -> dict[str, Any]:
    """Body bullets (the milestone's task texts) and verifier commands pulled from the parsed plan, so nothing is typed by hand."""
    ms = next((m for m in parsed.get("milestones", []) if m.get("index") == target_idx), {})
    bullets = [re.sub(r"[`*]", "", t["text"]).strip() for t in ms.get("tasks", []) if t.get("text")]
    verify = "; ".join((parsed.get("verification_commands") or [])[:3]) or f"plan_engine.py verify {slug} (exit 0)"
    return {"bullets": bullets[:10], "verify": verify}


def render_heredoc(subject: str, body: list[str], trailers: list[str]) -> str:
    """One paste-ready ``git commit -F -`` heredoc; nothing but commit text inside it, no indentation, no prose."""
    parts = [subject, ""]
    if body:
        parts += [f"- {b}" for b in body] + [""]
    return "git commit -F - <<'EOF'\n" + "\n".join(parts + trailers) + "\nEOF"


def with_trailers(hint: str, ps: dict[str, Any], target_idx: int, ctx: dict[str, Any] | None = None) -> str:
    """Turn the ``git commit -m`` subject hint into a full paste-ready commit; pass other hints (already committed, audit-only) through.

    The ``Co-Authored-By`` trailer is deliberately not added here: attribution is vendor/harness specific.
    """
    m = re.fullmatch(r'git commit -m "(.*)"', hint)
    if not m:
        return hint
    ctx = ctx or {}
    return render_heredoc(m.group(1), ctx.get("bullets", []), build_commit_trailers(ps, target_idx, ctx.get("verify")))


def build_commit_trailers(ps: dict[str, Any], target_idx: int, verify: str | None = None) -> list[str]:
    """AGENTS.md section 5 trailer lines; Verification is the plan's registered verifier unless the caller knows better."""
    plan_ref = ps.get("plan_path") or f".TODO/{ps.get('slug', 'plan')}.md"
    total = ps.get("total_milestones") or "?"
    slug = ps.get("slug", "plan")
    return [
        f"Plan: {plan_ref}#milestone-{target_idx}",
        f"Milestone Status: Milestone {target_idx} of {total}",
        f"Verification: {verify or f'plan_engine.py verify {slug} (exit 0)'}",
        f"Plan-Milestone: {slug}#{target_idx}",
    ]
