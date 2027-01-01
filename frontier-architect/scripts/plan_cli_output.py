#!/usr/bin/env python3
"""The commit block that ``plan_engine advance`` and ``init`` print last (moved out of plan_cli_helpers for budget).

Same agent layout as ``diagnose.py commit-hint``: the message, a ``files:`` line, and the ``commit:`` line to run once
the user said yes in chat. The message is saved under its id, so ``commit-hint --commit <id>`` commits exactly this text.
No shell heredoc: nothing in the block is meant to be pasted into a shell.
"""

from pathlib import Path
import shutil
from typing import Any

from plan_commit_hint import is_message, store_commit

HEADER = "[plan_engine] Suggested Commit (show the message, the files: line, and the commit: <cli> --commit <id> line verbatim; ask the user to commit them, run the commit: line only on yes):"
_REFRESH_TEMPLATE = "# After the retrospective or any other edit, run {cli}: it keeps this message and prints a fresh id."
_BASELINE_CHARS = 120
NO_TOOL = "# No commit id (not a git repository, nothing changed, or system-diagnostics is missing); commit with the message above."


def commit_hint_cli(commit_audience_mod: Any | None = None) -> str:
    """Resolve ``commit-hint`` via ``commit_audience`` when provided, else ``PATH`` lookup."""
    if commit_audience_mod is not None:
        return commit_audience_mod.commit_line("x").removeprefix("commit: ").removesuffix(" --commit x")
    return "commit-hint" if shutil.which("commit-hint") else "diagnose.py commit-hint"


def refresh_line(commit_audience_mod: Any | None = None) -> str:
    """Build the refresh hint using the resolved ``commit-hint`` CLI invocation."""
    return _REFRESH_TEMPLATE.format(cli=commit_hint_cli(commit_audience_mod))


REFRESH = refresh_line()


def baseline_line(baseline: dict[str, Any]) -> str:
    """The last recorded verify on one line; a long command is cut, ``status --json`` has all of it."""
    command = " ".join(str(baseline.get("command")).split())
    if len(command) > _BASELINE_CHARS:
        command = command[:_BASELINE_CHARS].rsplit(" ", 1)[0] + " …"
    return f"Baseline: {command} -> Exit: {baseline.get('last_exit_code')} ({baseline.get('passed_tests')} passed)"


def commit_lines(root: Path | None, message: str, slug: str) -> str:
    """The message, then ``files:`` and ``commit:`` (or a note when the tool or the changes are missing)."""
    record = store_commit(root, message, slug) if root else None
    if record is None:
        return f"{message}\n\n{NO_TOOL}"
    import commit_audience  # importable once store_commit found system-diagnostics
    return f"{commit_audience.render_agent(message, record['changes'], record['id'])}\n{refresh_line(commit_audience)}"


def print_commit_block(block: str, root: Path | None = None, slug: str = "plan") -> None:
    """The commit block, or the note or refusal (``REFUSED ...``, ``(Already committed ...)``) that replaced it."""
    if not is_message(block):
        print(f"[plan_engine] Suggested Commit {block}" if block.startswith("REFUSED") else f"[plan_engine] Suggested Commit: {block}")
        return
    print(f"{HEADER}\n{commit_lines(root, block, slug)}")


_MAX_OBS_HINTS = 5


def extract_obs_ids(*texts: str | None) -> tuple[str, ...]:
    """Return sorted unique uppercase ``OBS-NNN`` identifiers mentioned across *texts*."""
    from plan_observations import OBS_ID_RE
    return tuple(sorted({m.upper() for t in texts if t for m in OBS_ID_RE.findall(t)}))


def format_obs_resolve_hints(
    obs_ids: tuple[str, ...] | list[str], slug: str, target_idx: int, command: str = "diagnose.py",
) -> list[str]:
    """Build copy-pasteable ``observations resolve OBS-NNN`` reminder lines for cited IDs."""
    if not obs_ids:
        return []
    lines = [f"[plan_engine] OBS resolve reminder ({', '.join(obs_ids)}):"]
    for obs_id in obs_ids[:_MAX_OBS_HINTS]:
        lines.append(f'  {command} observations resolve {obs_id} --resolution "<summary>" --plan {slug} --milestone M{target_idx}')
    if (extra := len(obs_ids) - _MAX_OBS_HINTS) > 0:
        lines.append(f"  ... and {extra} more (run `{command} observations list`).")
    return lines


def print_obs_resolve_hints(
    obs_ids: tuple[str, ...] | list[str], slug: str, target_idx: int, command: str = "diagnose.py",
) -> None:
    """Print copy-pasteable resolve reminders when milestone text or note cites ``OBS-NNN``."""
    for line in format_obs_resolve_hints(obs_ids, slug, target_idx, command):
        print(line)
