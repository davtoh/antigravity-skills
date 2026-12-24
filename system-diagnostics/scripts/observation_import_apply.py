#!/usr/bin/env python3
"""Merge an import bundle into the local entries: counts per project, picked projects only, labels of new entries (OBS-057).

An entry that is already here counts under its project here. A new one counts under the rule of its site, else the
name in the file, else Unsorted. Python standard library only.
"""

from pathlib import Path
from typing import Any, Callable, Collection

import observation_fields as fields
import observation_identity
import observation_projects as projects
import observation_queries
import observation_revisions
import observation_site

Counts = dict[str, Any]
Placed = tuple[dict[str, Any], dict[str, Any], str, str]  # entry, candidate, source ID, project
OUTCOMES = ("imported", "updated", "skipped")


class _Groups:
    """The project of every candidate, and whether the caller picked it."""

    def __init__(self, entries: list[dict[str, Any]], rules: dict[str, str], only: Collection[str]) -> None:
        self.rules, self.names = rules, projects.known_names(entries, rules)
        self.only = {name.strip().lower() for name in only}
        self.seen: list[str] = []

    def _label(self, cand: dict[str, Any]) -> None:
        """Keep the file's name only when no rule here covers the site and the name can be used."""
        given = cand.pop("project", None)
        if observation_site.site_of(cand) in self.rules:
            return
        try:
            name = projects.clean_name(given, self.names)
        except ValueError:
            return
        if name != projects.UNSORTED:
            cand["project"] = name
            if name not in self.names:
                self.names.append(name)

    def of(self, entry: dict[str, Any] | None, cand: dict[str, Any]) -> str:
        if entry is None:
            self._label(cand)
        name = projects.project_of(cand if entry is None else entry, self.rules)
        if name not in self.seen:
            self.seen.append(name)
        return name

    def picked(self, name: str) -> bool:
        return not self.only or name.lower() in self.only

    def check(self) -> None:
        if missing := sorted(self.only - {name.lower() for name in self.seen}):
            raise ValueError(f"the file has nothing for project {', '.join(missing)}; it has: {', '.join(self.seen) or 'no observations'}")

    def rows(self) -> dict[str, Counts]:
        """An empty count for each picked project, by name, Unsorted last."""
        names = sorted(filter(self.picked, self.seen), key=lambda n: (n == projects.UNSORTED, n.lower()))
        return {name: {"name": name, **dict.fromkeys(OUTCOMES, 0)} for name in names}


def _place(
    entries: list[dict[str, Any]], candidates: list[dict[str, Any]], allocate_id: Callable[[], str], groups: _Groups,
) -> tuple[list[Placed], dict[str, str]]:
    """Match or append every picked candidate; return the rows and the source-to-local ID map.

    One that is not picked still claims its match, so a picked one never merges into an entry that is not its own.
    """
    placed: list[Placed] = []
    id_map: dict[str, str] = {}
    claimed: set[int] = set()
    for cand in observation_identity.uid_matches_first(entries, candidates):
        source_id = observation_identity.obs_id(cand)
        idx = observation_identity.match_index(entries, cand, claimed)
        project = groups.of(None if idx is None else entries[idx], cand)
        if idx is None:
            if not groups.picked(project):
                continue
            cand["id"] = allocate_id()
            cand["uid"] = cand.get("uid") or observation_identity.new_uid()
            cand["origin_id"] = source_id
            entries.append(cand)
            idx = len(entries) - 1
        claimed.add(idx)
        observation_identity.map_id(id_map, source_id, entries[idx]["id"])
        if groups.picked(project):
            placed.append((entries[idx], cand, source_id, project))
    return placed, id_map


def _merge(entry: dict[str, Any], cand: dict[str, Any], now: str) -> tuple[str, bool]:
    """Merge into an entry that was here; return (outcome, whether anything else changed)."""
    noted = observation_identity.adopt_uid(entry, cand)
    noted |= observation_site.adopt(entry, cand)
    before = observation_revisions.snapshot(entry)
    outcome = "updated" if fields.merge_imported_entry(entry, cand, now) else "skipped"
    return outcome, observation_revisions.after_import(entry, before, cand) or noted


def apply_import_candidates(
    entries: list[dict[str, Any]], candidates: list[dict[str, Any]], allocate_id: Callable[[], str], now: str,
    rules: dict[str, str] | None = None, only: Collection[str] = (),
) -> tuple[Counts, bool]:
    """Merge or append the candidates of the projects in *only* (all when empty); return (counts, whether entries changed).

    ValueError when *only* names a project that no candidate belongs to; *entries* must not be saved then.
    """
    groups = _Groups(entries, rules or {}, only)
    placed, id_map = _place(entries, candidates, allocate_id, groups)
    groups.check()
    rows, dropped_links, noted = groups.rows(), [], False
    for entry, cand, source_id, project in placed:
        current = [] if entry is cand else entry.get("related_ids") or []
        links, dropped = observation_identity.remap_links(
            cand.get("related_ids") or [], id_map, entry["id"],
            source_id if observation_identity.same_record(entry, cand) else "", current)
        cand["related_ids"] = links[:fields.MAX_RELATED]
        dropped_links += dropped
        outcome, changed = ("imported", False) if entry is cand else _merge(entry, cand, now)
        rows[project][outcome] += 1
        noted |= changed
    totals = {key: sum(row[key] for row in rows.values()) for key in OUTCOMES}
    counts = {**totals, "dropped_links": dropped_links, "projects": list(rows.values())}
    return counts, bool(totals["imported"] or totals["updated"] or noted)


def run(workspace: Path, catalog: dict[str, Any], candidates: list[dict[str, Any]], now: str, only: Collection[str]) -> tuple[Counts, bool]:
    """Apply to *catalog* in memory with the project rules of *workspace*; return (the route's answer, whether it changed)."""
    counts, changed = apply_import_candidates(
        catalog["observations"], candidates, lambda: observation_queries.allocate_id(catalog), now, projects.load_rules(workspace), only)
    return {"schema": 1, **counts, "total": len(catalog["observations"])}, changed
