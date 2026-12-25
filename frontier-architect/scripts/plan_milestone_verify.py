#!/usr/bin/env python3
"""Which command verifies a milestone, what happened when it ran, and what a commit may claim about it.

A milestone owns its ``Verifier:`` line, else the test commands in its own code blocks. Otherwise the plan-wide
commands apply: those outside every milestone, or in a code block that closes the plan (after the last milestone).
A command that belongs to another milestone or another plan is never borrowed.
Results are kept in ``.frontier/plans/<slug>/verify.json`` (local), keyed by milestone.
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import re

from plan_parser import M_REGEX, _extract_verifiers, _is_section_boundary
from plan_state import get_frontier_dir, ledger_lock, load_json, save_json

_VERIFIER_LINE = re.compile(r"^\s*(?:[-*]\s+)?\**(?:Verifier|Verify|Verification)\**:\**\s*(.+)$", re.IGNORECASE)
_FENCE = re.compile(r"^```[^\r\n]*\n.*?^```", re.MULTILINE | re.DOTALL)


def _split_sections(content: str) -> tuple[dict[int, str], str]:
    """``({milestone index: text}, text outside every milestone)``."""
    sections: dict[int, list[str]] = {}
    outside: list[str] = []
    current, level = outside, 3
    for line in content.splitlines():
        if m := M_REGEX.match(line):
            current, level = sections.setdefault(int(m.group(2)), []), len(m.group(1))
        elif current is not outside and _is_section_boundary(line, level):
            current = outside
        current.append(line)
    return {i: "\n".join(lines) for i, lines in sections.items()}, "\n".join(outside)


def _line_commands(section: str) -> list[str]:
    """Commands on the section's ``Verifier:`` line, trusted as written."""
    for line in section.splitlines():
        if m := _VERIFIER_LINE.match(line):
            found = [c.strip() for c in re.findall(r"`([^`]+)`", m.group(1))]
            found = [c for c in found if " " in c and not re.search(r"<[^>]+>|plan_engine\.py\S*\s+verify\b", c)]
            if found:
                return found
    return []


def _own_commands(section: str) -> list[str]:
    return _line_commands(section) or _extract_verifiers("\n".join(_FENCE.findall(section)))


def milestone_command(content: str, index: int) -> str:
    """The command that verifies milestone ``index``, or '' when the plan names none for it."""
    sections, shared = _split_sections(content)
    if own := _own_commands(sections.get(index, "")):
        return "; ".join(own)
    last = max(sections, default=0)
    free = [text for i, text in sections.items() if not _own_commands(text) or (i == last and not _line_commands(text))]
    shared = "\n".join([shared, *free])
    return next(iter(_extract_verifiers(shared)), "")


def _store(root: Path, slug: str) -> Path:
    return get_frontier_dir(root) / "plans" / slug / "verify.json"


def record_result(root: Path, slug: str, index: int, command: str, exit_code: int, flaky: list[str] | None = None) -> None:
    """Keep the last result per milestone, so a later failure replaces an earlier pass.

    ``flaky``: test files that failed, then passed when they ran again alone.
    """
    path = _store(root, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_lock(path):
        data = load_json(path, {})
        data[str(index)] = {"command": command, "exit_code": exit_code, "flaky": flaky or [],
                            "timestamp": datetime.now(timezone.utc).isoformat()}
        save_json(path, data)


def last_result(root: Path, slug: str, index: int) -> dict[str, Any]:
    return load_json(_store(root, slug), {}).get(str(index)) or {}


def resolve_command(root: Path, slug: str, content: str, index: int) -> str:
    """The plan's command for the milestone, else the one last run for this same milestone, else ''."""
    return milestone_command(content, index) or str(last_result(root, slug, index).get("command") or "")


def verification_text(result: dict[str, Any]) -> str:
    """Commit text for a recorded result. Nothing is claimed without a record, and a flaky pass names its files."""
    if not result:
        return "not run"
    command = " ".join(str(result.get("command") or "").split())
    code = result.get("exit_code")
    if code != 0:
        return f"FAILED (exit {code}): {command}"
    flaky = ", ".join(result.get("flaky") or [])
    return f"{command} (exit 0, flaky: {flaky})" if flaky else f"{command} (exit 0)"


def failed_verify_refusal(root: Path, slug: str, index: int) -> str:
    """Why `advance` must not complete the milestone: its last recorded verify failed. '' when it passed or never ran."""
    result = last_result(root, slug, index)
    if not result or result.get("exit_code") == 0:
        return ""
    return (f"[plan_engine] Refused: the last `verify` of Milestone {index} FAILED (exit {result.get('exit_code')}); nothing was changed. "
            f"Fix it, then run:\n  {launcher(root)} {_script(root, 'plan_engine.py')} verify {slug} --milestone {index}")


def warn_unverified(result: dict[str, Any], slug: str, index: int) -> None:
    if result.get("exit_code") != 0:
        print(f"[plan_engine] WARNING: no passing `verify` is recorded for Milestone {index}; the commit text says so. "
              f"Run `plan_engine.py verify {slug} --milestone {index}`, then `advance` again.")


def _script(root: Path, name: str) -> str:
    """Path of a script, named from this folder, as typed from ``root``: relative when inside it, quoted when it has spaces."""
    path = (Path(__file__).resolve().parent / name).resolve()
    text = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()
    return f'"{text}"' if " " in text else text


def launcher(root: Path) -> str:
    return f"sh {_script(root, 'py.sh')}"


def diagnose_command(root: Path) -> str:
    """How to run `diagnose.py` from ``root``: the sibling skill's script, or its bare name when that skill is not installed."""
    script = "../../system-diagnostics/scripts/diagnose.py"
    found = (Path(__file__).resolve().parent / script).is_file()
    return f"{launcher(root)} {_script(root, script)}" if found else "diagnose.py"


def print_ready_commands(root: Path, slug: str, index: int) -> None:
    """Complete commands for this milestone, so nobody has to look up flags with ``--help``."""
    engine = f"{launcher(root)} {_script(root, 'plan_engine.py')}"
    print("\nReady-to-Run Commands (in this order; PowerShell: `& \"...py.cmd\"`):")
    print(f"  {engine} verify {slug}")
    print(f'  {engine} advance {slug} --milestone {index} --note "<why, one sentence>"')
    print(f'  {engine} retrospective {slug} --milestone {index} --grade <A-F> --tri "<tool>=<1-5>" --hypotheses <n> '
          '--went-well "<text>" --went-wrong "<text|none>" --better "<text|none>" [--tool-gap "<text>"] [--learn "<text>"]')
