#!/usr/bin/env python3
"""``diagnose.py commit-hint``: the commit message for edits made outside ``plan_engine advance``, and the commit itself.

Reads ``git status`` and prints the AGENTS.md section 5 message with an inferred ``type(scope)``. An agent gets the
message, a ``files:`` line and a ``commit: commit-hint --commit <id>`` line to run once the user said yes; a person at a
terminal gets a ``[y/e/N]`` prompt. The id binds the message, the paths and their content: ``--commit`` refuses and
prints a fresh hint when any of them changed. Exits 3 with the ``leak-scan`` hits, and no message, on client data.
"""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import commit_apply
import commit_audience
import leak_identity
import leak_scan
from commit_apply import TITLE_PLACEHOLDER as _TITLE_PLACEHOLDER
from commit_apply import parse_porcelain_z  # noqa: F401  (re-exported for callers and tests)
from commit_hint_gate import contract_notes, contract_result, debug_retro_warning, gate_notes, regress_result
from push_status import push_status, render

_MAX_TITLE = 60
_NOT_RUN = "not run"
# A type typed into --title; only the known ones, so "leak-scan: ..." keeps its first word.
_TYPE_PREFIX = re.compile(r"^\s*(?:feat|fix|docs|test|refactor|perf|chore|build|ci|style|revert)(?:\([^)]*\))?!?:\s*", re.IGNORECASE)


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
    """Suite command per touched skill dir that has ``tests/``: a suggestion for stderr, never written as run."""
    cmds = []
    for top in dict.fromkeys(p.split("/")[0] for _, p in changes if "/" in p):
        if (root / top / "tests").is_dir():
            cmds.append(f'python -m unittest discover -s {top}/tests -p "test_*.py"')
    return "; ".join(cmds)


def recorded_verify(root: Path) -> str:
    """The full ``ci --fast`` run, when one passed on exactly this code ('' otherwise)."""
    try:
        import mini_ci_record
        passed = (root / mini_ci_record.RECORD).is_file() and mini_ci_record.status(root) == "passed"
    except (ImportError, OSError, ValueError):
        return ""
    return f"{mini_ci_record.TOOL} ci --root . --fast (exit 0)" if passed else ""


def build_message(changes: list[tuple[str, str]], plan: str | None = None, title: str | None = None,
                  verify: str | None = None, root: Path | None = None, why: str | None = None) -> str:
    """Commit text (AGENTS.md section 5): subject, optional reason, ``Verification:`` (``not run`` unless given).

    Git already records the touched files, and only ``plan_engine advance`` knows a milestone is finished, so neither a
    file list nor a ``Plan-Milestone`` trailer is written here.
    """
    root = root or Path(".")
    plan_ref = _plan_ref(changes, plan, root)
    ctype, scope = infer_type_scope(changes, plan_ref)
    stem = Path(plan_ref).stem
    label = f"[{stem}] " if plan_ref != "n/a" and stem != scope else ""
    title = _TYPE_PREFIX.sub("", title or "")
    subject = f"{ctype}({scope}): {label}{title or infer_title(root, plan_ref) or _TITLE_PLACEHOLDER}"
    body = [why.strip(), ""] if why and why.strip() else []
    return "\n".join([subject, ""] + body + [f"Verification: {verify or _NOT_RUN}"])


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


def leak_refusal(root: Path, message: str, as_json: bool) -> int:
    """Exit code 3 (and the hits) when the pending changes or the drafted message hold client data, else 0.

    No suggested message is printed then: a hint that carries a leak gets committed as is.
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
    p = sub.add_parser("commit-hint", help="Commit message for the current changes; commits only on --commit <id> or a typed y")
    p.add_argument("--root", "--path", default=".", help="Repository root (default: .)")
    p.add_argument("--plan", default=None, help="Plan/proposal path to reference (default: the changed plan, or the active one when several changed)")
    p.add_argument("--title", default=None, help="Imperative description to fill in")
    p.add_argument("--why", default=None, help="Optional reason for the change, when the subject does not say it")
    p.add_argument("--verify", default=None, help="Verification command(s) you actually ran (default: a passing ci --fast on this code, else 'not run')")
    p.add_argument("--commit", default=None, metavar="ID", help="Commit the hint shown with this id (refuses with a fresh hint if anything changed)")
    p.add_argument("--trailer", action="append", default=[], help="Trailer line added after the id check, e.g. 'Co-Authored-By: ...' (repeatable)")
    p.add_argument("--for", dest="for_audience", choices=("human", "agent"), default=None, help="Layout: human prompt or agent lines (default: detected)")
    p.add_argument("--yes", action="store_true", help="Human layout: commit without the [y/e/N] prompt")
    p.add_argument("--message-only", action="store_true", help="Print only the commit message text")
    p.add_argument("--copy", action="store_true", help="Copy only the commit message text to the OS clipboard")
    p.add_argument("--no-regress", action="store_true", help="Skip the regress-audit gate and the contract tests of changed skill docs")
    p.add_argument("--debug", action="store_true", help="Flag this session as debugging for debug-retro closeout reminder")
    p.add_argument("--json", action="store_true", help="Output JSON")


_TAG_PREFIX = re.compile(r"^([^:]+:\s*(?:\[M\d+/(?:\d+|\?)\]\s*)?)")


def _revise_milestone_title(message: str, title: str) -> str:
    """Replace only the subject description after ``type(scope): [M<i>/<n>] ``."""
    subject, *rest = message.split("\n")
    clean = re.sub(r"^\[M\d+/(?:\d+|\?)\]\s*", "", _TYPE_PREFIX.sub("", title.strip()))
    if not clean or not (m := _TAG_PREFIX.match(subject)):
        return message
    return "\n".join([f"{m.group(1)}{clean}", *rest])


def _saved_plan_message(root: Path, args: argparse.Namespace) -> str:
    """The message ``advance`` saved, revising title/why/verify while keeping ``[M<i>/<n>]`` and ``Plan-Milestone:``."""
    saved = commit_apply.plan_message(root)
    if not saved or (args.plan and not commit_apply.names_plan(saved, args.plan)):
        return ""
    if args.title:
        if "Plan-Milestone:" not in saved:
            return ""
        saved = _revise_milestone_title(saved, args.title)
    return commit_apply.revise(saved, getattr(args, "why", None), args.verify)


def _draft(root: Path, args: argparse.Namespace) -> dict[str, Any] | int:
    """Message, paths and id for the current changes (saved for ``--commit``), or the exit code that stops here."""
    found = commit_apply.change_set(root)
    if found is None:
        print("[commit-hint] Not a git repository (or git unavailable).")
        return 2
    changes, staged = found
    if not changes:
        print("[commit-hint] Working tree clean; nothing to commit.")
        return 1
    plan_ref = _plan_ref(changes, args.plan, root)
    reused = _saved_plan_message(root, args)
    if not reused and not args.title and not infer_title(root, plan_ref):
        print("[commit-hint] No plan title to use as the subject. Re-run with --title '<imperative description>'.")
        return 2
    verify = "" if reused else args.verify or recorded_verify(root)
    message = reused or build_message(changes, args.plan, args.title, verify, root, getattr(args, "why", None))
    if refused := leak_refusal(root, message, getattr(args, "json", False)):
        return refused
    record = commit_apply.make_record(root, message, changes, staged, commit_apply.PLAN_SOURCE if reused else "")
    commit_apply.save(root, record)
    verified = bool(verify) or (bool(reused) and f"Verification: {_NOT_RUN}" not in reused)
    return {"changes": changes, "plan_ref": plan_ref, "record": record, "verified": verified}


def _notes(root: Path, args: argparse.Namespace, ctx: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Stderr lines (verification, next step, regress-audit, debug-retro, GitHub) and the same facts for ``--json``."""
    message, plan_ref = ctx["record"]["message"], ctx["plan_ref"]
    skip = getattr(args, "no_regress", False)
    tag, findings = (None, []) if skip else regress_result(root)
    contract, failures = (None, []) if skip else contract_result(root)
    dbg_warn = debug_retro_warning(root, subject=message.splitlines()[0], plan_ref=plan_ref, explicit_debug=getattr(args, "debug", False))
    github = push_status(root)
    lines = []
    if not ctx["verified"]:
        hint = infer_verify(ctx["changes"], root)
        lines.append("# Verification: not run. Run the tests" + (f" (suggested: {hint})" if hint else "") + ", then pass --verify '<cmd>'.")
    lines.append("# " + next_step(plan_ref))
    lines += (gate_notes(root, tag, findings) if tag else []) + contract_notes(contract, failures)
    lines += ([f"# {dbg_warn}"] if dbg_warn else []) + [f"# {ln}" for ln in render(github)]
    facts = {"regress_audit": tag, "regress_findings": findings, "contract_tests": contract, "contract_failures": failures,
             "github_ci": github, **({"debug_retro_warning": dbg_warn} if dbg_warn else {})}
    return lines, facts


def _print_json(ctx: dict[str, Any], facts: dict[str, Any]) -> None:
    rec = ctx["record"]
    print(json.dumps({"files": rec["paths"], "subject": rec["message"].splitlines()[0], "message": rec["message"],
                      "suggested_commit": commit_audience.commit_line(rec["id"]), "id": rec["id"], "paths": rec["paths"],
                      "staged": rec["staged"], **facts}, indent=2))


def _copy(message: str) -> None:
    from pr_description import copy_to_clipboard
    ok = copy_to_clipboard(message)  # only the message: a pasted command wrapper ends up inside the commit
    print("[commit-hint] commit message copied to clipboard" if ok else "[commit-hint] no clipboard tool found; not copied", file=sys.stderr)


def _present(root: Path, args: argparse.Namespace, ctx: dict[str, Any]) -> int:
    """Print the hint in the audience's layout; a person at a terminal is asked ``[y/e/N]``."""
    rec, changes = ctx["record"], ctx["changes"]
    notes, facts = _notes(root, args, ctx)
    if getattr(args, "copy", False):
        _copy(rec["message"])
    if getattr(args, "json", False):
        _print_json(ctx, facts)
        return 0
    asks = not getattr(args, "message_only", False) and commit_audience.detect(args) == "human" and commit_audience.can_prompt(args)
    if not asks:
        print(rec["message"] if getattr(args, "message_only", False) else commit_audience.render_agent(rec["message"], changes, rec["id"]))
    sys.stdout.flush()  # keep the message above the notes when both streams are piped together
    for note in notes:
        print(note, file=sys.stderr)
    return commit_audience.ask_human(root, rec, changes, args) if asks else 0


def _carried(stored: dict[str, Any], args: argparse.Namespace) -> argparse.Namespace:
    """Arguments for the fresh hint after a stale id: the approved title and reason; a verification run is not carried.

    A ``plan_engine`` message carries nothing: ``_draft`` reuses it whole while HEAD has not moved.
    """
    if stored.get("source") == commit_apply.PLAN_SOURCE:
        return argparse.Namespace(**{**vars(args), "commit": None, "json": False})
    lines = str(stored.get("message") or "").split("\n")
    title = re.sub(r"^[^:]*:\s*(\[[^\]]*\]\s*)?", "", lines[0], count=1) if lines[0] else None
    why = "\n".join(ln for ln in lines[2:] if not ln.startswith("Verification:")).strip() or None
    return argparse.Namespace(**{**vars(args), "title": args.title or title, "why": getattr(args, "why", None) or why,
                                 "verify": args.verify, "commit": None, "json": False})


def _commit_by_id(root: Path, args: argparse.Namespace) -> int:
    """Commit the saved hint when ``args.commit`` still names the current changes; else exit 4 with a fresh hint."""
    found = commit_apply.change_set(root)
    if found is None:
        print("[commit-hint] Not a git repository (or git unavailable).")
        return 2
    (changes, staged), stored = found, commit_apply.load(root)
    paths = [p for _, p in changes]
    if not changes:
        print("[commit-hint] Working tree clean; nothing to commit.")
        return 1
    msg = str(stored.get("message") or "")
    same_paths = stored.get("id") == args.commit and stored.get("paths") == paths
    exact = same_paths and stored.get("staged") == staged and commit_apply.fingerprint(root, msg, paths, staged) == args.commit
    staged_same = (
        same_paths and stored.get("staged") is False and staged is True
        and commit_apply.fingerprint(root, msg, paths, False) == args.commit
        and commit_apply.index_matches_worktree(root, paths)
    )
    if exact or staged_same:
        if staged_same:
            print(f"[commit-hint] WARNING: files were staged after hint {args.commit} was generated; "
                  "paths and contents still match, committing staged changes.", file=sys.stderr)
        if "Plan-Milestone:" in msg and f"Verification: {_NOT_RUN}" in msg:
            print("[commit-hint] WARNING: committing a Plan-Milestone with 'Verification: not run'. "
                  "Run `plan_engine.py verify` or pass --verify '<cmd>' to record verification.", file=sys.stderr)
        return commit_apply.apply(root, msg, paths, staged, list(getattr(args, "trailer", None) or []))
    print(f"[commit-hint] REFUSED: id {args.commit} no longer matches the changes or the message; nothing committed. Fresh hint:")
    ctx = _draft(root, _carried(stored, args))
    if isinstance(ctx, int):
        return ctx
    rec = ctx["record"]
    print(commit_audience.render_agent(rec["message"], ctx["changes"], rec["id"]))
    return 4


def cmd_commit_hint(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if getattr(args, "commit", None):
        return _commit_by_id(root, args)
    ctx = _draft(root, args)
    return ctx if isinstance(ctx, int) else _present(root, args, ctx)
