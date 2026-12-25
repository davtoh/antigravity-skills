#!/usr/bin/env python3
"""Which observation store a repository reads: its own, or another folder it links to.

Order: ``FRONTIER_OBS_STORE``, then the one-line file ``.diagnostics/observation_store``, then the repository.
Only reads follow the link (``brief``, ``audit-brief``, ``observations list`` and ``show``). A linked store that
cannot be read is an error, never "no observations". ``frontier-architect`` works without this skill, so it has
its own resolver (``plan_observations.py``); ``tests/test_observation_link.py`` runs the same cases on both.
"""

import json
import os
import shlex
from pathlib import Path
from typing import Any

import observation_store as store

STORE_ENV = "FRONTIER_OBS_STORE"
STORE_LINK = Path(".diagnostics") / "observation_store"


class StoreLinkError(Exception):
    """The linked store, or the link itself, cannot be read; the message names it and says why."""


def _read_link_file(link: Path) -> str:
    """First line that is neither empty nor a ``#`` comment."""
    lines = (raw.strip() for raw in link.read_text(encoding="utf-8-sig").splitlines())
    return next((line for line in lines if line and not line.startswith("#")), "")


def resolve_store(root: Path) -> tuple[Path, str]:
    """``(store folder, where the link came from)``; the source is '' for the repository. May raise OSError/ValueError."""
    link = Path(root) / STORE_LINK
    target, source = os.getenv(STORE_ENV, "").strip(), STORE_ENV
    if not target and link.is_file():
        target, source = _read_link_file(link), STORE_LINK.as_posix()
    if not target:
        return Path(root), ""
    return (Path(root) / os.path.expanduser(target)).resolve(), source


def describe(folder: Path, source: str) -> str:
    return f"linked store: {folder.as_posix()} (from {source})"


def _catalog_problem(folder: Path) -> str:
    """Why the catalog of *folder* cannot be read, or ''. Unlike ``load_catalog``, a missing one is a problem too."""
    if not folder.is_dir():
        return "the folder does not exist"
    name = f".diagnostics/{store.CATALOG_NAME}"
    try:
        data: Any = json.loads((folder / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return f"it has no {name}"
    except (OSError, ValueError) as exc:
        return f"{name}: {exc}"
    return "" if isinstance(data, dict) and isinstance(data.get("observations"), list) else f"{name} has an unexpected shape"


def open_store(root: Path) -> tuple[Path, str]:
    """:func:`resolve_store`, once a linked store is known to be readable. Raises StoreLinkError."""
    try:
        folder, source = resolve_store(root)
    except (OSError, ValueError) as exc:
        raise StoreLinkError(f"cannot read the link {STORE_LINK.as_posix()}: {exc}") from exc
    if source and (problem := _catalog_problem(folder)):
        raise StoreLinkError(f"{describe(folder, source)}: {problem}")
    return folder, source


def linked_elsewhere(root: Path) -> tuple[Path, str] | None:
    """The linked store when it is another folder than *root*; None without a usable link."""
    try:
        folder, source = resolve_store(root)
    except (OSError, ValueError):
        return None
    return (folder, source) if source and folder != Path(root).resolve() else None


def saved_here_note(root: Path) -> str:
    """For a command that wrote to *root* while reads go to a linked store; '' otherwise."""
    other = linked_elsewhere(root)
    return f"saved in this repository, not in the {describe(*other)}; add --path {shlex.quote(other[0].as_posix())} to save there" if other else ""


def not_found(root: Path, obs_id: str) -> str:
    """Error text of a write command, which looks only in *root*: names the linked store and the ``--path`` for it."""
    text = f"'{obs_id}' not found"
    if other := linked_elsewhere(root):
        text += f" in {Path(root).as_posix()}. Write commands do not follow the {describe(*other)}; add --path {shlex.quote(other[0].as_posix())}"
    return text
