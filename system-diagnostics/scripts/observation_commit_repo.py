#!/usr/bin/env python3
"""Which repository a resolved observation's commit is in (`observations resolve`).

The store often lives outside the repository it describes, so the commit is looked up in `--repo`,
else in the repository of the current folder, else in the store's. Entries are exported and pulled,
so the stored name never holds credentials or a path of this machine. Python standard library only.
"""

from pathlib import Path
import re
import subprocess
from typing import Any

_SCP = re.compile(r"(?:[^/\\]*@)?([^/\\:@]{2,}:.+)")  # user@host:path; one letter before ":" is a Windows drive


def _git(folder: Path, *args: str) -> str | None:
    """Output of a git command in *folder*; None when it fails or git is missing."""
    try:
        done = subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, encoding="utf-8", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _folder_name(path: str) -> str:
    name = re.split(r"[\\/]", re.sub(r"[\\/]+(\.git[\\/]*)?$", "", path))[-1].removesuffix(".git")
    return "" if name in (".", "..") else name


def clean_remote(url: str) -> str:
    """*url* without user, password or query; only the folder name when it is a local path."""
    url = url.strip()
    scheme, sep, rest = url.partition("://")
    if sep and scheme.lower() != "file":
        host, slash, path = rest.partition("/")
        return f"{scheme}://" + re.split(r"[?#]", host.rpartition("@")[2] + slash + path)[0]
    scp = None if sep else _SCP.fullmatch(url)
    return scp.group(1) if scp else _folder_name(url)


def find_repo(ws: Path, repo: str | None, cwd: Path) -> Path | None:
    """Top folder of the first repository found; an explicit *repo* is never replaced by a guess."""
    for folder in ([Path(repo)] if repo else [cwd, ws]):
        top = _git(folder, "rev-parse", "--show-toplevel")
        if top:
            return Path(top)
    return None


def repo_name(top: Path) -> str:
    """Address of `origin` without credentials, or the folder name when there is none."""
    return clean_remote(_git(top, "remote", "get-url", "origin") or "") or top.name


def commit_meta(
    ws: Path, repo: str | None, commit: str | None, base_commit: str | None, cwd: Path | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Return (`base_commit` and `commit_repo` for the entry, warnings to print)."""
    top = find_repo(ws, repo, cwd or Path.cwd())
    if top is None:
        warnings = [f"--repo {repo} is not a git repository; no repository recorded"] if repo else []
        return {"base_commit": base_commit, "commit_repo": ""}, warnings
    name, warnings = repo_name(top), []
    if commit and _git(top, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        warnings.append(f"commit {commit} was not found in {name}; recorded anyway (fetch it, or pass --repo)")
    if not commit and not base_commit:
        head = _git(top, "rev-parse", "--short", "HEAD")
        base_commit = f"pending:{head}" if head else None
    return {"base_commit": base_commit, "commit_repo": name if commit or base_commit else ""}, warnings
