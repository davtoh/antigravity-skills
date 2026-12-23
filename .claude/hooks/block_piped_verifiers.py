#!/usr/bin/env python3
"""PreToolUse(Bash) hook enforcing AGENTS.md Rule 12 (no piped verifiers) and Rule 8 (no command kept in a variable).

The command is split into segments on newlines, ``;``, ``&&`` and ``||``
(quote-aware). A segment is denied when it runs a verifier (unittest, pytest,
diagnose.py ci/audit/tests, plan_engine.py verify) and ends in ``| head`` /
``| tail`` with no earlier explicit ``set -o pipefail``. Plain reads such as
``ls | head`` or ``git grep unittest | head`` stay allowed, and so do ``--help``
calls and a verifier named only inside a quoted argument.

With ``run_in_background``, a verifier followed by a final ``echo "exit $?"`` is denied: the task reports the echo's 0.

``P="sh x.py"; $P`` is denied too: zsh does not split an unquoted variable, so it looks for a program named
``sh x.py``. ``P=path; sh "$P"``, a variable used as an argument, and ``setopt shwordsplit`` stay allowed.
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
HELP = re.compile(r"(?<!\S)(?:--help|-h)(?!\S)")
QUOTED_ARG = re.compile(r"""\\.|\$'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|'[^']*'""", re.S)
RUNS_STRING = re.compile(r"(?:\s-\w*c|\beval)\s+$")  # bash -c "...", eval "..."
LONG_OPTION = re.compile(r"\s--[\w-]+(?:=|\s+)$")
SPACED_PATH = re.compile(r"[^\s/]*/.*(?:\.py|/pytest)$")  # "/my dir/diagnose.py"
ECHO_STATUS = re.compile(r"\s*(?:echo|printf)\b.*\$(?:\?|\{\?\})", re.S)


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


def _is_code(before: str, quoted: str) -> bool:
    """True when a quoted string is run or names the program, so it still counts; False when it is an argument's text."""
    body = quoted.lstrip("$")[1:-1]
    if quoted[0] == "\\" or RUNS_STRING.search(before) or (quoted[0] == '"' and ("$(" in body or "`" in body)):
        return True
    if LONG_OPTION.search(before):
        return False
    return not re.search(r"\s", body) or bool(SPACED_PATH.match(body))


def drop_quoted_data(seg: str) -> str:
    """The segment with quoted argument text (``--verify '...unittest...'``) replaced by ``_``."""
    return QUOTED_ARG.sub(lambda m: m[0] if _is_code(seg[: m.start()], m[0]) else "_", seg)


def runs_verifier(code: str) -> bool:
    """True when a pipe stage runs a verifier; ``--help`` calls and searches or prints that name one do not."""
    stages = code.split("|")
    return not NON_RUNNERS.match(stages[0]) and any(VERIFIER.search(s) and not HELP.search(s) for s in stages)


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
        seg = drop_quoted_data(seg)
        match = TRAILING_PIPE.search(seg)
        if pipefail or not match:
            continue
        if runs_verifier(seg[: match.start()]):
            return True
    return False


def hides_background_exit(command: str) -> bool:
    """True when the last command is ``echo "exit $?"`` after a verifier: the task then reports the echo's exit 0."""
    text = strip_heredoc_bodies(command)
    segs = [s for s in split_segments(text) if not re.match(r"\s*[})#]", s)]
    if len(segs) < 2 or not ECHO_STATUS.match(re.sub(r"'[^']*'", "", segs[-1])):
        return False
    if text[: text.rfind(segs[-1])].rstrip().endswith("&&"):  # a failed verifier skips the echo and keeps its code
        return False
    return any(runs_verifier(drop_quoted_data(s)) for s in segs[:-1])


ASSIGN = re.compile(r"""(\w+)=("(?:[^"\\]|\\.)*"|'[^']*'|[^\s"']*)(?=\s|$)""")
ASSIGN_ONLY = re.compile(rf"\s*(?:(?:export|local|readonly)\s+)?(?:{ASSIGN.pattern}\s*)+")
# A bare command name plus arguments, or a path followed by a flag. "/My App/bin" alone is one program, not a command line.
MULTI_WORD = re.compile(r"[\w.+-]+\s+\S|\S*/\S+\s+-\w")
QUOTED = re.compile(r"""\\.|"(?:[^"\\]|\\.)*"|'[^']*'""")
VAR_AS_COMMAND = re.compile(
    r"(?:^|[|({!]|\b(?:then|do|else|elif|if|while|until|time)\s)\s*(?:\w+=\S*\s+)*\$(?:(\w+)|\{(\w+)\})(?=[\s)]|$)")


def var_command(command: str) -> str:
    """Name of a variable that holds a multi-word command and is then run unquoted, else ''."""
    held: set[str] = set()
    for seg in split_segments(strip_heredoc_bodies(command)):
        if re.match(r"\s*setopt\s+(?:\S+\s+)*sh_?word_?split\b", seg, re.I):
            return ""
        if ASSIGN_ONLY.fullmatch(seg):
            for name, value in ASSIGN.findall(seg):
                (held.add if MULTI_WORD.match(value.strip("\"'")) else held.discard)(name)
            continue
        for match in VAR_AS_COMMAND.finditer(QUOTED.sub("_", seg)):
            if (name := match[1] or match[2]) in held:
                return name
    return ""


def main() -> int:
    try:
        tool_input = json.load(sys.stdin).get("tool_input") or {}
        command, background = tool_input.get("command", ""), tool_input.get("run_in_background") is True
    except (ValueError, AttributeError):
        return 0
    if violates(str(command)):
        print("Rule 12: do not end a test/audit/verify command with | head/| tail (it hides the exit code). "
              "Redirect to a file and read it, or use `set -o pipefail`.", file=sys.stderr)
        return 2
    if background and hides_background_exit(str(command)):
        print("Rule 12: the last command is the echo, so this background task reports exit 0 even when the check fails. "
              'Keep the code: <verifier> > out.txt 2>&1; rc=$?; echo "exit $rc"; exit $rc', file=sys.stderr)
        return 2
    if name := var_command(str(command)):
        print(f"Rule 8: zsh does not split ${name} into words, so this fails. Use a function instead: "
              f'{name.lower()}() {{ sh path/to/py.sh path/to/script.py "$@"; }}; {name.lower()} <args>', file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
