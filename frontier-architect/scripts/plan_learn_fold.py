#!/usr/bin/env python3
"""Fold ``.TODO/learning_proposal*.md`` into the persistent learn ledger, then archive them.

``digest --backfill`` calls :func:`fold_learning_proposals`. Each proposal becomes one entry in
``.frontier/learn_folded.md`` (keyed by file stem, so a second run adds nothing) and the file moves
to ``.TODO/archive/``. ``write_workspace_scaffold`` appends the ledger to ``.frontier/LEARN_QUEUE.md``.
"""

import re
from pathlib import Path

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
    return folded


def folded_queue_lines(root: Path, limit: int = 12) -> list[str]:
    """Compact queue section: one line per folded proposal, capped."""
    ledger = _folded_path(root)
    if not ledger.is_file():
        return []
    titles = [ln[4:] for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.startswith("### ")]
    out = ["", "## Folded Learning Proposals"] + [f"- {t}" for t in titles[:limit]]
    return out + ([f"- ... (+{len(titles) - limit} more; see .frontier/{FOLDED_NAME})"] if len(titles) > limit else [])
