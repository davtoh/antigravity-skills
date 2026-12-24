#!/usr/bin/env python3
"""Close a recorded tool gap with the commit that fixed it (``retrospective --close-gap "<text>" --commit <sha>``).

A closed gap stays in its retrospective as ``[fixed] <gap> (<sha>)``: the learn queue already hides that form and the
ledger export carries it to other machines. One gap is often recorded in a plan and in its parent, so every copy closes.
``advance`` names the open gaps that mention a changed file (``print_matching_gaps``); closing stays a decision.
"""

import argparse
from pathlib import Path
import re
import shlex
from typing import Any

from plan_commit_resolve import _git
from plan_ledger_marks import CLOSED_PREFIX, is_closed_gap
from plan_milestone_verify import _script, launcher
from plan_state import get_frontier_dir, ledger_lock, load_json, save_json

_QUOTE_CHARS, _MAX_LISTED = 60, 5
_ENTRY_POINTS = {"plan_engine.py", "diagnose.py"}  # most gaps name the command they ran, which says nothing about the module


def _rows(entries: Any) -> list[dict[str, Any]]:
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _retro_paths(root: Path) -> list[Path]:
    return sorted((get_frontier_dir(root) / "plans").glob("*/retrospectives.json"))


def _open_gaps(paths: list[Path]) -> list[str]:
    """Every open gap once, in ledger order."""
    return list(dict.fromkeys(str(g) for p in paths for e in _rows(load_json(p, [])) for g in e.get("tool_gaps") or [] if not is_closed_gap(g)))


def _matching_gaps(paths: list[Path], query: str) -> list[str]:
    """Open gaps that contain ``query`` (case ignored); an exact match wins over longer ones."""
    low = query.lower()
    hits = [g for g in _open_gaps(paths) if low in g.lower()]
    return [g for g in hits if g.lower() == low] or hits


def _mentions(gap: str, changed: str) -> bool:
    """True when the gap names the file: ``log_viewer.py``, ``log-viewer``, or ``plan_engine verify`` for ``plan_verify.py``.

    A one-word stem such as ``run`` counts only with its extension, because it is also an ordinary word.
    """
    name = Path(changed).name.lower().replace("-", "_")
    if name in _ENTRY_POINTS:
        return False
    stem = name.split(".")[0]
    names = [re.escape(name)] if "." in name else []
    if "_" in stem.strip("_"):
        names.append(re.escape(stem))
    if stem.startswith("plan_"):
        names.append(rf"plan_engine(?:\.py)?\s+{re.escape(stem[len('plan_'):])}")
    text = gap.lower().replace("-", "_")
    return any(re.search(rf"(?<!\w){n}(?!\w)", text) for n in names)


def _short_query(gap: str, open_gaps: list[str]) -> str:
    """The start of the gap when that is enough to find it alone, else all of it."""
    head = gap[:_QUOTE_CHARS].rsplit(" ", 1)[0] if len(gap) > _QUOTE_CHARS else gap
    return head if sum(head.lower() in g.lower() for g in open_gaps) == 1 else gap


def print_matching_gaps(root: Path, changed: list[str], sha: str | None) -> None:
    """In ``advance``: name open gaps that mention a file of this milestone, with the command that closes each. Closes nothing."""
    ref = "HEAD"  # the changes are not committed yet; HEAD is this milestone once they are
    if not changed and sha:
        code, out = _git(root, "show", "--name-only", "--format=", sha)
        changed, ref = out.splitlines() if code == 0 else [], sha
    open_gaps = _open_gaps(_retro_paths(root)) if changed else []
    hits = [g for g in open_gaps if any(_mentions(g, c) for c in changed)]
    if not hits:
        return
    print(f"[plan_engine] NOTE: {len(hits)} open tool gap(s) mention a changed file. If this milestone fixed one, close it after the commit:")
    for gap in hits[:_MAX_LISTED]:
        print(f"  - {gap}\n    {launcher(root)} {_script(root, 'plan_engine.py')} retrospective --close-gap {shlex.quote(_short_query(gap, open_gaps))} --commit {ref}")
    if len(hits) > _MAX_LISTED:
        print(f"  ... and {len(hits) - _MAX_LISTED} more in .frontier/LEARN_QUEUE.md")


def _replace_gap(path: Path, gap: str, closed: str, key: str | None = None) -> bool:
    """Rewrite the gap in one ledger file (``key`` names the list inside it); True when it changed."""
    with ledger_lock(path):
        data = load_json(path, {} if key else [])
        hits = [e for e in _rows(data.get(key) if key else data) if gap in (e.get("tool_gaps") or [])]
        for e in hits:
            e["tool_gaps"] = [closed if g == gap else g for g in e["tool_gaps"]]
        if hits:
            save_json(path, data)
    return bool(hits)


def _refresh(root: Path, slugs: list[str]) -> None:
    """Rewrite the scaffolds, the queue and the portable ledger of every plan that held the gap."""
    from plan_digest import build_workspace_digest, write_learning_scaffold, write_workspace_scaffold
    from plan_ledger_export import export_plan
    for slug in slugs:
        write_learning_scaffold(root, slug, backfill=False)
        export_plan(root, slug)
    write_workspace_scaffold(root, build_workspace_digest(root, backfill=False))


def close_gap(root: Path, args: argparse.Namespace) -> int:
    """CLI handler: 0 when one gap was closed, 1 when nothing was changed."""
    query, ref = str(args.close_gap).strip(), str(getattr(args, "commit", None) or "").strip()
    if not query or not ref or ref.startswith("-"):
        print("[plan_engine] Error: --close-gap needs text of the gap and --commit <sha> of the commit that fixed it.")
        return 1
    code, out = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    if code != 0 or not out.strip():
        print(f"[plan_engine] Error: no commit '{ref}' in this repository.")
        return 1
    paths = _retro_paths(root)
    gaps = _matching_gaps(paths, query)
    if len(gaps) != 1:
        print(f"[plan_engine] Error: {len(gaps)} open tool gaps match '{query}'; use more of the text:" if gaps else f"[plan_engine] Error: No open tool gap matches '{query}'.")
        for gap in gaps:
            print(f"  - {gap}")
        return 1
    closed = f"{CLOSED_PREFIX}{gaps[0]} ({out.strip()[:7]})"
    slugs = [p.parent.name for p in paths if _replace_gap(p, gaps[0], closed)]
    _replace_gap(get_frontier_dir(root) / "state.json", gaps[0], closed, key="retrospectives")
    _refresh(root, slugs)
    print(f"[plan_engine] Closed tool gap in {', '.join(slugs)}: {closed}")
    return 0
