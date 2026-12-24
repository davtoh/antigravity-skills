#!/usr/bin/env python3
"""Which files under a folder git does not ignore, for scans that must leave out generated and private folders."""

from pathlib import Path
from unicodedata import normalize

try:
    from regress_refs import git
except ImportError:
    from .regress_refs import git  # type: ignore[no-redef]


def is_ignored(path: Path) -> bool:
    """True when git ignores *path* itself; False outside a repository or without git."""
    path = path.resolve()
    return git(path.parent, "check-ignore", "-q", path.name)[0] == 0


def not_ignored(folder: Path, files: list[Path]) -> list[Path]:
    """*files* (all under *folder*) without the ones git ignores.

    The list comes back unchanged without git, outside a repository, and when *folder* itself is ignored (the caller asked
    for it by name). A submodule or nested repository is one entry in git's list, so everything below it is kept.
    """
    if not files:
        return files
    code, out = git(folder, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if code != 0:
        return files
    # NFC on both sides: macOS can return a decomposed name where git returns a composed one
    listed = {normalize("NFC", name.rstrip("/")) for name in out.split("\0") if name}
    if not listed and is_ignored(folder):
        return files

    def kept(path: Path) -> bool:
        rel = path.relative_to(folder)
        return any(normalize("NFC", p.as_posix()) in listed for p in (rel, *rel.parents))

    return [p for p in files if kept(p)]
