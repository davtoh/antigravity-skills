#!/usr/bin/env python3
"""A person's answer when pull cannot prove which side is newer: ours, theirs or both.

Python standard library only.
"""

import copy
import hashlib
import json
from typing import Any

import observation_fields
import observation_identity
import observation_merge as merge
import observation_revisions as revs
import observation_store as store

CHOICES = ("ours", "theirs", "both")
_SHOWN = ("kind", "page_path", "message")


def _side(entry: dict[str, Any]) -> dict[str, Any]:
    elements = [e for e in entry.get("elements") or [] if isinstance(e, dict)]
    selectors = [str(e.get("selector") or "") for e in elements] or [s for s in [str(entry.get("selector") or "")] if s]
    return {**{k: str(entry.get(k) or "") for k in _SHOWN}, "elements": selectors}


def _version(local: dict[str, Any], remote: dict[str, Any]) -> str:
    """Names this exact pair, so an answer never applies to a wording nobody has seen."""
    basis = [part for e in (local, remote) for part in (revs.revisions(e)[-1], revs.wording_key(e))]
    return hashlib.sha256(json.dumps(basis).encode("utf-8")).hexdigest()[:8]


def view(local: dict[str, Any], remote: dict[str, Any], source_id: str) -> dict[str, Any]:
    """Both sides of an undecided pair, as listed in `conflicts`."""
    return {"id": local["id"], "source_id": source_id, "version": _version(local, remote),
            "ours": _side(local), "theirs": _side(remote)}


def quoted(text: str) -> str:
    """Text from a source, safe to print: control and direction characters are escaped."""
    return '"' + "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text) + '"'


def describe(pair: dict[str, Any]) -> list[str]:
    """Lines that show what differs between the two sides."""
    ours, theirs = pair["ours"], pair["theirs"]
    out = [f"{pair['id']} differs from the source (its {pair['source_id']}), and the history does not show which is newer:"]
    for field in ours:
        if ours[field] != theirs[field] or field == "message":
            for name, side in (("ours", ours), ("theirs", theirs)):
                value = side[field]
                text = quoted(value) if isinstance(value, str) else "[" + ", ".join(map(quoted, value)) + "]"
                out.append(f"  {name + ':':<8}{field} {text}")
    return out


def undecided_lines(pairs: list[dict[str, Any]]) -> list[str]:
    """For readers nobody can ask: both sides of each pair and how to decide later."""
    out: list[str] = []
    for pair in pairs:
        out += describe(pair)
        out.append(f"  local wording kept. To decide: observations pull --url <app> --resolve {pair['id']}=<{'|'.join(CHOICES)}>@{pair['version']}")
    return out


def _keep_ours(local: dict[str, Any], remote: dict[str, Any]) -> None:
    """Like a merge commit: both histories, a new revision on top, and the wording as it was."""
    same = revs.standing(local)
    history = revs.joined(revs.joined(revs.revisions(local), revs.revisions(remote)), [revs.new_revision()])
    revs.record(local, history, same)


def _take_theirs(local: dict[str, Any], remote: dict[str, Any], url: str) -> None:
    replaced = {k: copy.deepcopy(local.get(k)) for k in revs.WORDING_FIELDS}
    merge.apply_edit(local, remote, url)
    local["history"][-1].update(note=f"source wording chosen over the local one, from {url}", replaced=replaced)


def _add_copy(catalog: dict[str, Any], remote: dict[str, Any], url: str) -> dict[str, Any]:
    """The source's wording as an observation of its own; later pulls keep matching the original one."""
    merge.new_from_remote(catalog, remote, url)
    entry = catalog["observations"][-1]
    entry["uid"] = observation_identity.new_uid()
    entry["origin_id"] = "copy"
    return revs.begin(entry)


def apply(catalog: dict[str, Any], local: dict[str, Any], remote: dict[str, Any], choice: str, url: str) -> dict[str, Any] | None:
    """Apply the answer in memory; returns the observation that `both` adds. Its links still need :func:`link`."""
    if choice == "theirs":
        _take_theirs(local, remote, url)
        return None
    added = _add_copy(catalog, remote, url) if choice == "both" else None
    _keep_ours(local, remote)
    return added


def link(local: dict[str, Any], added: dict[str, Any]) -> None:
    """Link the two observations that `both` leaves, each first in the other's list so the cap never drops it."""
    for entry, other in ((local, added), (added, local)):
        links = [other["id"], *(i for i in entry.get("related_ids") or [] if i != other["id"])]
        entry["related_ids"] = links[:observation_fields.MAX_RELATED]


def parse(specs: list[str]) -> dict[str, tuple[str, str]]:
    """`OBS-004=theirs@1a2b3c4d` items as `{id: (choice, version)}`; ValueError when malformed or repeated."""
    out: dict[str, tuple[str, str]] = {}
    for spec in specs:
        key, _, answer = spec.partition("=")
        choice, _, version = answer.partition("@")
        key, choice = key.strip().upper(), choice.strip().lower()
        if not store.observation_fields.OBS_ID_RE.fullmatch(key) or choice not in CHOICES or not version.strip():
            raise ValueError(f"--resolve must be OBS-NNN={'|'.join(CHOICES)}@<version shown by pull>, got {spec!r}")
        if key in out:
            raise ValueError(f"--resolve names {key} twice")
        out[key] = (choice, version.strip().lower())
    return out
