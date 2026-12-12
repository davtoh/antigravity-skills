#!/usr/bin/env python3
"""PreToolUse(Bash) hook enforcing AGENTS.md Rule 12 (no piped verifiers).

The command is split into segments on newlines, ``;``, ``&&`` and ``||``
(quote-aware). A segment is denied when it runs a verifier (unittest, pytest,
diagnose.py ci/audit/tests, plan_engine.py verify) and ends in ``| head`` /
``| tail`` with no earlier explicit ``set -o pipefail``. Plain reads such as
``ls | head`` or ``git grep unittest | head`` stay allowed.
"""
from __future__ import annotations

import json
import re
import sys

VERIFIER = re.compile(
    r"\bunittest\b|\bpytest\b|diagnose\.py[\"']?\s+(?:ci|audit|tests)\b"
    r"|plan_engine\.py[\"']?\s+verify\b"
)
TRAILING_PIPE = re.compile(r"\|\s*(?:head|tail)\b[^|]*$")
PIPEFAIL = re.compile(r"^\s*set\s+(?:-\S+\s+)*-\w*o\s+pipefail\b")
NO_PIPEFAIL = re.compile(r"^\s*set\s+(?:-\S+\s+)*\+\w*o\s+pipefail\b")
NON_RUNNERS = re.compile(r"\s*(?:git\s+grep|grep|egrep|rg|echo|printf|cat)\b")


def split_segments(command: str) -> list[str]:
    """Split on newline, ``;``, ``&&``, ``||`` outside quotes; single ``|`` is kept."""
    segs, buf, quote, ansi, i = [], [], "", False, 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ansi and ch == "\\":  # $'...' honours backslash escapes such as \'
                buf.append(command[i : i + 2])
                i += 2
                continue
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote, ansi = ch, ch == "'" and bool(buf) and buf[-1] == "$"
        elif ch in ";\n" or command.startswith(("&&", "||"), i):
            segs.append("".join(buf))
            buf = []
            i += 2 if ch in "&|" else 1
            continue
        buf.append(ch)
        i += 1
    segs.append("".join(buf))
    return [s for s in segs if s.strip()]


HEREDOC_START = re.compile(r"<<-?\s*(?:\\?([\w-]+)|\"([\w-]+)\"|'([\w-]+)')")


def _heredoc_tag(line: str) -> str:
    """Delimiter of a heredoc opened on this line (`<<` outside quotes), else ''."""
    quote, i = "", 0
    while i < len(line):
        ch = line[i]
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif line.startswith("<<<", i):
            i += 3
            continue
        elif line.startswith("<<", i):
            opener = HEREDOC_START.match(line, i)
            if opener:
                return next(g for g in opener.groups() if g)
        i += 1
    return ""


def strip_heredoc_bodies(command: str) -> str:
    """Drop heredoc body lines (data, not commands); keep the line that opens each one."""
    kept, tag = [], ""
    for line in command.split("\n"):
        if tag:
            if line.strip() == tag:
                tag = ""
            continue
        kept.append(line)
        tag = _heredoc_tag(line)
    return "\n".join(kept)


def violates(command: str) -> bool:
    """True when a segment pipes a verifier into head/tail without a prior pipefail."""
    pipefail = False
    for seg in split_segments(strip_heredoc_bodies(command)):
        if PIPEFAIL.search(seg):
            pipefail = True
            continue
        if NO_PIPEFAIL.search(seg):
            pipefail = False
            continue
        match = TRAILING_PIPE.search(seg)
        if pipefail or not match:
            continue
        first_stage = seg[: match.start()].split("|")[0]
        if VERIFIER.search(seg[: match.start()]) and not NON_RUNNERS.match(first_stage):
            return True
    return False


def main() -> int:
    try:
        command = (json.load(sys.stdin).get("tool_input") or {}).get("command", "")
    except (ValueError, AttributeError):
        return 0
    if violates(str(command)):
        print("Rule 12: do not end a test/audit/verify command with | head/| tail (it hides the exit code). "
              "Redirect to a file and read it, or use `set -o pipefail`.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
