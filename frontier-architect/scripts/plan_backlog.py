#!/usr/bin/env python3
"""``plan_engine.py init --backlog``: turn a backlog file into a plan with one milestone per item.

Each top-level ``- [ ]`` item moves, with its nested lines, into its own ``## Milestone N`` (one milestone = one
commit = one ``advance``). All other text stays above the milestones in its original order: a bullet left between
two milestones would be read as a task of the first one.
"""

from pathlib import Path
import argparse
import re

from plan_milestone_verify import _line_commands
from plan_parser import BULLET_TASK_REGEX, parse_plan_markdown, _is_valid_verifier

_ITEM_RE = re.compile(r"^[-*] \[([ xX])\]\s+(\S.*)$")
_HEADING_RE = re.compile(r"^#{2,6}\s+(.+?)\s*$")
_NEW_BLOCK_RE = re.compile(r"^(?:#|[-*+] |\d+[.)] |\||>|---|\*\*\*)")
_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
_BOLD_PATH_ITEM = r"\*\*[^*]+(?:[\\/][^*]*|\.[A-Za-z0-9]{1,8})\*\*"
_LEADING_PATHS_RE = re.compile(rf"^{_BOLD_PATH_ITEM}(?:\s*(?:,|and|&)\s*{_BOLD_PATH_ITEM})*\s*:\s*")
_TITLE_CHARS = 72
_MIN_TITLE_CHARS = 24  # a shorter clause ("OBS-1:", "say that after advance,") does not say what the item does
_CLAUSE_END_RE = re.compile(r"[,;:](?=\s)|\s+(?=\()")
_AND_RE = re.compile(r"\s+(?=and\s)")  # used only without a clause end: "and" may also join two nouns of one clause


def add_backlog_args(p_init: argparse.ArgumentParser) -> None:
    """Register ``--backlog`` and ``--verify`` on the ``init`` subparser."""
    p_init.add_argument("--backlog", action="store_true", help="Turn each top-level '- [ ]' item of a 0-milestone backlog file into its own milestone")
    p_init.add_argument("--verify", "--verify-cmd", "--cmd", "--test-cmd", dest="verify", default=None, help="Verifier command for --backlog (e.g. 'pytest tests/'; bare python/python3 is refused)")


def init_backlog(args: argparse.Namespace, target: Path, root: Path) -> bool:
    """Run the ``--backlog`` wrap when requested; print any error and return ``False`` on failure."""
    if not getattr(args, "backlog", False):
        return True
    args.shortened_titles = []
    err = wrap_backlog(target, root, args.verify, args.shortened_titles)
    if err:
        print(err)
    return err is None


def print_shortened(args: argparse.Namespace) -> None:
    """List the titles ``--backlog`` shortened: each one becomes the subject of that milestone's commit."""
    if titles := getattr(args, "shortened_titles", None):
        print("[plan_engine] Shortened titles (each becomes a commit subject; edit the heading in the plan to change one):")
        print("\n".join(f"  {title}" for title in titles))


def _continues_item(line: str, previous: str) -> bool:
    """True for blank and indented lines, and for a wrapped line directly under the item's text."""
    if not line.strip() or line[0] in " \t":
        return True
    return bool(previous.strip()) and not _NEW_BLOCK_RE.match(line) and not _FENCE_RE.match(line)


def _split_items(lines: list[str]) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """``(prose lines, [(section heading, item lines)])``; checkboxes inside a code fence are prose."""
    prose: list[str] = []
    items: list[tuple[str, list[str]]] = []
    section, block, in_fence = "", None, False
    for line in lines:
        if in_fence:
            (prose if block is None else block).append(line)
        elif _ITEM_RE.match(line):
            block = [line]
            items.append((section, block))
        elif block is not None and _continues_item(line, block[-1]):
            block.append(line)
        else:
            block = None
            prose.append(line)
            if m := _HEADING_RE.match(line):
                section = m.group(1)
        if _FENCE_RE.match(line):
            in_fence = not in_fence
    return prose, items


def _summary(block: list[str]) -> str:
    """The item's first sentence without bold or folders, at full length; backticks stay for ``_shorten``."""
    first = _ITEM_RE.match(block[0])
    text = first.group(2) if first else ""
    stripped = _LEADING_PATHS_RE.sub("", text, count=1)
    if stripped != text and stripped.strip():
        text = stripped
    elif m := re.match(r"^\*\*([^*]+)\*\*(.*)$", text):
        text = re.sub(r"[\w.-]+/(?=[\w.])", "", m.group(1)) + m.group(2)
    return re.split(r"(?<=[.!?])\s+(?=`?[A-Z])", text.replace("**", "").strip(), maxsplit=1)[0].rstrip(".")


def _shorten(summary: str) -> tuple[str, bool]:
    """``(title, was cut)``: cut at the last clause boundary that fits, else at a word with an ellipsis.

    Punctuation inside a code span or parentheses is not a boundary.
    """
    spans = summary.split("`")
    text = "".join(spans)
    if len(text) <= _TITLE_CHARS:
        return text, False
    masked = "".join(re.sub(r"[^\w]", "_", span) if i % 2 else span for i, span in enumerate(spans))
    for pattern in (_CLAUSE_END_RE, _AND_RE):
        starts = [m.start() for m in pattern.finditer(masked, _MIN_TITLE_CHARS) if m.start() <= _TITLE_CHARS]
        if fits := [s for s in starts if masked.count("(", 0, s) <= masked.count(")", 0, s)]:
            return text[:fits[-1]], True
    return text[:_TITLE_CHARS].rsplit(" ", 1)[0].rstrip(" ,;:") + "…", True


def _render_milestone(index: int, section: str, block: list[str], verifier: str) -> str:
    """One milestone: heading, optional section name, the item as written, and its verifier."""
    item = _ITEM_RE.match(block[0])
    if item and item.group(1) != " ":  # an open sub-bullet would reopen a finished item
        block = [block[0], *(BULLET_TASK_REGEX.sub(r"\g<1>[x] \g<2>", line) for line in block[1:])]
    body = "\n".join(block).rstrip()
    parts = [f"## Milestone {index}: {_shorten(_summary(block))[0]}", f"Section: {section}" if section else "", body]
    if not _line_commands(body):
        parts.append(f"Verifier: `{verifier}`")
    return "\n\n".join(p for p in parts if p)


def wrap_backlog(target: Path, root: Path, verifier: str | None, shortened: list[str] | None = None) -> str | None:
    """Give every backlog item in ``target`` its own milestone. Returns an error string, or ``None`` on success/no-op.

    ``shortened`` receives ``Milestone N: <title>`` for each item whose title had to be cut.
    """
    text = target.read_text(encoding="utf-8")
    if parse_plan_markdown(text)["milestones"]:
        return None
    if not verifier or not _is_valid_verifier(verifier):
        return "[plan_engine] --backlog needs --verify '<runnable command>' (e.g. 'pytest tests/')."
    prose, items = _split_items(text.splitlines())
    if not items:
        return (f"[plan_engine] --backlog found no top-level '- [ ]' item in {target.name}, so there is nothing to turn into "
                "milestones. Write one '- [ ] **<file>**: <action>' line per item and run init again.")
    named = len({section for section, _ in items}) > 1  # one section for all items says nothing
    blocks = [_render_milestone(i, section if named else "", block, verifier.strip()) for i, (section, block) in enumerate(items, 1)]
    target.write_text("\n\n".join(["\n".join(prose).rstrip(), *blocks]).lstrip("\n") + "\n", encoding="utf-8", newline="\n")
    if shortened is not None:
        titles = [_shorten(_summary(block)) for _, block in items]
        shortened.extend(f"Milestone {i}: {title}" for i, (title, cut) in enumerate(titles, 1) if cut)
    return None
