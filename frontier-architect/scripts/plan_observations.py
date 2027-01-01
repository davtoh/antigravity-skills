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
OBS_ID_RE = re.compile(r"\bOBS-\d+\b", re.IGNORECASE)
_OBS_ID_RE = OBS_ID_RE
_ACTIVE_STATUSES = ("open", "triaged", "in_progress")
_MILESTONE_HDR_RE = re.compile(r"^#{2,4}\s+(?:Milestone|Phase|Step)\s+(\d+)\b", re.IGNORECASE)
_MAX_COMMANDS = 5


class ObservationGate(NamedTuple):
    """Cited IDs still active in the store, unverified hint IDs, or why the store could not be read."""

    unresolved: tuple[str, ...] = ()
    store: str = "."  # as typed after --path from the repository root
    command: str = "diagnose.py"
    unchecked: tuple[str, ...] = ()
    problem: str = ""
    hint_ids: tuple[str, ...] = ()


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
    root: Path, plan_path: Path, target_idx: int, is_plan_completed: bool = False, note: str | None = None,
) -> ObservationGate:
    """Check the observations cited by the milestone/note (whole plan when completed) against the linked store."""
    plan_cited = _cited_ids(plan_path, target_idx, is_plan_completed)
    note_cited = {m.upper() for m in OBS_ID_RE.findall(note or "")}
    cited = plan_cited | note_cited
    if not cited:
        return ObservationGate()
    cmd = diagnose_command(root)
    shown = STORE_LINK.as_posix()
    try:
        store, source = resolve_store(root)
        if not source and not (store / _CATALOG).is_file():
            return ObservationGate(command=cmd, hint_ids=tuple(sorted(cited)))
        shown = f"{store.as_posix()} (from {source})" if source else "this repository"
        statuses = _statuses(store)
        if source and plan_cited and not plan_cited & statuses.keys():
            raise ValueError("none of the cited observations is in it, so it may be the wrong store")
    except FileNotFoundError:
        return ObservationGate(command=cmd, unchecked=tuple(sorted(cited)), problem=f"{shown} has no {_CATALOG.as_posix()}")
    except (OSError, ValueError) as exc:
        return ObservationGate(command=cmd, unchecked=tuple(sorted(cited)), problem=f"{shown}: {exc}")
    path = shlex.quote(store.as_posix()) if source else "."
    unresolved = tuple(sorted(i for i in cited if statuses.get(i) in _ACTIVE_STATUSES))
    hint_ids = tuple(sorted(i for i in cited if i not in statuses))
    return ObservationGate(unresolved, path, cmd, hint_ids=hint_ids)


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
