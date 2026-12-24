#!/usr/bin/env python3
"""`diagnose.py observations projects`: list the projects, give sites a project, label entries (OBS-055)."""

import json
import shlex
import sys
from pathlib import Path
from typing import Any

import observation_link as store_link
import observation_projects as projects
import observation_queries as queries
import observation_store as store
from observation_site import clean_site, site_of

ACTIONS = ["projects"]


def add_flags(p: Any) -> None:
    p.add_argument("--project", default=None, help="projects: name to give (Unsorted removes it); list: only this project")
    p.add_argument("--site", action="append", default=None, help="projects: site that belongs to --project, e.g. http://localhost:3000 (repeatable)")
    p.add_argument("--search", default="", help="list: text in the ID, message, page or selectors")


def filtered(ws: Path, a: Any, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """`list` with --project, --page and --search. ValueError for a project the store does not have."""
    if not (a.project or a.page or a.search):
        return entries
    if a.project:
        rules = projects.load_rules(ws)
        names = projects.known_names(store.load_catalog(ws)["observations"], rules)
        if projects.clean_name(a.project, names) not in (*names, projects.UNSORTED):
            raise ValueError(f"no project {a.project!r}; known: {', '.join([*names, projects.UNSORTED])}")
    return projects.narrow(ws, entries, project=a.project or "", page=a.page, text=a.search)[0]


def _err(msg: str, code: int = 2) -> int:
    print(f"[diagnose observations projects] Error: {msg}", file=sys.stderr, flush=True)
    return code


def _overview(entries: list[dict[str, Any]], rules: dict[str, str]) -> dict[str, Any]:
    rows = []
    for name in [*projects.known_names(entries, rules), projects.UNSORTED]:
        mine = [e for e in entries if projects.project_of(e, rules) == name]
        rows.append({"name": name, "active": sum(e["status"] in store.ACTIVE_STATUSES for e in mine), "total": len(mine)})
    sites = [site_of(e) for e in entries if projects.project_of(e, rules) == projects.UNSORTED]
    return {"projects": rows, "rules": rules, "unsorted_sites": {s: sites.count(s) for s in sorted(set(sites))}}


def _render_overview(data: dict[str, Any]) -> str:
    lines = []
    for row in data["projects"]:
        lines.append(f"{row['name']}: {row['active']} active, {row['total']} in all")
        lines += [f"  {site}" for site, name in data["rules"].items() if name == row["name"]]
    lines += [f"  no rule for {site}: {n}" if site else f"  no site: {n}" for site, n in data["unsorted_sites"].items()]
    return "\n".join(lines)


def _plan_sites(entries: list[dict[str, Any]], rules: dict[str, str], name: str, raw_sites: list[str]) -> list[dict[str, Any]]:
    changes = []
    for raw in raw_sites:
        site = clean_site(raw)
        if not site:
            raise ValueError(f"{raw!r} is not a site such as http://localhost:3000")
        here = [e for e in entries if site_of(e) == site]
        own = sum(bool(e.get("project")) for e in here)
        old = rules.get(site, projects.UNSORTED)
        if old != name:
            changes.append({"site": site, "from": old, "to": name, "entries": len(here) - own, "own_label": own})
    return changes


def _pick(catalog: dict[str, Any], ids: list[str], page: str) -> list[dict[str, Any]]:
    """The entries named by ID or page; KeyError names the first that does not exist."""
    if ids:
        found = [(i, queries.find_entry(catalog, i)) for i in ids]
        if missing := [i for i, e in found if e is None]:
            raise KeyError(missing[0])
        return [e for _, e in found if e is not None]
    return [e for e in catalog["observations"] if queries.page_key(e.get("page_path")) == page]


def _label(entries: list[dict[str, Any]], rules: dict[str, str], name: str) -> list[dict[str, Any]]:
    """Label *entries* in memory and return what changed; Unsorted takes the label off, so the rule counts again."""
    changes = []
    for e in entries:
        old, had = projects.project_of(e, rules), e.get("project")
        e.pop("project", None)
        if name != projects.UNSORTED:
            e["project"] = name
        if had != e.get("project"):
            changes.append({"id": e["id"], "from": old, "to": projects.project_of(e, rules)})
    return changes


def _render_changes(sites: list[dict[str, Any]], labels: list[dict[str, Any]], applied: bool) -> str:
    lines = []
    for c in sites:
        own = f"; {c['own_label']} with its own label stay" if c["own_label"] else ""
        lines.append(f"{c['site']}: {c['from']} -> {c['to']} ({c['entries']} entries{own})")
    groups: dict[str, list[str]] = {}
    for c in labels:
        groups.setdefault(f"{c['from']} -> {c['to']}", []).append(c["id"])
    lines += [f"{move}: {', '.join(ids)}" for move, ids in groups.items()]
    if not lines:
        return "Nothing to change."
    return "\n".join([*lines, "Saved." if applied else "Nothing was written. Repeat with --apply to save this."])


def _change(ws: Path, a: Any, ids: list[str]) -> int:
    catalog, rules = store.load_catalog(ws), projects.load_rules(ws)
    entries = catalog["observations"]
    name = projects.clean_name(a.project, projects.known_names(entries, rules))
    sites = _plan_sites(entries, rules, name, a.site or [])
    labels = [] if a.site else _label(_pick(catalog, ids, a.page), rules, name)
    if a.apply and sites:
        moved = {c["site"] for c in sites}
        kept = {s: n for s, n in rules.items() if s not in moved}
        projects.save_rules(ws, kept if name == projects.UNSORTED else {**kept, **dict.fromkeys(moved, name)})
    if a.apply and labels:
        store.save_catalog(ws, catalog)
    applied = bool(a.apply and (sites or labels))
    print(json.dumps({"applied": applied, "sites": sites, "entries": labels}, indent=2, ensure_ascii=False) if a.json
          else _render_changes(sites, labels, applied))
    return 0


def _usage_problem(a: Any, ids: list[str]) -> str:
    targets = sum(map(bool, (a.site, ids, a.page)))
    if not a.project:
        return "--project is required with --site, --page, --apply or IDs" if targets or a.apply else ""
    return "" if targets == 1 else "use --project with one of: --site, --page, or observation IDs"


def _projects(ws: Path, a: Any) -> int:
    ids = [t.strip() for raw in [*(a.obs_id or []), *a.obs_ids] for t in raw.split(",") if t.strip()]
    if problem := _usage_problem(a, ids):
        return _err(problem)
    if not a.path:
        folder, source = store_link.open_store(ws)
        if source and folder != ws and a.apply:
            return _err(f"--apply does not follow the {store_link.describe(folder, source)}; add --path {shlex.quote(folder.as_posix())}")
        if source:  # with --json stdout stays plain
            print(store_link.describe(folder, source), file=sys.stderr if a.json else sys.stdout, flush=True)
        ws = folder
    try:
        if a.project:
            return _change(ws, a, ids)
        data = _overview(store.load_catalog(ws)["observations"], projects.load_rules(ws))
    except KeyError as exc:
        return _err(f"{exc.args[0]!r} not found; nothing was written", 1)
    except ValueError as exc:
        return _err(str(exc))
    print(json.dumps(data, indent=2, ensure_ascii=False) if a.json else _render_overview(data))
    return 0


HANDLERS = {"projects": _projects}
