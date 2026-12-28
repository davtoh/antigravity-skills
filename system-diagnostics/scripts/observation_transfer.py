#!/usr/bin/env python3
"""What goes into an export (OBS-057): a project, a page or chosen IDs, else everything.

A choice that is unknown or matches nothing is an error, never an empty or a full file. Site and project names can
identify a client, so they are left out unless asked. Python standard library only.
"""

from pathlib import Path
from typing import Any, Iterable

import observation_projects as projects
import observation_queries as queries
import observation_store as store


def _by_id(entries: list[dict[str, Any]], ids: Iterable[str]) -> list[dict[str, Any]]:
    found = [(key, queries.find_entry({"observations": entries}, key)) for key in ids]
    if missing := [key for key, entry in found if entry is None]:
        raise ValueError(f"not found: {', '.join(missing)}")
    return [entry for _, entry in found if entry is not None]


def _by_filter(workspace: Path, entries: list[dict[str, Any]], project: str, page: str) -> list[dict[str, Any]]:
    if project:
        project = projects.known_project(workspace, store.load_catalog(workspace)["observations"], project)
    found = projects.narrow(workspace, entries, project=project, page=page)[0]
    if not found:
        raise ValueError("no observation matches the chosen project, page and status")
    return found


def export_bundle(
    workspace: Path, status: str = "all", kind: str | None = None, include_site: bool = False,
    project: str = "", page: str = "", ids: Iterable[str] = (),
) -> dict[str, Any]:
    """The export file. ValueError for a choice that cannot be met, or an unreadable rules file when projects are needed."""
    ids = list(ids)
    if ids and (project or page):
        raise ValueError("choose IDs, or a project and page, not both")
    entries = store.list_observations(workspace, status=status, limit=0, kind=kind)
    if ids:
        entries = _by_id(entries, ids)
    elif project or page:
        entries = _by_filter(workspace, entries, project, page)
    bundle = store.export_observations(workspace, status, kind, include_site, {e["id"] for e in entries})
    if include_site:
        rules = projects.load_rules(workspace)
        for entry in bundle["observations"]:
            entry["project"] = projects.project_of(entry, rules)
            if entry["project"] == projects.UNSORTED:
                del entry["project"]
    return bundle
