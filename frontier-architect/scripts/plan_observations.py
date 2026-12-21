#!/usr/bin/env python3
"""Observation gate of ``plan_engine advance``: which HUD observations a milestone cites and are still open.

The observation store is often another folder than the repository that holds the plan, so it can be linked:
``FRONTIER_OBS_STORE``, then the one-line file ``.diagnostics/observation_store``, then the repository itself.
A linked store that cannot be read is reported, never replaced by the local one: the same OBS number may mean
something else there. Nothing here blocks ``advance``.
"""

from pathlib import Path
from typing import Any, NamedTuple
import json
import os
import re
import shlex

from plan_milestone_verify import diagnose_command

STORE_ENV = "FRONTIER_OBS_STORE"
STORE_LINK = Path(".diagnostics") / "observation_store"
_CATALOG = Path(".diagnostics") / "observation_catalog.json"
_OBS_ID_RE = re.compile(r"\bOBS-\d+\b", re.IGNORECASE)
_ACTIVE_STATUSES = ("open", "triaged", "in_progress")
_MILESTONE_HDR_RE = re.compile(r"^#{2,4}\s+(?:Milestone|Phase|Step)\s+(\d+)\b", re.IGNORECASE)
_MAX_COMMANDS = 5


class ObservationGate(NamedTuple):
    """Cited IDs still active in the store, or the cited IDs nobody could check and why (``problem``)."""

    unresolved: tuple[str, ...] = ()
    store: str = "."  # as typed after --path from the repository root
    command: str = "diagnose.py"
    unchecked: tuple[str, ...] = ()
    problem: str = ""


def _read_store_link(link: Path) -> str:
    """Return the first non-empty, non-comment line from a `.diagnostics/observation_store` link file."""
    for raw_line in link.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            return line
    return ""


def resolve_store(root: Path) -> tuple[Path, str]:
    """``(store folder, where the link came from)``; the source is '' for the repository itself. May raise OSError/ValueError."""
    link = Path(root) / STORE_LINK
    target, source = os.getenv(STORE_ENV, "").strip(), STORE_ENV
    if not target and link.is_file():
        target, source = _read_store_link(link), STORE_LINK.as_posix()
    if not target:
        return Path(root), ""
    return (Path(root) / os.path.expanduser(target)).resolve(), source


def _milestone_text(raw_text: str, target_idx: int) -> str:
    """Return raw markdown lines belonging to *target_idx* (or full text if headers absent)."""
    capturing, out = False, []
    for line in raw_text.splitlines():
        if m := _MILESTONE_HDR_RE.match(line.strip()):
            capturing = int(m.group(1)) == target_idx
        if capturing:
            out.append(line)
    return "\n".join(out) if out else raw_text


def _cited_ids(plan_path: Path, target_idx: int, whole_plan: bool) -> set[str]:
    try:
        raw = Path(plan_path).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return set()
    return {m.upper() for m in _OBS_ID_RE.findall(raw if whole_plan else _milestone_text(raw, target_idx))}


def _statuses(store: Path) -> dict[str, Any]:
    """`{ID: status}` of the store's catalog. Raises OSError or ValueError when it cannot be read."""
    catalog: Any = json.loads((store / _CATALOG).read_text(encoding="utf-8"))
    entries = catalog.get("observations") if isinstance(catalog, dict) else None
    if not isinstance(entries, list):
        raise ValueError("observation_catalog.json has an unexpected shape")
    return {str(e.get("id") or "").upper(): e.get("status") for e in entries if isinstance(e, dict)}


def find_unresolved_observations(
    root: Path, plan_path: Path, target_idx: int, is_plan_completed: bool = False,
) -> ObservationGate:
    """Check the observations cited by the milestone (by the whole plan once it is completed) against the linked store."""
    cited = _cited_ids(plan_path, target_idx, is_plan_completed)
    if not cited:
        return ObservationGate()
    shown = STORE_LINK.as_posix()
    try:
        store, source = resolve_store(root)
        if not source and not (store / _CATALOG).is_file():
            return ObservationGate()  # this repository keeps no observations and links to none
        shown = f"{store.as_posix()} (from {source})" if source else "this repository"
        statuses = _statuses(store)
        if source and not cited & statuses.keys():
            raise ValueError("none of the cited observations is in it, so it may be the wrong store")
    except FileNotFoundError:
        return ObservationGate(unchecked=tuple(sorted(cited)), problem=f"{shown} has no {_CATALOG.as_posix()}")
    except (OSError, ValueError) as exc:
        return ObservationGate(unchecked=tuple(sorted(cited)), problem=f"{shown}: {exc}")
    path = shlex.quote(store.as_posix()) if source else "."
    return ObservationGate(tuple(sorted(i for i in cited if statuses.get(i) in _ACTIVE_STATUSES)), path, diagnose_command(root))


def print_observation_gate(gate: ObservationGate | None, slug: str, target_idx: int) -> None:
    """Banner with paste-ready resolve commands, or the reason the cited observations could not be checked."""
    if gate is None or not (gate.unresolved or gate.problem):
        return
    print("=" * 72)
    if gate.problem:
        print(f"[plan_engine] OBSERVATION STORE NOT READ: {gate.problem}")
        print(f"  Not checked: {', '.join(gate.unchecked)}. Store order: {STORE_ENV}, {STORE_LINK.as_posix()}, this repository.")
    else:
        print(f"[plan_engine] OBSERVATION WARNING: Unresolved active observation(s): {', '.join(gate.unresolved)}")
        print("  Close each verified observation before sign-off:")
        for obs_id in gate.unresolved[:_MAX_COMMANDS]:
            print(f'    {gate.command} observations resolve --id {obs_id} --resolution "<summary>" --plan {slug} --milestone M{target_idx} --path {gate.store}')
        if (extra := len(gate.unresolved) - _MAX_COMMANDS) > 0:
            print(f"    ... and {extra} more (run `{gate.command} observations list --path {gate.store}`).")
    print("=" * 72)
