#!/usr/bin/env python3
"""The commit block that ``plan_engine advance`` and ``init`` print last (moved out of plan_cli_helpers for budget).

Same agent layout as ``diagnose.py commit-hint``: the message, a ``files:`` line, and the ``commit:`` line to run once
the user said yes in chat. The message is saved under its id, so ``commit-hint --commit <id>`` commits exactly this text.
No shell heredoc: nothing in the block is meant to be pasted into a shell.
"""

from pathlib import Path

from plan_commit_hint import is_message, store_commit

HEADER = "[plan_engine] Suggested Commit (show the message and the files: line, ask the user to commit them, run the commit: line only on yes):"
REFRESH = "# After the retrospective or any other edit, run commit-hint: it keeps this message and prints a fresh id."
NO_TOOL = "# No commit id (not a git repository, nothing changed, or system-diagnostics is missing); commit with the message above."


def commit_lines(root: Path | None, message: str, slug: str) -> str:
    """The message, then ``files:`` and ``commit:`` (or a note when the tool or the changes are missing)."""
    record = store_commit(root, message, slug) if root else None
    if record is None:
        return f"{message}\n\n{NO_TOOL}"
    import commit_audience  # importable once store_commit found system-diagnostics
    return f"{commit_audience.render_agent(message, record['changes'], record['id'])}\n{REFRESH}"


def print_commit_block(block: str, root: Path | None = None, slug: str = "plan") -> None:
    """The commit block, or the note or refusal (``REFUSED ...``, ``(Already committed ...)``) that replaced it."""
    if not is_message(block):
        print(f"[plan_engine] Suggested Commit {block}" if block.startswith("REFUSED") else f"[plan_engine] Suggested Commit: {block}")
        return
    print(f"{HEADER}\n{commit_lines(root, block, slug)}")
