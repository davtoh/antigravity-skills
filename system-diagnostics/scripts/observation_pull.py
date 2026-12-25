#!/usr/bin/env python3
"""`observations pull`: import observations from a running app's Wire Contract v1 routes.

Atomic: every fetch completes before the single catalog save, so any failure writes nothing.
Stdlib `urllib` only; redirects are never followed (a redirect could leave loopback).
"""

import json
from pathlib import Path
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

import observation_choice
import observation_identity
import observation_merge as merge
import observation_revisions
import observation_site
import observation_store as store
import observation_token

BASE_PATH = "/api/diagnostics"
CONTRACT_VERSION = 1
LOOPBACK = ("127.0.0.1", "::1", "localhost")
MAX_BODY = 2 * 1024 * 1024
Choices = dict[str, tuple[str, str]]  # local ID -> (ours|theirs|both, version)
Pair = tuple[dict[str, Any], dict[str, Any], str]  # local entry, remote record, ID at the source


class PullError(Exception):
    """Network or contract failure (CLI exit 1, nothing written)."""


class PullUsageError(Exception):
    """Refused before any request (CLI exit 2)."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: D401
        return None


def api_base(url: str) -> str:
    base = url.rstrip("/")
    return base if base.endswith(BASE_PATH) else base + BASE_PATH


def check_url(url: str, allow_remote: bool) -> str | None:
    """Validate scheme and host; return a warning when a remote host is allowed."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PullUsageError(f"--url must be http(s)://host[:port], got {url!r}")
    if parts.hostname in LOOPBACK:
        return None
    if not allow_remote:
        raise PullUsageError(f"refusing non-loopback host {parts.hostname!r}; pass --allow-remote to override")
    return f"WARNING: pulling debug data from non-loopback host {parts.hostname!r}"


def get_json(url: str, timeout: float, token: str | None = None) -> tuple[dict[str, Any], dict[str, str]]:
    """GET `url`; return (parsed JSON object, headers). Raises PullError on any failure."""
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers={"Accept": "application/json", **observation_token.client_headers(token)})
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(MAX_BODY + 1)
            headers = {k.lower(): v for k, v in resp.headers.items()}
    except urllib.error.HTTPError as exc:
        exc.close()
        hint = f" ({observation_token.DENIED})" if exc.code == 401 else ""
        raise PullError(f"{url} answered HTTP {exc.code}{hint}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise PullError(f"cannot reach {url}: {getattr(exc, 'reason', exc)}") from exc
    if len(raw) > MAX_BODY:
        raise PullError(f"{url} response exceeds {MAX_BODY} bytes")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PullError(f"{url} did not return JSON") from exc
    if not isinstance(data, dict):
        raise PullError(f"{url} did not return a JSON object")
    return data, headers


def preflight(base: str, timeout: float) -> None:
    health, headers = get_json(base + "/health", timeout)
    version = health.get("contract_version")
    if version != CONTRACT_VERSION or headers.get("x-diagnostics-contract") != str(CONTRACT_VERSION):
        raise PullError(f"contract mismatch: expected {CONTRACT_VERSION}, app reports {version!r}")
    if health.get("enabled") is not True:
        raise PullError("app reports diagnostics disabled")


def _merge_one(
    catalog: dict[str, Any], item: dict[str, Any], url: str, timeout: float, token: str | None, claimed: set[int],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Fetch the item when needed and merge it. Returns (outcome, local entry, remote record) and claims the entry."""
    outcome, remote = "unchanged", item
    if merge.needs_fetch(catalog, item, claimed):
        remote, _ = get_json(f"{api_base(url)}/observations/{urllib.parse.quote(str(item['id']))}", timeout, token)
        try:
            outcome = merge.merge_remote(catalog, remote, url, claimed)
        except ValueError as exc:
            raise PullError(f"invalid remote entry {item['id']}: {exc}") from exc
    entries = catalog["observations"]
    idx = len(entries) - 1 if outcome == "new" else observation_identity.match_index(entries, remote, claimed)
    if idx is None:
        raise PullError(f"remote entry {item['id']} changed while it was being pulled; run pull again")
    claimed.add(idx)
    return outcome, entries[idx], remote


def _check_choices(choices: Choices, conflicts: list[dict[str, Any]]) -> None:
    """Every answer must be about a pair that is in conflict now, exactly as it was shown."""
    current: dict[str, list[str]] = {}
    for c in conflicts:  # a malformed source can repeat a uid, so one entry may face two wordings
        current.setdefault(c["id"], []).append(c["version"])
    for key, (_, version) in choices.items():
        if key not in current:
            raise PullError(f"{key} has no undecided wording in this pull")
        if version not in current[key]:
            raise PullError(f"{key} changed here or at the source since it was shown (now @{', @'.join(current[key])}); look at it again")


def _settle(
    catalog: dict[str, Any], undecided: list[Pair], choices: Choices, url: str, id_map: dict[str, str], fresh: list[dict[str, Any]],
) -> dict[str, Any]:
    """Apply the answers, relink new entries and report what is still undecided."""
    views = [observation_choice.view(*pair) for pair in undecided]
    _check_choices(choices, views)
    resolved, twins, open_pairs = [], [], []
    for (local, remote, _), shown in zip(undecided, views):
        choice, version = choices.get(shown["id"], ("", ""))
        if version != shown["version"]:
            open_pairs.append(shown)
            continue
        resolved.append({"id": shown["id"], "choice": choice})
        if added := observation_choice.apply(catalog, local, remote, choice, url):
            fresh.append(added)
            twins.append((local, added))
    dropped = merge.relink(fresh, id_map)
    for pair in twins:
        observation_choice.link(*pair)
    return {"conflicts": open_pairs, "resolved": resolved, "dropped_links": dropped}


def _merge_items(
    catalog: dict[str, Any], items: list[Any], url: str, timeout: float, token: str | None, choices: Choices,
) -> tuple[dict[str, Any], bool]:
    """Fetch and merge each listed item, then settle undecided pairs and links. Returns (counts, catalog changed)."""
    counts: dict[str, Any] = {"new": 0, "updated": 0, "unchanged": 0}
    id_map: dict[str, str] = {}
    fresh: list[dict[str, Any]] = []
    undecided: list[Pair] = []
    claimed: set[int] = set()
    noted = False
    if any(not isinstance(item, dict) or not item.get("id") for item in items):
        raise PullError("remote /observations entry missing 'id'")
    for item in observation_identity.uid_matches_first(catalog["observations"], items):
        source_id = observation_identity.obs_id(item)
        outcome, local, remote = _merge_one(catalog, item, url, timeout, token, claimed)
        counts[outcome] += 1
        state = observation_revisions.compare(local, remote)
        if state == "conflict":
            undecided.append((local, remote, source_id))
        elif state == "join":
            observation_revisions.follow(local, remote)
            noted = True
        noted |= observation_identity.adopt_uid(local, remote)
        noted |= observation_site.adopt(local, remote)
        observation_identity.map_id(id_map, source_id, local["id"])
        if outcome == "new":
            fresh.append(local)
    counts.update(_settle(catalog, undecided, choices, url, id_map, fresh))
    return counts, bool(counts["new"] or counts["updated"] or counts["resolved"] or noted)


def _check_project(listing: dict[str, Any], project: str) -> None:
    """An older source ignores the filter and would send every project; an unknown name would look like an empty one."""
    rows = listing.get("projects")
    if not isinstance(rows, list):
        raise PullError("the source is older than --project and would send everything; update it, or pull without --project")
    names = [str(r.get("name")) for r in rows if isinstance(r, dict)]
    if project.strip().lower() not in (n.lower() for n in names):
        raise PullError(f"the source has no project {project!r}; it has: {', '.join(names)}")


def pull(
    ws: Path, url: str, status: str = "all", kind: str | None = None, timeout: float = 10.0, token: str | None = None,
    choices: Choices | None = None, dry_run: bool = False, project: str = "",
) -> dict[str, Any]:
    """Fetch and merge; one atomic save at the end (none with `dry_run`).

    Returns counts, `conflicts` (undecided pairs, left as they are), `resolved`, `dropped_links` and `truncated`.
    `project` is one that the source knows; its filter runs there. `choices` maps a local ID to (ours|theirs|both, version listed in `conflicts`).
    """
    base = api_base(url)
    preflight(base, timeout)
    query = {"status": status, "limit": "200"}
    if kind:
        query["kind"] = kind
    if project:
        query["project"] = project
    listing, _ = get_json(base + "/observations?" + urllib.parse.urlencode(query), timeout, token)
    if project:
        _check_project(listing, project)
    catalog = store.load_catalog(ws)
    items = listing.get("observations")
    if items is None:
        items = []
    if not isinstance(items, list):
        raise PullError("remote /observations returned non-list 'observations'")
    counts, changed = _merge_items(catalog, items, url, timeout, token, choices or {})
    if changed and not dry_run:
        store.save_catalog(ws, catalog)
    counts["truncated"] = bool(listing.get("truncated"))
    return counts
