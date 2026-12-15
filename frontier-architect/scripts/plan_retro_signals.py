#!/usr/bin/env python3
"""What went wrong in a milestone: explicit entries, evidence-based suggestions, and later refutations.

Suggestions hold counts only, never transcript text: retrospectives are exported to git.
"""

from pathlib import Path
from typing import Any
import argparse
import re

from plan_state import get_frontier_dir, ledger_lock, load_json, save_json

_PLACEHOLDERS = {"", "none", "n/a", "null"}
_REFUTED_RE = re.compile(r"\b(?:refuted|disproved|disproven|ruled out|falsified)\b", re.I)


def _text(val: Any) -> str:
    """Stripped text, or an empty string for missing values and placeholders such as ``none``."""
    text = str(val).strip() if val is not None else ""
    return "" if text.lower() in _PLACEHOLDERS else text


def went_wrong_items(went_wrong: Any, better: Any) -> list[str]:
    """One string per problem, so the better approach stays attached through rollups and exports."""
    wrong, improved = _text(went_wrong), _text(better)
    if wrong and improved:
        return [f"{wrong} | Better: {improved}"]
    return [wrong] if wrong else ([f"Better: {improved}"] if improved else [])


def suggest_went_wrong(entry: dict[str, Any], row: dict[str, Any] | None = None) -> list[str]:
    """Describe the evidence that something went wrong: retries, audits, hooks, hypotheses, corrections."""
    row = row or {}
    out: list[str] = []
    if retries := int(entry.get("retries") or 0):
        kinds = ", ".join(f"{k}={v}" for k, v in sorted((row.get("failures") or {}).items()))
        out.append(f"{retries} failed command(s) or retries" + (f" ({kinds})" if kinds else ""))
    if catches := int(row.get("audit_catches") or 0):
        out.append(f"{catches} audit failure(s)")
    if blocks := len(row.get("hook_blocks") or []):
        out.append(f"{blocks} hook denial(s)")
    if refuted := len(_REFUTED_RE.findall(str(entry.get("hypotheses_text") or ""))):
        out.append(f"{refuted} refuted hypothesis(es)")
    if corrections := len(row.get("user_corrections") or []):
        out.append(f"{corrections} user correction(s)")
    return out


def apply_went_wrong(entry: dict[str, Any], args: argparse.Namespace, row: dict[str, Any] | None = None) -> None:
    """Fill ``went_wrong``; when the flag is missing but evidence exists, store suggestions and warn."""
    raw, better = getattr(args, "went_wrong", None), getattr(args, "better", None)
    entry["went_wrong"] = went_wrong_items(raw, better)
    if raw is None:
        if suggestions := suggest_went_wrong(entry, row):
            entry["went_wrong_suggested"] = suggestions
            print("[plan_engine] Warning: --went-wrong omitted, but the evidence shows problems. Re-run with --went-wrong \"<what>\" --better \"<improved approach>\" (or --went-wrong none):")
            for item in suggestions:
                print(f"  - {item}")
    elif _text(raw) and better is None:
        print("[plan_engine] Warning: --went-wrong has no --better (the improved approach, or none).")


def went_wrong_summary(entries: list[dict[str, Any]]) -> list[str]:
    """Deduplicated digest lines: recorded problems, refutations, then unconfirmed evidence."""
    recorded, refuted, hints = [], [], []
    for e in entries:
        tag = f"M{e.get('milestone_index')}"
        recorded += [str(x) for x in e.get("went_wrong") or [] if _text(x)]
        refuted += [f"{tag} refuted by: {x}" for x in e.get("refuted_by") or []]
        hints += [f"{tag} unconfirmed, from evidence: {x}" for x in e.get("went_wrong_suggested") or []]
    return list(dict.fromkeys([*recorded, *refuted, *hints]))


def _amend(entries: Any, milestone: int, refutation: str, wrong: list[str], slug: str | None = None) -> int:
    """Attach the refutation to every entry of the milestone; returns how many matched."""
    hits = [e for e in entries if isinstance(e, dict) and e.get("milestone_index") == milestone
            and (slug is None or e.get("_slug") == slug)] if isinstance(entries, list) else []
    for e in hits:
        e["refuted_by"] = list(dict.fromkeys([*(e.get("refuted_by") or []), refutation]))
        if wrong:
            e["went_wrong"] = list(dict.fromkeys([*(e.get("went_wrong") or []), *wrong]))
            e.pop("went_wrong_suggested", None)
    return len(hits)


def mark_refuted(root: Path, slug: str, milestone: int, args: argparse.Namespace) -> bool:
    """Amend a logged retrospective that a later live check disproved; False when none is logged."""
    refutation = _text(args.refuted_by)
    wrong = went_wrong_items(getattr(args, "went_wrong", None), getattr(args, "better", None))
    fdir = get_frontier_dir(root)
    retro_path, state_path = fdir / "plans" / slug / "retrospectives.json", fdir / "state.json"
    with ledger_lock(retro_path):
        retros = load_json(retro_path, [])
        if not _amend(retros, milestone, refutation, wrong):
            print(f"[plan_engine] Error: no retrospective logged for {slug} M{milestone}; log it before --refuted-by.")
            return False
        save_json(retro_path, retros)
    with ledger_lock(state_path):
        ws = load_json(state_path, {})
        if _amend(ws.get("retrospectives"), milestone, refutation, wrong, slug=slug):
            save_json(state_path, ws)
    print(f"[plan_engine] Marked {slug} M{milestone} as refuted by: {refutation}")
    return True
