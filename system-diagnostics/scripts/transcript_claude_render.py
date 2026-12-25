#!/usr/bin/env python3
"""Markdown rendering for mixed-vendor audits (Antigravity-only output stays byte-identical, D4)."""

from typing import Any

import transcript_auditor as ta
from transcript_checks import append_row_notes
from transcript_claude_time import shared_run_notes, shared_slow_notes, time_note
from transcript_proposals import append_proposal_notes

_FILES_SHOWN = 8


def _tokens_cell(row: dict[str, Any]) -> str:
    tok = row.get("tokens")
    if not tok:
        return "-"
    return f"{tok['input'] + tok['cache_creation']:,} in / {tok['cache_read']:,} cached / {tok['output']:,} out"


def _append_claude_notes(r: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Notes only the Claude reader can produce: hidden exit codes and skipped calls."""
    if r.get("masked_failures"):
        notes.append(f"- NOTE {cid8}: fails is a floor; {r['masked_failures']} piped (| head/tail) command(s) hid a failing exit code")
        notes += [f"  - masked: {m}" for m in r.get("masked_samples") or []]
    if not_run := r.get("not_run"):
        notes.append(f"- NOTE {cid8}: {len(not_run)} call(s) never ran (pause or safety denial), not counted in fails")
        notes += [f"  - not_run: {n}" for n in not_run]


def _shell_edit_note(r: dict[str, Any], cid8: str) -> list[str]:
    files = r.get("shell_edits") or []
    more = f" (+{len(files) - _FILES_SHOWN} more)" if len(files) > _FILES_SHOWN else ""
    return [f"- NOTE {cid8}: shell commands wrote to at least {len(files)} tracked file(s) (informational): {', '.join(files[:_FILES_SHOWN])}{more}"] if files else []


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
        notes += _shell_edit_note(r, cid8) + time_note(r, cid8)
        if r.get("token_note"):
            notes.append(f"- NOTE {cid8}: {r['token_note']} (informational, grade unchanged)")
    notes += shared_run_notes(rows) + shared_slow_notes(rows)
    return "\n".join(out + ([""] + notes if notes else [""]))
