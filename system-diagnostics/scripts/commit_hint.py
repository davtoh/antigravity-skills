#!/usr/bin/env python3
"""``diagnose.py commit-hint``: deterministic ``Suggested Commit`` for edits made outside ``plan_engine advance``.

Reads ``git status`` (never commits, never stages) and prints the AGENTS.md section 5 block with an inferred
``type(scope)``. Use it as the last step after retrospective follow-ups or any unregistered work.
"""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

_IGNORED = (".diagnostics/", ".frontier/", ".refactor/", "__pycache__/")


def parse_porcelain_z(raw: str) -> list[tuple[str, str]]:
    """Parse ``git status --porcelain=v1 -z`` into ``(status, path)`` pairs (rename keeps the new path)."""
    parts, out, i = raw.split("\0"), [], 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if status[0] in "RC":
            i += 1  # skip the original path that follows a rename/copy
        if not any(tok in f"{path}/" or path.startswith(tok) for tok in _IGNORED):
            out.append((status, path))
    return out


def infer_type_scope(changes: list[tuple[str, str]]) -> tuple[str, str]:
    paths = [p for _, p in changes]
    if all("/tests/" in f"/{p}" or Path(p).name.startswith("test_") for p in paths):
        ctype = "test"
    elif all(p.endswith(".md") for p in paths):
        ctype = "docs"
    else:
        added = any(s.strip() in ("??", "A") and not p.endswith(".md") and "/tests/" not in f"/{p}" for s, p in changes)
        ctype = "feat" if added else "fix"
    tops = Counter(p.split("/")[0] if "/" in p else "repo" for p in paths)
    return ctype, tops.most_common(1)[0][0].lstrip(".")


def build_hint(changes: list[tuple[str, str]], plan: str | None = None, title: str | None = None, verify: str | None = None) -> str:
    ctype, scope = infer_type_scope(changes)
    plan_files = [p for _, p in changes if p.startswith(".TODO/") and p.endswith(".md")]
    plan_ref = plan or (plan_files[0] if plan_files else "n/a")
    lines = [f"{ctype}({scope}): [{Path(plan_ref).stem if plan_ref != 'n/a' else 'unregistered work'}] {title or '<imperative description>'}", ""]
    lines += [f"- {p} ({s.strip() or 'M'})" for s, p in changes[:12]]
    if len(changes) > 12:
        lines.append(f"- ... and {len(changes) - 12} more file(s)")
    lines += ["", f"Plan: {plan_ref}", "Milestone Status: <Slice X of Y / Status>",
              f"Verification: {verify or '<exact command run>'}"]
    return "\n".join(lines)


def _git_status(root: Path) -> list[tuple[str, str]] | None:
    try:
        res = subprocess.run(["git", "status", "--porcelain=v1", "-z", "-uall"], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False)
    except OSError:
        return None
    return parse_porcelain_z(res.stdout) if res.returncode == 0 else None


def register_parser(sub: Any) -> None:
    p = sub.add_parser("commit-hint", help="Print a structured Suggested Commit for the current dirty tree (never commits)")
    p.add_argument("--root", "--path", default=".", help="Repository root (default: .)")
    p.add_argument("--plan", default=None, help="Plan/proposal path to reference (default: first changed .TODO/*.md)")
    p.add_argument("--title", default=None, help="Imperative description to fill in")
    p.add_argument("--verify", default=None, help="Verification command(s) you actually ran")
    p.add_argument("--json", action="store_true", help="Output JSON")


def cmd_commit_hint(args: argparse.Namespace) -> int:
    changes = _git_status(Path(args.root).resolve())
    if changes is None:
        print("[commit-hint] Not a git repository (or git unavailable).")
        return 2
    if not changes:
        print("[commit-hint] Working tree clean; nothing to commit.")
        return 1
    hint = build_hint(changes, args.plan, args.title, args.verify)
    if args.json:
        print(json.dumps({"files": [p for _, p in changes], "suggested_commit": hint}, indent=2))
    else:
        print("=== Suggested Commit ===\n" + hint + "\n(Adjust type/title; never commit without consent.)")
    return 0
