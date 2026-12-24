#!/usr/bin/env python3
"""The site an observation comes from (OBS-054): scheme, host and port, never a user, path or query.

The fingerprint does not contain the site, so records of older versions keep matching. The site is compared next to
it: two known, different sites never match, and an empty site means unknown, which matches any.
Python standard library only.
"""

import ipaddress
import re
from typing import Any, Container
from urllib.parse import urlsplit

DEFAULT_PORTS = {"http": 80, "https": 443}
MAX_HOST = 253
_HOST_RE = re.compile(r"[a-z0-9._-]+")


def _clean_host(host: str) -> str:
    """A lower-case host name or bracketed IPv6 address; ValueError when it is neither."""
    if ":" in host:
        return f"[{ipaddress.IPv6Address(host).compressed}]"
    name = host.encode("idna").decode("ascii").lower()
    if len(name) > MAX_HOST or not _HOST_RE.fullmatch(name):
        raise ValueError("not a host name")
    return name


def clean_site(value: Any) -> str:
    """`https://Host.example.test:443/x?y` as `https://host.example.test`; '' for an opaque or malformed one."""
    if not isinstance(value, str) or "\\" in value:  # browsers and urlsplit disagree on where the host is
        return ""
    try:
        parts = urlsplit(value.strip())
        if parts.scheme not in DEFAULT_PORTS or not parts.hostname:
            return ""
        host, port = _clean_host(parts.hostname), parts.port
    except ValueError:  # includes UnicodeError
        return ""
    return f"{parts.scheme}://{host}" + ("" if port in (None, DEFAULT_PORTS[parts.scheme]) else f":{port}")


def site_of(entry: dict[str, Any]) -> str:
    return clean_site(entry.get("site"))


def differ(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """True only when both sites are known and they are not the same."""
    mine, theirs = site_of(a), site_of(b)
    return bool(mine and theirs and mine != theirs)


def match(entries: list[dict[str, Any]], fingerprint: Any, rec: dict[str, Any], skip: Container[int] = ()) -> int | None:
    """Index of the entry that *rec* belongs to by fingerprint and site, leaving out the indexes in *skip*.

    A known site takes its own entry, else one without a site. An unknown site takes the most recently seen entry.
    """
    same = [i for i, e in enumerate(entries) if fingerprint and i not in skip and e.get("fingerprint") == fingerprint]
    wanted = site_of(rec)
    if wanted:
        same = [i for i in same if site_of(entries[i]) == wanted] or [i for i in same if not site_of(entries[i])]
    return max(same, key=lambda i: str(entries[i].get("last_seen") or ""), default=None)


def adopt(entry: dict[str, Any], rec: dict[str, Any]) -> bool:
    """Give an entry without a site the one of the record it matched; True when the entry changed."""
    site = site_of(rec)
    if site_of(entry) or not site:
        return False
    entry["site"] = site
    return True
