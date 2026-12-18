#!/usr/bin/env python3
"""Fold ``.TODO/learning_proposal*.md`` into the persistent learn ledger, then archive them.

``digest --backfill`` calls :func:`fold_learning_proposals`. Each proposal becomes one entry in
``.frontier/learn_folded.md`` (keyed by file stem, so a second run adds nothing) and the file moves
to ``.TODO/archive/``, with a warning when git ignores that copy. ``write_workspace_scaffold`` appends the ledger to ``.frontier/LEARN_QUEUE.md``.
"""

import re
import sys
from pathlib import Path

from plan_commit_resolve import _git

FOLDED_NAME = "learn_folded.md"
_ENTRY = re.compile(r"^### (\S+) ", re.MULTILINE)
_DECISION_HEAD = re.compile(r"^##\s+(Decisions|Proposed|Proposals)", re.IGNORECASE)


def _folded_path(root: Path) -> Path:
    return root / ".frontier" / FOLDED_NAME


def _summarize(text: str, stem: str) -> str:
    """One ledger entry: H1 title plus up to 5 numbered or bulleted decision lines."""
    lines = text.splitlines()
    title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("# ")), stem)
    picked: list[str] = []
    in_block = False
    for ln in lines:
        if ln.startswith("## "):
            in_block = bool(_DECISION_HEAD.match(ln))
        elif in_block and re.match(r"^\s*(\d+\.|[-*])\s+\S", ln):
            picked.append("- " + re.sub(r"^\s*(\d+\.|[-*])\s+", "", ln).strip())
    return "\n".join([f"### {stem} {title}"] + picked[:5]) + "\n"


def _warn_if_ignored(root: Path, archived: list[Path]) -> None:
    """Warn when git ignores an archived proposal: the move would then commit as a plain deletion."""
    rels = [p.relative_to(root).as_posix() for p in archived]
    code, out = _git(root, "check-ignore", "--", *rels)
    if code == 0 and out.strip():
        print(f"[plan_learn_fold] WARNING: git ignores {len(out.splitlines())} archived proposal(s) in .TODO/archive/; "
              "un-ignore `archive/*.md` in .TODO/.gitignore or they are lost to other clones.", file=sys.stderr)


def fold_learning_proposals(root: Path) -> list[str]:
    """Fold and archive every ``learning_proposal*.md`` under ``.TODO``; return stems newly folded."""
    todo = root / ".TODO"
    files = sorted(todo.glob("learning_proposal*.md")) if todo.is_dir() else []
    if not files:
        return []
    ledger = _folded_path(root)
    known = set(_ENTRY.findall(ledger.read_text(encoding="utf-8"))) if ledger.is_file() else set()
    new_entries: list[str] = []
    folded: list[str] = []
    for f in files:
        if f.stem not in known:
            new_entries.append(_summarize(f.read_text(encoding="utf-8", errors="replace"), f.stem))
            folded.append(f.stem)
    if new_entries:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        head = "" if ledger.is_file() else "# Folded Learning Proposals\n\n"
        with ledger.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(head + "\n".join(new_entries) + "\n")
    (todo / "archive").mkdir(exist_ok=True)
    for f in files:
        f.replace(todo / "archive" / f.name)
    _warn_if_ignored(root, [todo / "archive" / f.name for f in files])
    return folded


def folded_queue_lines(root: Path, limit: int = 12) -> list[str]:
    """Compact queue section: one line per folded proposal, capped."""
    ledger = _folded_path(root)
    if not ledger.is_file():
        return []
    titles = [ln[4:] for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.startswith("### ")]
    out = ["", "## Folded Learning Proposals"] + [f"- {t}" for t in titles[:limit]]
    return out + ([f"- ... (+{len(titles) - limit} more; see .frontier/{FOLDED_NAME})"] if len(titles) > limit else [])
