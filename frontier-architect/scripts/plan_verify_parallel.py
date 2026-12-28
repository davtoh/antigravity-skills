"""Run a wide `unittest discover` verifier in parallel parts: the same tests, one process per file.

Applies only in a workspace that ships `system-diagnostics/scripts/mini_ci_parallel.py`; the suites of any other project
may not be safe to run side by side. A command that cannot be split completely comes back unchanged.
"""

from pathlib import Path
from typing import Any
import re
import shlex
import sys

_RUNNER = Path("system-diagnostics") / "scripts" / "mini_ci_parallel.py"
_DISCOVER = ["-m", "unittest", "discover"]
_QUIET = ("-v", "-q", "--verbose", "--quiet")  # the parts print only failures and one total
_FLAKY_LINE = re.compile(r"^  FLAKY (.+?): failed, then passed alone\.", re.MULTILINE)  # printed by the runner


def flaky_files(*outputs: str) -> list[str]:
    """Test files the parallel runner reported as flaky in any of ``outputs``, each named once."""
    return list(dict.fromkeys(name for text in outputs for name in _FLAKY_LINE.findall(text)))


def _load_runner(root: Path) -> Any | None:
    """The parallel runner beside this skill, or None when it or the workspace's own copy is missing."""
    folder = Path(__file__).resolve().parents[2] / _RUNNER.parent
    if not (root / _RUNNER).is_file() or not (folder / _RUNNER.name).is_file():
        return None
    if str(folder) not in sys.path:
        sys.path.append(str(folder))
    import mini_ci_parallel
    return mini_ci_parallel


def _split_chain(command: str) -> list[list[str]]:
    """Words of each command joined by ``;`` or ``&&``; [] for any other shell syntax."""
    if any(ch in command for ch in "$`\\\n"):
        return []
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    chain: list[list[str]] = [[]]
    try:
        for word in lexer:
            if word in (";", "&&"):
                chain.append([])
            elif set(word) <= set("();<>|&"):
                return []
            else:
                chain[-1].append(word)
    except ValueError:  # an open quote
        return []
    return chain


def _discover_step(words: list[str]) -> tuple[list[str], str, str] | None:
    """``(interpreter words, folder, pattern)`` of a plain `... -m unittest discover -s DIR -p PATTERN`."""
    at = words.index("-m") if "-m" in words else 0
    if not at or words[at:at + 3] != _DISCOVER:
        return None
    options = [w for w in words[at + 3:] if w not in _QUIET]
    if len(options) != 4 or {options[0], options[2]} != {"-s", "-p"}:
        return None
    given = {options[0]: options[1], options[2]: options[3]}
    return words[:at], given["-s"].rstrip("/"), given["-p"]


def parallel_command(command: str, root: Path) -> str:
    """The command that runs the same tests in parallel parts, or ``command`` itself when it must run as written."""
    if "discover" not in command or not (runner := _load_runner(root)):
        return command
    steps = [_discover_step(words) for words in _split_chain(command) if words]
    found = [step for step in steps if step]
    if not found or len(found) != len(steps) or any(step[0] != found[0][0] for step in found):
        return command
    parts = [runner.expand(["python", *_DISCOVER, "-s", folder, "-p", pattern], root) for _, folder, pattern in found]
    if not all(parts) or sum(map(len, parts)) < 2:
        return command
    launch = " ".join(f'"{word}"' if " " in word else word for word in found[0][0])
    print(f"[plan_engine] {sum(map(len, parts))} test files: running them in parallel parts.", flush=True)
    return " ".join([launch, _RUNNER.as_posix(), "--root .", *(f'"{folder}/{pattern}"' for _, folder, pattern in found)])
