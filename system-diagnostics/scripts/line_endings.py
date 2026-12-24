#!/usr/bin/env python3
"""Checks-tier step: tracked files whose working copy has CRLF or mixed endings where ``.gitattributes`` asks for LF.

It reads every tracked file, not a diff: git normalizes line endings when it compares, so a file whose endings are its
only change is missing from ``git diff``. A checkout writes LF for these files, so a hit was always changed afterwards.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import regress_refs


def wrong_endings(root: Path) -> list[tuple[str, str]] | None:
    """``(path, "crlf" | "mixed")`` for each hit; None when git cannot list the files."""
    code, out = regress_refs.git(root, "ls-files", "--eol", "-z")
    if code != 0:
        return None
    hits = []
    for entry in filter(None, out.split("\0")):
        info, _, path = entry.partition("\t")  # "i/lf    w/crlf  attr/text=auto eol=lf"
        fields = info.split()
        working = next((f[2:] for f in fields if f.startswith("w/")), "")
        if working in ("crlf", "mixed") and "eol=lf" in fields:
            hits.append((path, working))
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    hits = wrong_endings(Path(parser.parse_args(argv).root).resolve())
    if hits is None:
        print("[line-endings] could not list the tracked files (not a git repository, or git unavailable).")
        return 2
    for path, working in hits:
        print(f"[line-endings] {path}: {working} in the working copy, but .gitattributes asks for LF")
    if hits:
        print('[line-endings] Rewrite each file with LF (in Python: newline="\\n") and keep the rest of its content.')
        return 1
    print("[line-endings] OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
