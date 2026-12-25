#!/usr/bin/env python3
"""Which project an observation belongs to (OBS-055), and the list filters that need it (OBS-056).

A rule gives a site its project; a project can have many sites. An entry can carry its own label, which wins over the
rule. Everything else is Unsorted. The project is worked out when read, so changing a rule moves every entry of that
site. Rules live in the store's `.diagnostics/`. Python standard library only.
"""

import json
import os
from pathlib import Path
from typing import Any, Iterable

import observation_queries as queries
from observation_site import clean_site, site_of

RULES_NAME = "observation_projects.json"
UNSORTED = "Unsorted"
CURRENT = "@site"  # as a filter: the project of the site that the request names
MAX_NAME = 60


class RulesError(ValueError):
    """The rules file cannot be read; it is never overwritten then."""


def clean_name(value: Any, known: Iterable[str] = ()) -> str:
    """A project name with single spaces, in the spelling of a *known* one; ValueError when it cannot be used."""
    name = " ".join(value.split()) if isinstance(value, str) else ""
    if not name or len(name) > MAX_NAME or not name.isprintable():
        raise ValueError(f"a project name needs 1 to {MAX_NAME} printable characters")
    if name.lower() == "all" or name.startswith("@"):
        raise ValueError(f"{name!r} is reserved; choose another project name")
    return next((k for k in (UNSORTED, *known) if k.lower() == name.lower()), name)


def _rules_path(workspace: Path) -> Path:
    return Path(workspace) / ".diagnostics" / RULES_NAME


def load_rules(workspace: Path) -> dict[str, str]:
    """`{site: project}`; {} without a file. Raises RulesError."""
    path = _rules_path(workspace)
    try:
        rules = json.loads(path.read_text(encoding="utf-8"))["rules"]
        out = {clean_site(site): clean_name(name) for site, name in rules.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RulesError(f"cannot read {RULES_NAME}: {exc}") from exc
    if "" in out:
        raise RulesError(f"cannot read {RULES_NAME}: a rule does not name a site such as https://host.example.test")
    return out


def save_rules(workspace: Path, rules: dict[str, str]) -> None:
    path = _rules_path(workspace)
    tmp = path.with_suffix(".tmp")
    text = json.dumps({"schema": 1, "rules": dict(sorted(rules.items()))}, indent=2, ensure_ascii=False)
    tmp.write_text(text + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def project_of(entry: dict[str, Any], rules: dict[str, str]) -> str:
    return str(entry.get("project") or "") or rules.get(site_of(entry), UNSORTED)


def known_names(entries: Iterable[dict[str, Any]], rules: dict[str, str]) -> list[str]:
    """Every project in use, by name, without Unsorted."""
    names = {project_of(e, rules) for e in entries} | set(rules.values())
    return sorted(names - {UNSORTED}, key=str.lower)


def known_project(workspace: Path, entries: Iterable[dict[str, Any]], name: str) -> str:
    """*name* in the spelling of the store; ValueError that lists the known ones when it does not have it."""
    names = [*known_names(entries, load_rules(workspace)), UNSORTED]
    if (found := clean_name(name, names)) not in names:
        raise ValueError(f"no project {name!r}; known: {', '.join(names)}")
    return found


def _counts(entries: list[dict[str, Any]], rules: dict[str, str]) -> list[dict[str, Any]]:
    names = [*known_names(entries, rules), UNSORTED]
    return [{"name": n, "count": sum(e["project"] == n for e in entries)} for n in names]


def _wanted(project: str, site: str, rules: dict[str, str], names: list[str]) -> str:
    """The filter in the spelling of the store; '' for every project."""
    if project == CURRENT:
        return rules.get(clean_site(site), "")
    return next((n for n in names if n.lower() == project.strip().lower()), project.strip())


def narrow(workspace: Path, entries: list[dict[str, Any]], project: str = "", site: str = "", page: str = "",
           text: str = "") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The entries that match, each with its `project`, and what a client needs to offer the other choices."""
    info: dict[str, Any] = {}
    try:
        rules = load_rules(workspace)
    except RulesError as exc:  # a list without projects is better than no list
        rules, info["projects_error"] = {}, str(exc)
    found = [{**e, "project": project_of(e, rules)} for e in entries]
    info["projects"] = _counts(found, rules)
    info["project"] = _wanted(project, site, rules, [p["name"] for p in info["projects"]])
    if info["project"]:
        found = [e for e in found if e["project"] == info["project"]]
    info["pages"] = sorted({queries.page_key(e.get("page_path")) for e in found})
    if page:
        found = [e for e in found if queries.page_key(e.get("page_path")) == page]
    return [e for e in found if queries.matches_text(e, text)], info
