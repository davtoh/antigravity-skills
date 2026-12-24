#!/usr/bin/env python3
"""``diagnose.py leak-scan``: run the leak guard (``leak_guard.py``) over tracked files, a diff or commit messages.

Modes (one per run): ``--all-files`` (default; every tracked file and its path), ``--staged`` (lines added in the
index), ``--pending`` (lines added since ``HEAD`` plus untracked files: what the next commit would hold) and
``--range a..b`` (lines each commit adds, reported as ``commit:<sha> file:line``, plus each commit's subject and
body and its author and committer name and email, reported as ``commit:<sha> author`` or ``committer``; a merge
commit reports only the lines none of its parents has: conflict resolutions and edits made in the merge;
``--rewrite-kit DIR`` / ``--check-kit DIR`` build and verify a history scrub (``leak_rewrite.py``);
``--pending`` also checks the identity the next commit would carry; ``--net`` scans the net diff instead, which misses a line a later commit removes; ``--messages`` keeps only
the messages, to list the commits to amend before ``format-patch``). ``--message-file`` (``-`` = stdin) also scans a
drafted commit message. Exit 0 clean, 1 hits, 2 usage, git or rule error. Private terms are never printed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

import leak_guard
import leak_identity
from leak_guard import Hit, RuleSet

_MAX_BYTES = 5 * 1024 * 1024
_HUNK = re.compile(r"^@@+ (?:-\d+(?:,\d+)? )+\+(\d+)(?:,\d+)? @@")
_SHOW = ("show", "-U0", "--format=", "--no-color", "--no-ext-diff", "--text")
_DIFF = ("diff", "-U0", "--no-color", "--no-ext-diff", "--text")


class GitError(RuntimeError):
    pass


def _git(root: Path, *args: str) -> str:
    try:
        res = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", check=False)
    except OSError as exc:
        raise GitError(f"git unavailable: {exc}") from None
    if res.returncode != 0:
        raise GitError(f"git {args[0]} failed: {res.stderr.strip().splitlines()[-1] if res.stderr.strip() else res.returncode}")
    return res.stdout


def run_git(root: Path, *args: str) -> str:
    """Stdout of ``git <args>`` in ``root``; raises ``GitError``."""
    return _git(root, *args)


def scan_net(root: Path, rev_range: str, ruleset: RuleSet) -> list[Hit]:
    """Hits in the net diff of the range (a line a later commit removes is missed)."""
    if ".." not in rev_range:
        raise GitError(f"--net requires a range A..B (or A...B), not a single revision: {rev_range}")
    return leak_guard.scan_lines(added_lines(_git(root, *_DIFF, rev_range)), ruleset)


def added_lines(diff: str, parents: int = 1) -> Iterator[tuple[str, str]]:
    """``(path:line, text)`` for every line of a ``-U0`` diff that is added against each of its ``parents`` (combined diff when > 1)."""
    path, line_no, header = "", 0, False
    for raw in diff.splitlines():
        if raw.startswith("diff --"):
            path, header = "", True
        elif header and raw.startswith("+++ "):
            target = raw[4:]
            path = "" if target == "/dev/null" else target[2:] if target.startswith("b/") else target
        elif m := _HUNK.match(raw):
            line_no, header = int(m.group(1)), False
        elif path and not header and not raw[:parents].strip("+ "):
            if raw.startswith("+" * parents):
                yield f"{path}:{line_no}", raw[parents:]
            line_no += 1


def _read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > _MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    return None if b"\0" in data[:8192] else data.decode("utf-8", errors="replace")


def scan_files(root: Path, paths: list[str], ruleset: RuleSet) -> list[Hit]:
    """Hits in the text and in the path of each file (binary, missing and very large files are skipped)."""
    hits: list[Hit] = []
    for rel in paths:
        hits += leak_guard.scan_path_name(rel, ruleset)
        text = _read_text(root / rel)
        if text is not None:
            hits += leak_guard.scan_text(text, rel, ruleset)
    return hits


def _ls(root: Path, *args: str) -> list[str]:
    return [p for p in _git(root, "ls-files", "-z", *args).split("\0") if p and not p.startswith(".diagnostics/")]


def scan_messages(root: Path, rev_range: str, ruleset: RuleSet) -> list[Hit]:
    """Hits in each commit's subject (``commit:<sha> subject``) and body lines (``commit:<sha> body:<n>``)."""
    hits: list[Hit] = []
    for record in _git(root, "log", "--format=%H%x1f%B%x1e", rev_range).split("\x1e"):
        sha, _, body = record.strip("\n").partition("\x1f")
        if not sha:
            continue
        lines = body.strip("\n").splitlines() or [""]
        tag = f"commit:{sha[:12]}"
        hits += leak_guard.scan_lines([(f"{tag} subject", lines[0])], ruleset)
        hits += leak_guard.scan_lines(((f"{tag} body:{n}", ln) for n, ln in enumerate(lines[1:], 2)), ruleset)
    return hits


def _tree_has_line(root: Path, rev: str, text: str) -> bool:
    """Whether some file of ``rev`` holds exactly this line (False when git finds none or fails, so a hit is kept)."""
    try:
        found = _git(root, "grep", "-h", "-F", "--text", "--no-color", "-e", text, rev)
    except GitError:
        return False
    return text in found.splitlines()


def commit_lines(root: Path, sha: str, ruleset: RuleSet) -> Iterator[tuple[str, str]]:
    """``(path:line, text)`` for the lines a commit adds itself.

    For a merge: lines added against every parent, without a leaking line that a parent holds in any file (a renamed
    or moved line is already reported on the commit that introduced it).
    """
    parents = _git(root, "rev-list", "--parents", "-n1", sha).split()[1:]
    if len(parents) < 2:
        yield from added_lines(_git(root, *_SHOW, sha))
        return
    for where, text in added_lines(_git(root, *_SHOW, "-c", sha), len(parents)):
        if not (leak_guard.scan_line(text, ruleset) and any(_tree_has_line(root, p, text) for p in parents)):
            yield where, text


def scan_commit_diffs(root: Path, rev_range: str, ruleset: RuleSet) -> list[Hit]:
    """Hits in the lines each commit of the range adds itself (``commit:<sha> file:line``), even when a later commit removes them."""
    hits: list[Hit] = []
    for sha in _git(root, "rev-list", "--reverse", rev_range).split():
        lines = commit_lines(root, sha, ruleset)
        hits += leak_guard.scan_lines(((f"commit:{sha[:12]} {where}", text) for where, text in lines), ruleset)
    return hits


def _scan_added_paths(root: Path, ruleset: RuleSet, *diff_args: str) -> list[Hit]:
    """Hits in tracked paths that are added, renamed, or copied in the given diff."""
    paths = [p for p in _git(root, "diff", "--name-only", "-z", "--diff-filter=ARC", *diff_args).split("\0")
             if p and not p.startswith(".diagnostics/")]
    return [hit for rel in paths for hit in leak_guard.scan_path_name(rel, ruleset)]


def _pending(root: Path, ruleset: RuleSet) -> list[Hit]:
    try:
        _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
        diff_args = ("HEAD",)
    except GitError:
        diff_args = ("--cached",)
    diff = _git(root, *_DIFF, *diff_args)
    return (_scan_added_paths(root, ruleset, *diff_args)
            + leak_guard.scan_lines(added_lines(diff), ruleset)
            + scan_files(root, _ls(root, "--others", "--exclude-standard"), ruleset))


def run_scan(root: Path, args: Any, ruleset: RuleSet, message: str | None = None) -> tuple[str, list[Hit]]:
    """``(mode label, hits)`` for the mode chosen in ``args``; raises ``GitError``."""
    if getattr(args, "range", None):
        net = getattr(args, "net", False)
        if args.messages:
            hits = []
        elif net:
            hits = scan_net(root, args.range, ruleset)
        else:
            hits = scan_commit_diffs(root, args.range, ruleset)
        kind = "net diff and messages" if net else "each commit's diff and messages"
        mode = f"commit messages in {args.range}" if args.messages else f"range {args.range} ({kind})"
        hits += scan_messages(root, args.range, ruleset)
        hits += leak_identity.scan_range_identities(root, args.range, ruleset)
    elif getattr(args, "staged", False):
        mode = "staged diff"
        hits = (_scan_added_paths(root, ruleset, "--cached")
                + leak_guard.scan_lines(added_lines(_git(root, *_DIFF, "--cached")), ruleset))
    elif getattr(args, "pending", False):
        mode = "pending changes"
        hits = _pending(root, ruleset) + leak_identity.scan_pending_identity(root, ruleset)
    else:
        mode, hits = "all tracked files", scan_files(root, _ls(root), ruleset)
    if message is not None:
        hits += leak_guard.scan_text(message, "commit message", ruleset)
    return mode, hits


def gate(root: Path, message: str) -> tuple[list[Hit], str]:
    """Commit-hint gate: hits in the pending changes and the drafted message, or ``([], error)`` when it could not run."""
    try:
        ruleset = leak_guard.load_rules(root)
        return run_scan(root, argparse.Namespace(pending=True), ruleset, message)[1], ""
    except (ValueError, GitError) as exc:
        return [], str(exc)


def _read_message(spec: str | None) -> str | None:
    if spec is None:
        return None
    return sys.stdin.read() if spec == "-" else Path(spec).read_text(encoding="utf-8", errors="replace")


def _report(mode: str, hits: list[Hit], ruleset: RuleSet, as_json: bool) -> None:
    if as_json:
        print(json.dumps({"mode": mode, "rules": ruleset.summary(), "hits": [h.as_dict() for h in hits]}, indent=2))
        return
    if not hits:
        print(f"[leak-scan] {mode}: clean ({ruleset.summary()}).")
        return
    print(f"[leak-scan] {mode}: {len(hits)} hit(s) ({ruleset.summary()}).")
    for hit in hits:
        print(f"  {hit.render()}")
    print("  Replace each with a neutral placeholder (<host app>, /app/page, example.test). Private terms are never "
          "printed: the rule names the entry in FRONTIER_PRIVATE_TERMS or .diagnostics/private_terms.txt.")
    if any(h.where in leak_identity.PENDING_WHERES for h in hits):
        print(f"  The next commit would carry a private identity. Fix: {leak_identity.FIX}")


def cmd_leak_scan(args: argparse.Namespace) -> int:
    if getattr(args, "messages", False) and not getattr(args, "range", None):
        print("[leak-scan] --messages needs --range <a>..<b>.", file=sys.stderr)
        return 2
    if getattr(args, "rewrite_kit", None) or getattr(args, "check_kit", None):
        import leak_rewrite  # lazy: only the scrub modes need it
        return leak_rewrite.cmd_kit(args)
    root = Path(args.root).resolve()
    try:
        ruleset = leak_guard.load_rules(root)
        mode, hits = run_scan(root, args, ruleset, _read_message(getattr(args, "message_file", None)))
    except (ValueError, GitError, OSError) as exc:
        print(f"[leak-scan] error: {exc}", file=sys.stderr)
        return 2
    _report(mode, hits, ruleset, getattr(args, "json", False))
    return 1 if hits else 0


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--root", "--path", default=".", help="Repository root (default: .)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--all-files", action="store_true", help="Every tracked file and its path (default)")
    mode.add_argument("--staged", action="store_true", help="Lines added in the index")
    mode.add_argument("--pending", action="store_true", help="Lines added since HEAD plus untracked files")
    mode.add_argument("--range", default=None, metavar="A..B", help="Lines added in the range plus commit subjects and bodies")
    p.add_argument("--messages", action="store_true", help="With --range: scan only the commit messages")
    p.add_argument("--net", action="store_true", help="With --range: scan the net diff of the range, not each commit's own added lines")
    p.add_argument("--rewrite-kit", default=None, metavar="DIR", help="With --range: write a scrub kit (replacements, mailmap, run.sh) under .diagnostics/")
    p.add_argument("--branches", default=None, metavar="B1,B2", help="With --rewrite-kit: stacked branches, oldest first (default: the range tip)")
    p.add_argument("--check-kit", default=None, metavar="DIR", help="Check the clone a kit's run.sh rewrote")
    p.add_argument("--clone", default=None, metavar="PATH", help="With --check-kit: the rewritten clone (default: the one run.sh recorded)")
    p.add_argument("--message-file", default=None, metavar="PATH", help="Also scan a drafted commit message (- = stdin)")
    p.add_argument("--json", action="store_true", help="Output JSON")


def register_parser(sub: Any) -> None:
    p = sub.add_parser("leak-scan", help="Find client data (home paths, internal hosts, private terms) in files, diffs or commit messages")
    add_arguments(p)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="leak_scan.py", description=__doc__.splitlines()[0])
    add_arguments(parser)
    return cmd_leak_scan(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
