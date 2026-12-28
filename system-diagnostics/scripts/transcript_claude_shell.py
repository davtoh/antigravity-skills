#!/usr/bin/env python3
"""Tracked files that a session's shell commands edited: redirects, ``tee``, ``sed -i``, ``perl -i`` and small scripts.

Read from the command text only, so the list is a floor: a script that builds its paths, or that was written with the
Write tool, is not seen. A script counts for every tracked file it names when it writes at all. Information, not a failure.
"""

from functools import lru_cache
from pathlib import Path
import re
import shlex
from typing import Any

try:
    from regress_refs import git
except ImportError:
    from .regress_refs import git  # type: ignore[no-redef]

_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(?P<end>\w+)\1")
_INTERPRETER_RE = re.compile(r"(?:^|[\s/;|&(])(?:python[\d.]*|py\.sh|py\.cmd|node|ruby|perl)(?=\s|$)")
_SCRIPT_FILE_RE = re.compile(r">\s*[\"']?(?P<path>[^\s\"'<>|;&]+\.(?:py|js|mjs|rb|pl))\b")
_WRITES_RE = re.compile(r"\.write_(?:text|bytes)\(|\bwriteFile(?:Sync)?\(|\bopen\([^)\n]*,\s*(?:mode\s*=\s*)?[\"'][wa]")
_LITERAL_RE = re.compile(r"'([^'\n]+)'|\"([^\"\n]+)\"")
_IN_PLACE_RE = re.compile(r"-[A-Za-z]*i|--in-place")
_PUNCTUATION = "();<>|&\n"


def _split_heredocs(command: str) -> tuple[str, list[tuple[str, str]]]:
    """The command without heredoc bodies, and ``(line that opened it, body)`` for each one."""
    shell: list[str] = []
    bodies: list[tuple[str, str]] = []
    lines = iter(command.splitlines())
    for line in lines:
        shell.append(_HEREDOC_RE.sub("", line))
        for match in _HEREDOC_RE.finditer(line):
            body: list[str] = []
            for inner in lines:
                if inner.strip() == match["end"]:
                    break
                body.append(inner)
            bodies.append((line, "\n".join(body)))
    return "\n".join(shell), bodies


def _tokens(shell: str) -> list[str]:
    lexer = shlex.shlex(shell.replace("\\\n", " "), posix=True, punctuation_chars=_PUNCTUATION)
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    try:
        return list(lexer)
    except ValueError:  # an open quote: nothing certain to say
        return []


def _shell_targets(shell: str) -> list[str]:
    """Words a redirect, ``tee``, ``sed -i`` or ``perl -i`` may write to (the caller keeps the tracked files)."""
    out: list[str] = []
    segment: list[str] = []
    after_redirect = False
    for token in [*_tokens(shell), ";"]:
        if token and set(token) <= set(_PUNCTUATION):  # `sed -i ''` holds an empty word
            after_redirect = token.lstrip("();|&\n") in (">", ">>", ">|")
            if after_redirect or token.startswith((">", "<")):
                continue
            tool = next((Path(w).name for w in segment if Path(w).name in ("tee", "sed", "perl")), "")
            if tool == "tee" or (tool and any(_IN_PLACE_RE.match(w) for w in segment)):
                out += segment
            segment = []
        elif after_redirect:
            out.append(token)
            after_redirect = False
        else:
            segment.append(token)
    return out


def _script_names(shell: str, bodies: list[tuple[str, str]]) -> list[str]:
    """String literals of the scripts this command runs, for scripts that write files."""
    words = _tokens(shell)
    scripts = [b for a, b in zip(words, words[1:]) if a in ("-c", "-e")] if _INTERPRETER_RE.search(shell) else []
    for opener, body in bodies:
        saved = _SCRIPT_FILE_RE.search(opener)
        if shell.count(saved["path"]) > 1 if saved else _INTERPRETER_RE.search(opener.split("<<", 1)[0]):
            scripts.append(body)
    return [a or b for s in scripts if _WRITES_RE.search(s) for a, b in _LITERAL_RE.findall(s)]


def _tracked_name(word: str, tracked: set[str], root: str) -> str | None:
    """The tracked file a word names: from the root, absolute, or by a path ending that only one file has (after ``cd``)."""
    name = word.replace("\\", "/").removeprefix(root.rstrip("/") + "/").removeprefix("./")
    if name in tracked:
        return name
    if "/" not in name or name.startswith("/"):
        return None
    hits = [t for t in tracked if t.endswith("/" + name)]
    return hits[0] if len(hits) == 1 else None


def shell_edits(command: str, tracked: set[str], root: str) -> list[str]:
    """Tracked files (relative to ``root``) that ``command`` edits, in order."""
    shell, bodies = _split_heredocs(command)
    words = [*_shell_targets(shell), *_script_names(shell, bodies)]
    return list(dict.fromkeys(name for w in words if (name := _tracked_name(w, tracked, root))))


@lru_cache(maxsize=8)
def _repository(workspace: Path) -> tuple[str, frozenset[str]]:
    code, top = git(workspace, "rev-parse", "--show-toplevel")
    if code != 0 or not top.strip():
        return "", frozenset()
    code, out = git(Path(top.strip()), "ls-files", "-z")
    return top.strip(), frozenset(n for n in out.split("\0") if n) if code == 0 else frozenset()


def _folder_key(path: str) -> str:
    return re.sub(r"[^a-z0-9]", "-", path.lower())


def session_shell_edits(main: list[dict[str, Any]], workspace: Path, log_folder: str) -> list[str]:
    """Tracked files the session's successful shell commands edited; empty when it ran in another folder than ``workspace``."""
    ok = {s["call_id"] for s in main if s["kind"] == "tool_result" and not s["fail"]}
    commands = [s["args"]["command"] for s in main if s["kind"] == "tool_call" and s["tool"] == "run_command" and s["call_id"] in ok]
    if not commands:
        return []
    root, tracked = _repository(workspace.resolve())
    if not tracked or _folder_key(log_folder) not in (_folder_key(root), _folder_key(str(workspace.resolve()))):
        return []
    return list(dict.fromkeys(name for c in commands for name in shell_edits(c, set(tracked), root)))
