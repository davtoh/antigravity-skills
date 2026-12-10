#!/usr/bin/env python3
"""``plan_engine.py init --backlog``: wrap a 0-milestone backlog file into a 1-milestone plan.

Appends a ``## Milestone 1`` section (one task + verifier) so ``verify``/``advance`` can mark it
done and emit a ``Suggested Commit``. Existing content is never rewritten.
"""

from pathlib import Path
import argparse

from plan_parser import parse_plan_markdown, _is_valid_verifier


def add_backlog_args(p_init: argparse.ArgumentParser) -> None:
    """Register ``--backlog`` and ``--verify`` on the ``init`` subparser."""
    p_init.add_argument("--backlog", action="store_true", help="Wrap a 0-milestone backlog file into a 1-milestone plan")
    p_init.add_argument("--verify", "--verify-cmd", "--cmd", "--test-cmd", dest="verify", default=None, help="Verifier command for --backlog (e.g. 'python -m unittest ...')")


def init_backlog(args: argparse.Namespace, target: Path, root: Path) -> bool:
    """Run the ``--backlog`` wrap when requested; print any error and return ``False`` on failure."""
    if not getattr(args, "backlog", False):
        return True
    err = wrap_backlog(target, root, args.verify)
    if err:
        print(err)
    return err is None


def wrap_backlog(target: Path, root: Path, verifier: str | None) -> str | None:
    """Append Milestone 1 to ``target`` when it has none. Returns an error string, or ``None`` on success/no-op."""
    text = target.read_text(encoding="utf-8")
    if parse_plan_markdown(text)["milestones"]:
        return None
    if not verifier or not _is_valid_verifier(verifier):
        return "[plan_engine] --backlog needs --verify '<runnable command>' (e.g. 'python -m unittest discover -s tests')."
    try:
        rel = target.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        rel = target.name
    block = (
        "\n\n## Milestone 1: Work through the backlog\n\n"
        f"- [ ] **{rel}**: Land every backlog item above and record evidence.\n\n"
        f"Verifier: `{verifier.strip()}`\n"
    )
    target.write_text(text.rstrip("\n") + block, encoding="utf-8", newline="\n")
    return None
