#!/usr/bin/env python3
"""Markdown rendering for mixed-vendor audits (Antigravity-only output stays byte-identical, D4)."""

from typing import Any

import transcript_auditor as ta
from transcript_checks import append_row_notes
from transcript_proposals import append_proposal_notes

SAID_SHOWN = 20  # printed per session; ``--json`` holds all of them


def _tokens_cell(row: dict[str, Any]) -> str:
    tok = row.get("tokens")
    if not tok:
        return "-"
    return f"{tok['input'] + tok['cache_creation']:,} in / {tok['cache_read']:,} cached / {tok['output']:,} out"


def _append_claude_notes(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Notes only the Claude reader can produce: hidden exit codes, denied or skipped calls, and what the user typed."""
    if r.get("masked_failures"):
        notes.append(f"- NOTE {cid8}: fails is a floor; {r['masked_failures']} piped (| head/tail) command(s) hid a failing exit code")
        notes += [f"  - masked: {m}" for m in r.get("masked_samples") or []]
    if r.get("hook_blocks"):
        notes.append(f"- NOTE {cid8}: {len(r['hook_blocks'])} hook denial(s), not counted in fails; classify each as correct deny or false positive")
        notes += [f"  - hook_block: {h}" for h in r["hook_blocks"]]
    if not_run := r.get("not_run"):
        notes.append(f"- NOTE {cid8}: {len(not_run)} call(s) never ran (pause or safety denial), not counted in fails")
        notes += [f"  - not_run: {n}" for n in not_run]
    if said := r.get("user_said"):
        more = f" (+{len(said) - SAID_SHOWN} more)" if len(said) > SAID_SHOWN else ""
        notes.append(f"- USER SAID {cid8}: {len(said)} message(s) after the first prompt; judge each, no cue filter{more}")
        notes += [f"  - {s}" for s in said[:SAID_SHOWN]]


def format_rows(rows: list[dict[str, Any]]) -> str:
    """Legacy table when no Claude row is present; otherwise the table gains ``vendor`` and ``tokens``."""
    if not any(r.get("vendor") == "claude" for r in rows):
        return ta.format_markdown(rows)
    out = ["| cid | vendor | steps | fails | subagents | dup reads | grade cap | tokens |", "|---|---|---:|---:|---:|---:|:--:|---|"]
    notes: list[str] = []
    for r in rows:
        cid8 = r["cid"][:8]
        if r.get("missing"):
            out.append(f"| {cid8} | - | MISSING | - | - | - | - | - |")
            continue
        out.append(f"| {cid8} | {r.get('vendor', 'gemini')} | {r['steps']} | {r['total_failures']} | {len(r['subagents'])} "
                   f"| {r['reads_after_subagent']} | {r['suggested_grade_cap']} | {_tokens_cell(r)} |")
        append_row_notes(r, cid8, notes)
        append_proposal_notes(r, cid8, notes)
        _append_claude_notes(r, cid8, notes)
        if r.get("token_note"):
            notes.append(f"- NOTE {cid8}: {r['token_note']} (informational, grade unchanged)")
    return "\n".join(out + ([""] + notes if notes else [""]))
