#!/usr/bin/env python3
"""Credential redaction helpers shared by trace_recorder and trace_cli.

Zero third-party dependencies: strictly uses Python standard library.
"""

import re
from typing import Any

REDACTED = "<redacted>"

_URI_USERINFO_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^\s/?#@:]+:[^\s/?#]+)@")
_AUTH_BEARER_RE = re.compile(
    r"((?:proxy-)?authorization\s*[:=]\s*['\"]?bearer\s+)(?!<redacted>)[^\s\"',;&)}>]+",
    re.IGNORECASE,
)
_BARE_BEARER_RE = re.compile(
    r"\b(bearer\s+)(?!<redacted>)(?=[A-Za-z0-9._~+/=-]*[0-9._+/=-])[A-Za-z0-9._~+/=-]{8,}",
    re.IGNORECASE,
)
_QUERY_SECRET_RE = re.compile(
    r"([?&;]|\b)(access_token|refresh_token|id_token|auth_token|token|"
    r"client_secret|secret|api_key|apikey|x[-_]api[-_]key|password|passwd|pwd)"
    r"(=)(?!<redacted>)[^&#\s\"',;)}>]+",
    re.IGNORECASE,
)
_SENSITIVE_KEYS = frozenset({
    "authorization",
    "proxy-authorization",
    "password",
    "passwd",
    "pwd",
    "secret",
    "client_secret",
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "auth_token",
    "api_key",
    "apikey",
    "x-api-key",
    "x_api_key",
    "cookie",
    "set-cookie",
})


def redact_text(text: str) -> str:
    """Scrub URI userinfo credentials, bearer tokens, and secret query parameters."""
    if not text:
        return text
    out = _URI_USERINFO_RE.sub(rf"\1{REDACTED}@", text)
    out = _AUTH_BEARER_RE.sub(rf"\1{REDACTED}", out)
    out = _BARE_BEARER_RE.sub(rf"\1{REDACTED}", out)
    out = _QUERY_SECRET_RE.sub(rf"\1\2\3{REDACTED}", out)
    return out


def redact_value(value: Any) -> Any:
    """Recursively redact secrets in nested strings, mappings, and sequences without mutating inputs."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {
            k: (REDACTED if str(k).lower() in _SENSITIVE_KEYS and v not in (None, "", False) else redact_value(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, tuple):
        return [redact_value(item) for item in value]
    return value
