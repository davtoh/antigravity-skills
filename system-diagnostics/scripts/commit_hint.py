#!/usr/bin/env python3
"""``diagnose.py commit-hint``: deterministic ``Suggested Commit`` for edits made outside ``plan_engine advance``.

Reads ``git status`` (never commits, never stages) and prints the AGENTS.md section 5 block with an inferred
``type(scope)``. Use it as the last step after retrospective follow-ups or any unregistered work.
"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from commit_hint_gate import regress_tag, tag_note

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


def _plan_title(root: Path, plan_ref: str) -> str:
    """Lower-cased ``# `` heading of the plan, '' when unreadable."""
    try:
        for ln in (root / plan_ref).read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("# "):
                return re.sub(r"\s+", " ", re.sub(r"[^\w\s./-]", " ", ln[2:])).strip().lower()
    except OSError:
        pass
    return ""


def infer_title(changes: list[tuple[str, str]], root: Path, plan_ref: str) -> str:
    """Zero-input subject: the plan title when one is touched, else ``update <file stems>``."""
    if plan_ref != "n/a" and (t := _plan_title(root, plan_ref)):
        return t
    stems = [Path(p).stem for _, p in changes if not p.endswith(".md") or len(changes) == 1]
    stems = list(dict.fromkeys(stems or [Path(p).stem for _, p in changes]))
    return "update " + ", ".join(stems[:3]) + (f" and {len(stems) - 3} more" if len(stems) > 3 else "")


def infer_verify(changes: list[tuple[str, str]], root: Path) -> str:
    """Suite command per touched skill dir that has ``tests/`` (a recommendation: it was not run)."""
    cmds = []
    for top in dict.fromkeys(p.split("/")[0] for _, p in changes if "/" in p):
        if (root / top / "tests").is_dir():
            cmds.append(f'python -m unittest discover -s {top}/tests -p "test_*.py"')
    return "; ".join(cmds) or "n/a (no tests directory touched)"


def build_message(changes: list[tuple[str, str]], plan: str | None = None, title: str | None = None,
                  verify: str | None = None, root: Path | None = None) -> str:
    """Commit message text only (AGENTS.md section 5). Every field is inferred when not supplied."""
    root = root or Path(".")
    ctype, scope = infer_type_scope(changes)
    plan_ref = _plan_ref(changes, plan)
    label = Path(plan_ref).stem if plan_ref != "n/a" else "unregistered work"
    lines = [f"{ctype}({scope}): [{label}] {title or infer_title(changes, root, plan_ref)}", ""]
    lines += [f"- {p} ({s.strip() or 'M'})" for s, p in changes[:12]]
    if len(changes) > 12:
        lines.append(f"- ... and {len(changes) - 12} more file(s)")
    status = "n/a (unregistered work)" if plan_ref == "n/a" else "see plan_engine.py status"
    trailers = [f"Plan: {plan_ref}", f"Milestone Status: {status}", f"Verification: {verify or infer_verify(changes, root)}"]
    if (pm := _plan_milestone(root, plan_ref)):
        trailers.append(f"Plan-Milestone: {pm}")
    return "\n".join(lines + [""] + trailers)


def _plan_milestone(root: Path, plan_ref: str) -> str:
    """``<slug>#<n>`` for the plan's active milestone from the local ledger, '' when unknown."""
    if plan_ref == "n/a":
        return ""
    try:
        st = json.loads((root / ".frontier" / "plans" / Path(plan_ref).stem / "state.json").read_text(encoding="utf-8"))
        return f"{st['slug']}#{int(st['active_milestone_index'])}"
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def build_hint(changes: list[tuple[str, str]], plan: str | None = None, title: str | None = None,
               verify: str | None = None, root: Path | None = None) -> str:
    """Paste-ready ``git commit -F -`` heredoc wrapping :func:`build_message` (no indentation, no prose inside)."""
    return "git commit -F - <<'EOF'\n" + build_message(changes, plan, title, verify, root) + "\nEOF"


def next_step(plan_ref: str) -> str:
    """Closing guidance so unregistered or plan-linked work never ends without a pointer."""
    if plan_ref and plan_ref != "n/a":
        slug = Path(plan_ref).stem
        return f"Next: if milestones remain, /frontier-architect continue {slug} (progress: plan_engine.py status {slug})."
    return ("Next: no plan covers this work. Optionally register one (plan_engine.py init .TODO/<slug>.md) "
            "or log a retro (/frontier-architect retrospective <session ids>).")


def _plan_ref(changes: list[tuple[str, str]], plan: str | None) -> str:
    return plan or next((p for _, p in changes if p.startswith(".TODO/") and p.endswith(".md")), "n/a")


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
    p.add_argument("--message-only", action="store_true", help="Print only the commit message text (no git command wrapper)")
    p.add_argument("--copy", action="store_true", help="Copy the output to the OS clipboard (like pr-desc)")
    p.add_argument("--no-regress", action="store_true", help="Skip the regress-audit gate tag")
    p.add_argument("--json", action="store_true", help="Output JSON")


def cmd_commit_hint(args: argparse.Namespace) -> int:
    changes = _git_status(Path(args.root).resolve())
    if changes is None:
        print("[commit-hint] Not a git repository (or git unavailable).")
        return 2
    if not changes:
        print("[commit-hint] Working tree clean; nothing to commit.")
        return 1
    root = Path(args.root).resolve()
    message = build_message(changes, args.plan, args.title, args.verify, root)
    hint = message if getattr(args, "message_only", False) else build_hint(changes, args.plan, args.title, args.verify, root)
    tag = None if getattr(args, "no_regress", False) else regress_tag(root)
    if args.json:
        print(json.dumps({"files": [p for _, p in changes], "message": message, "suggested_commit": hint, "regress_audit": tag}, indent=2))
    else:
        print(hint)
        if not args.verify:
            print("# Verification above is inferred, not run: run it, or pass --verify '<cmd>'.", file=sys.stderr)
        print("# " + next_step(_plan_ref(changes, args.plan)), file=sys.stderr)
        if tag:
            print(tag_note(tag), file=sys.stderr)
    if getattr(args, "copy", False):
        from pr_description import copy_to_clipboard
        ok = copy_to_clipboard(hint)
        print("[commit-hint] copied to clipboard" if ok else "[commit-hint] no clipboard tool found; not copied", file=sys.stderr)
    return 0
