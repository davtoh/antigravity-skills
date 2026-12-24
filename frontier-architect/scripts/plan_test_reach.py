"""Test files, in any skill, that name a changed module and that the milestone's verifier did not run."""

from fnmatch import fnmatch
from pathlib import Path
import re
import shlex

MAX_LISTED = 10


def _test_sources(root: Path) -> dict[str, str]:
    files = (p for p in sorted(root.glob("*/tests/*.py")) if p.is_file())
    return {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in files}


def _names(text: str, module: str) -> bool:
    """True for an import of ``module``, its file name, or its name as a whole string; prose does not count."""
    name = re.escape(module)
    return bool(re.search(rf"^\s*(?:from|import)\b[^\n#]*\b{name}\b|\b{name}\.py\b|[\"']{name}[\"']", text, re.MULTILINE))


def _is_test(rel: str) -> bool:
    return Path(rel).name.startswith("test_")


def tests_naming(root: Path, changed: list[str]) -> list[str]:
    """Test files that name a changed module, directly or through a fixture module next to them."""
    modules = {Path(c).stem for c in changed if c.endswith(".py") and not _is_test(c)} - {"__init__"}
    sources = _test_sources(root) if modules else {}
    found = {rel for rel, text in sources.items() if any(_names(text, m) for m in modules)}
    pending = [rel for rel in found if not _is_test(rel)]
    while pending:
        fixture = Path(pending.pop())
        users = {rel for rel, text in sources.items() if Path(rel).parent == fixture.parent and rel not in found and _names(text, fixture.stem)}
        found |= users
        pending += [rel for rel in users if not _is_test(rel)]
    return sorted(rel for rel in found if _is_test(rel))


def _tokens(command: str) -> list[str]:
    try:
        return [t.replace("\\", "/").removeprefix("./") for t in shlex.split(command, posix=True)]
    except ValueError:
        return command.split()


def covered(command: str, test_file: str) -> bool:
    """True when ``command`` runs ``test_file``: a full `ci` run, a `discover -s DIR -p PATTERN`, or its path or folder."""
    path = Path(test_file)
    for part in re.split(r"&&|;", command):
        tokens = _tokens(part)
        if "ci" in tokens and "--checks" not in tokens and "--tests" not in tokens:
            return True
        if "discover" in tokens:
            options = dict(zip(tokens, tokens[1:]))
            folder, pattern = options.get("-s", ".").rstrip("/"), options.get("-p", "test*.py")
            if folder == path.parent.as_posix() and fnmatch(path.name, pattern):
                return True
        elif any(t.rstrip("/") in (test_file, path.parent.as_posix(), path.parts[0]) for t in tokens):
            return True
    return False


def print_uncovered(root: Path, changed: list[str], result: dict) -> None:
    """A note for `advance`, never a block. A verifier that did not pass covers nothing."""
    command = str(result.get("command") or "") if result.get("exit_code") == 0 else ""
    missing = [t for t in tests_naming(root, changed) if not covered(command, t)]
    if not missing:
        return
    print(f"[plan_engine] NOTE: {len(missing)} test file(s) name a changed module and were not run by this milestone's verifier:")
    for test in missing[:MAX_LISTED]:
        print(f"  {test}")
    if len(missing) > MAX_LISTED:
        print(f"  ... and {len(missing) - MAX_LISTED} more; `diagnose.py ci --root . --fast` runs them all")
