#!/usr/bin/env python3
"""``diagnose.py commit-hint``: deterministic ``Suggested Commit`` for edits made outside ``plan_engine advance``.

Reads ``git status`` (never commits, never stages) and prints the AGENTS.md section 5 block with an inferred
``type(scope)``. Use it as the last step after retrospective follow-ups or any unregistered work. Exits 3 with the
``leak-scan`` hits, and no message, when the pending changes or the drafted message hold client data.
"""

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import leak_identity
import leak_scan
from commit_hint_gate import debug_retro_warning, gate_notes, regress_result
from push_status import push_status, render

_MAX_TITLE = 60
_TITLE_PLACEHOLDER = "<imperative description: pass --title>"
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


def _is_plan_file(path: str) -> bool:
    return path.startswith(".TODO/")


def infer_type_scope(changes: list[tuple[str, str]], plan_ref: str = "n/a") -> tuple[str, str]:
    """Conventional type and scope. Plan files only decide them when nothing else changed."""
    if all(_is_plan_file(p) for _, p in changes):
        return "docs", Path(plan_ref).stem if plan_ref != "n/a" else "plans"
    changes = [(s, p) for s, p in changes if not _is_plan_file(p)]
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
    """Lower-cased ``# `` heading of the plan ('' when unreadable); a long one keeps only the part before its colon."""
    try:
        for ln in (root / plan_ref).read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("# "):
                head = ln[2:] if len(ln) <= _MAX_TITLE else ln[2:].split(":")[0]
                return re.sub(r"\s+", " ", re.sub(r"[^\w\s./-]", " ", head)).strip().lower()
    except OSError:
        pass
    return ""


def infer_title(root: Path, plan_ref: str) -> str:
    """Zero-input subject: the touched plan's title, or '' (file names make a poor subject, so ``--title`` is asked for)."""
    return _plan_title(root, plan_ref) if plan_ref != "n/a" else ""


def infer_verify(changes: list[tuple[str, str]], root: Path) -> str:
    """Suite command per touched skill dir that has ``tests/`` (a recommendation: it was not run)."""
    cmds = []
    for top in dict.fromkeys(p.split("/")[0] for _, p in changes if "/" in p):
        if (root / top / "tests").is_dir():
            cmds.append(f'python -m unittest discover -s {top}/tests -p "test_*.py"')
    return "; ".join(cmds) or "n/a (no tests directory touched)"


def build_message(changes: list[tuple[str, str]], plan: str | None = None, title: str | None = None,
                  verify: str | None = None, root: Path | None = None, why: str | None = None) -> str:
    """Commit text (AGENTS.md section 5): subject, optional reason, ``Verification:``. Every field is inferred when missing.

    Git already records the touched files, and only ``plan_engine advance`` knows a milestone is finished, so neither a
    file list nor a ``Plan-Milestone`` trailer is written here.
    """
    root = root or Path(".")
    plan_ref = _plan_ref(changes, plan, root)
    ctype, scope = infer_type_scope(changes, plan_ref)
    stem = Path(plan_ref).stem
    label = f"[{stem}] " if plan_ref != "n/a" and stem != scope else ""
    subject = f"{ctype}({scope}): {label}{title or infer_title(root, plan_ref) or _TITLE_PLACEHOLDER}"
    body = [why.strip(), ""] if why and why.strip() else []
    return "\n".join([subject, ""] + body + [f"Verification: {verify or infer_verify(changes, root)}"])


def build_hint(message: str) -> str:
    """Short message on its own line, then the paste-ready ``git commit -F -`` heredoc (no indentation, no prose inside)."""
    return f"{message.splitlines()[0]}\n\n{_heredoc(message)}"


def _heredoc(message: str) -> str:
    return f"git commit -F - <<'EOF'\n{message}\nEOF"


def next_step(plan_ref: str) -> str:
    """Closing guidance so unregistered or plan-linked work never ends without a pointer."""
    if plan_ref and plan_ref != "n/a":
        slug = Path(plan_ref).stem
        return f"Next: if milestones remain, /frontier-architect continue {slug} (progress: plan_engine.py status {slug})."
    return ("Next: no plan covers this work. Optionally register one (plan_engine.py init .TODO/<slug>.md) "
            "or log a retro (/frontier-architect retrospective <session ids>).")


def _plan_candidates(changes: list[tuple[str, str]]) -> list[str]:
    """Changed plans that still exist: no deletions, no archived files, no learning proposals."""
    return [p for s, p in changes if p.startswith(".TODO/") and p.endswith(".md") and "D" not in s
            and not p.startswith(".TODO/archive/") and not Path(p).name.startswith("learning_proposal")]


def _active_plan_slug(root: Path) -> str:
    try:
        state = json.loads((root / ".frontier" / "state.json").read_text(encoding="utf-8"))
        return str(state.get("active_plan_slug") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _plan_ref(changes: list[tuple[str, str]], plan: str | None, root: Path) -> str:
    """Explicit plan, else the only changed plan, else the active plan when it is among several, else ``n/a``."""
    if plan:
        return plan
    found = _plan_candidates(changes)
    if len(found) > 1:
        active = _active_plan_slug(root)
        found = [p for p in found if Path(p).stem == active]
    return found[0] if len(found) == 1 else "n/a"


def _git_status(root: Path) -> list[tuple[str, str]] | None:
    try:
        res = subprocess.run(["git", "status", "--porcelain=v1", "-z", "-uall"], cwd=root, capture_output=True, text=True, encoding="utf-8", check=False)
    except OSError:
        return None
    return parse_porcelain_z(res.stdout) if res.returncode == 0 else None


def leak_refusal(root: Path, message: str, as_json: bool) -> int:
    """Exit code 3 (and the hits) when the pending changes or the drafted message hold client data, else 0.

    No suggested message is printed then: a hint that carries a leak gets pasted as is.
    """
    hits, error = leak_scan.gate(root, message)
    if not hits and not error:
        return 0
    if as_json:
        print(json.dumps({"refused": "leak-scan", "error": error, "leak_hits": [h.as_dict() for h in hits]}, indent=2))
        return 3
    reason = f"leak-scan could not run ({error})" if error else f"leak-scan found {len(hits)} hit(s) in the pending changes or the drafted message"
    print(f"[commit-hint] REFUSED: {reason}; no commit message printed.")
    for hit in hits:
        print(f"  {hit.render()}")
    if error:
        print("  Fix the leak-scan error above, then re-run commit-hint.")
    else:
        print("  Replace them with neutral placeholders (<host app>, /app/page, example.test), then re-run commit-hint.")
    if any(h.where in leak_identity.PENDING_WHERES for h in hits):
        print(f"  The next commit would carry a private identity. Fix: {leak_identity.FIX}")
    return 3


def register_parser(sub: Any) -> None:
    p = sub.add_parser("commit-hint", help="Print a structured Suggested Commit for the current dirty tree (never commits)")
    p.add_argument("--root", "--path", default=".", help="Repository root (default: .)")
    p.add_argument("--plan", default=None, help="Plan/proposal path to reference (default: the changed plan, or the active one when several changed)")
    p.add_argument("--title", default=None, help="Imperative description to fill in")
    p.add_argument("--why", default=None, help="Optional reason for the change, when the subject does not say it")
    p.add_argument("--verify", default=None, help="Verification command(s) you actually ran")
    p.add_argument("--message-only", action="store_true", help="Print only the commit message text (no git command wrapper)")
    p.add_argument("--copy", action="store_true", help="Copy only the commit message text to the OS clipboard (never the git command wrapper)")
    p.add_argument("--no-regress", action="store_true", help="Skip the regress-audit gate tag")
    p.add_argument("--debug", action="store_true", help="Flag this session as debugging for debug-retro closeout reminder")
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
    plan_ref = _plan_ref(changes, args.plan, root)
    if not args.title and not infer_title(root, plan_ref):
        print("[commit-hint] No plan title to use as the subject. Re-run with --title '<imperative description>'.")
        return 2
    message = build_message(changes, args.plan, args.title, args.verify, root, getattr(args, "why", None))
    if refused := leak_refusal(root, message, args.json):
        return refused
    hint = message if getattr(args, "message_only", False) else build_hint(message)
    tag, findings = (None, []) if getattr(args, "no_regress", False) else regress_result(root)
    dbg_warn = debug_retro_warning(root, subject=message.splitlines()[0], plan_ref=plan_ref, explicit_debug=getattr(args, "debug", False))
    github = push_status(root)
    if args.json:
        payload = {"files": [p for _, p in changes], "subject": message.splitlines()[0], "message": message, "suggested_commit": _heredoc(message), "regress_audit": tag, "regress_findings": findings, "github_ci": github, **({"debug_retro_warning": dbg_warn} if dbg_warn else {})}
        print(json.dumps(payload, indent=2))
    else:
        print(hint)
        if not args.verify:
            print("# Verification above is inferred, not run: run it, or pass --verify '<cmd>'.", file=sys.stderr)
        print("# " + next_step(plan_ref), file=sys.stderr)
        notes = (gate_notes(root, tag, findings) if tag else []) + ([f"# {dbg_warn}"] if dbg_warn else []) + [f"# {line}" for line in render(github)]
        for note in notes:
            print(note, file=sys.stderr)
    if getattr(args, "copy", False):
        from pr_description import copy_to_clipboard
        ok = copy_to_clipboard(message)  # only the message: a pasted heredoc wrapper ends up inside the editor
        print("[commit-hint] commit message copied to clipboard" if ok else "[commit-hint] no clipboard tool found; not copied", file=sys.stderr)
    return 0
