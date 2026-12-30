#!/usr/bin/env python3
"""Who reads ``commit-hint`` and how consent is given. The message is the same for everyone; only the layout differs.

Agent: the message, a ``files:`` line, and the ``commit:`` line it runs after the user says yes in chat.
Human at a terminal: the message, then ``Commit N files (M new) with this message? [y/e/N]``.
Neither layout contains a shell heredoc, so both work in POSIX shells and PowerShell alike.
"""

import os
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

import commit_apply

PROMPT = "Commit {n} files{new} with this message? [y/e/N] "
_AGENT_ENV_VARS = ("CLAUDECODE", "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID", "CURSOR_AGENT", "CODEX_CI")


def detect(args: Any) -> str:
    """``--for`` wins; else agent env vars or ``FRONTIER_AGENT=1`` mean agent; else a terminal stdout means human."""
    chosen = getattr(args, "for_audience", None)
    if chosen in ("human", "agent"):
        return chosen
    if any(os.getenv(k, "").strip().lower() not in ("", "0", "false") for k in _AGENT_ENV_VARS) or os.getenv("FRONTIER_AGENT", "").strip() == "1":
        return "agent"
    return "human" if sys.stdout.isatty() else "agent"


def can_prompt(args: Any) -> bool:
    """A person can answer: ``--yes`` was given, or stdin is a terminal."""
    return bool(getattr(args, "yes", False)) or sys.stdin.isatty()


def new_paths(changes: list[tuple[str, str]]) -> list[str]:
    return [p for s, p in changes if s == "??" or s[0] == "A"]


def files_line(changes: list[tuple[str, str]]) -> str:
    """``files: 7 (2 new: a.py, b.py)``; new files are named because git status alone does not show them as new."""
    new = new_paths(changes)
    return f"files: {len(changes)}" + (f" ({len(new)} new: {', '.join(new)})" if new else "")


def commit_line(commit_id: str) -> str:
    cli = "commit-hint" if shutil.which("commit-hint") else "diagnose.py commit-hint"
    return f"commit: {cli} --commit {commit_id}"


def render_agent(message: str, changes: list[tuple[str, str]], commit_id: str) -> str:
    return f"{message}\n\n{files_line(changes)}\n{commit_line(commit_id)}"


def render_human(message: str, changes: list[tuple[str, str]]) -> str:
    new = new_paths(changes)
    return f"{message}\n\n" + PROMPT.format(n=len(changes), new=f" ({len(new)} new)" if new else "")


def ask_human(root: Path, record: dict[str, Any], changes: list[tuple[str, str]], args: Any,
              read: Callable[[str], str] | None = None) -> int:
    """Show the message and the question; ``y`` commits, ``e`` opens the editor prefilled, anything else exits 0."""
    trailers, read = list(getattr(args, "trailer", None) or []), read or input
    if getattr(args, "yes", False):
        print(record["message"])
        answer = "y"
    else:
        try:
            answer = read(render_human(record["message"], changes)).strip().lower()
        except EOFError:
            answer = ""
    if answer not in ("y", "yes", "e", "edit"):
        print("[commit-hint] Not committed.")
        return 0
    return commit_apply.apply(root, record["message"], record["paths"], record["staged"], trailers, edit=answer[0] == "e")
