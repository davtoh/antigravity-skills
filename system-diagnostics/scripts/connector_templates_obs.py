#!/usr/bin/env python3
"""Observation-route adapter templates appended to generated bridges by ``--with-observations``.

Each template is a thin framework adapter over ``observation_routes.handle`` (the engine owns the
Wire Contract). When the engine or the framework is missing the adapter degrades to a no-op that
returns ``False`` so the host app still boots.
"""

COMMON = '''

# --- Observation connector (Wire Contract v1) ---------------------------------------------------
try:
    import observation_routes as _obs
except ImportError:  # engine not found: routes are simply not registered
    _obs = None

DIAGNOSTICS_BASE_PATH = "/api/diagnostics"


def handle_diagnostics_request(method, rel_path, query, headers, client_host, body=b"", workspace_root=None):
    """Framework-neutral entry point: returns (status, headers, body_bytes)."""
    if _obs is None:
        return 404, {"X-Diagnostics-Contract": "1"}, b'{"error": "not_found", "message": "engine unavailable"}'
    return _obs.handle(method, rel_path, query, headers, client_host, body, workspace_root)


MAX_BODY_READ = 65537  # contract cap (64 KB) + 1 so oversize bodies still answer 413
MAX_SCREENSHOT_BODY_READ = 8 * 1024 * 1024 + 1  # screenshot cap (8 MiB) + 1 for 413
MAX_BUNDLE_BODY_READ = 8 * 1024 * 1024 + 1  # import bundle cap (8 MiB) + 1 for 413


def _max_body_read(method, rel_path):
    """Allow 8 MiB (+1) for screenshot/attachment uploads and imports; keep all other routes capped at 64 KB (+1)."""
    path = "/" + str(rel_path or "").strip("/")
    if str(method or "").upper() == "POST" and path == "/observations/import":
        return MAX_BUNDLE_BODY_READ
    if str(method or "").upper() == "POST" and path.startswith("/observations/"):
        rest = path[len("/observations/"):]
        for suffix in ("/screenshot", "/attachment"):
            if rest.endswith(suffix):
                obs_id = rest[:-len(suffix)]
                if obs_id and "/" not in obs_id:
                    return MAX_SCREENSHOT_BODY_READ
    return MAX_BODY_READ


def _readable(host):
    return _obs is not None and host in _obs.LOOPBACK_HOSTS


def observations_enabled():
    return _obs is not None and _obs.enabled()
'''

ADAPTERS = {
    "fastapi": '''

def register_observation_routes(app, workspace_root=None):
    """Mount the Wire Contract routes on a FastAPI app (only when FRONTIER_DEBUG_OBSERVATIONS=1)."""
    if not observations_enabled():
        return False
    from fastapi import Request
    from fastapi.responses import Response

    @app.api_route(DIAGNOSTICS_BASE_PATH + "/{rest:path}", methods=["GET", "POST", "PATCH", "DELETE"], include_in_schema=False)
    async def _frontier_diagnostics(rest: str, request: Request):
        host = request.client.host if request.client else ""
        rel = "/" + rest
        body = b""
        if _readable(host):  # never buffer bodies for remote callers; cap the read for local ones
            limit = _max_body_read(request.method, rel)
            async for chunk in request.stream():
                body += chunk
                if len(body) >= limit:
                    body = body[:limit]
                    break
        status, headers, payload = handle_diagnostics_request(
            request.method, rel, request.url.query, dict(request.headers), host, body, workspace_root
        )
        return Response(content=payload, status_code=status, headers=headers)

    return True
''',
    "flask": '''

def register_observation_routes(app, workspace_root=None):
    """Mount the Wire Contract routes on a Flask app (only when FRONTIER_DEBUG_OBSERVATIONS=1)."""
    if not observations_enabled():
        return False
    import flask

    def _frontier_diagnostics(rest):
        req = flask.request
        host = req.remote_addr or ""
        rel = "/" + rest
        body = req.stream.read(_max_body_read(req.method, rel)) if _readable(host) else b""
        status, headers, payload = handle_diagnostics_request(
            req.method, rel, req.query_string.decode("utf-8", "replace"), dict(req.headers),
            host, body, workspace_root,
        )
        return flask.Response(payload, status=status, headers=headers)

    app.add_url_rule(DIAGNOSTICS_BASE_PATH + "/<path:rest>", "frontier_diagnostics",
                     _frontier_diagnostics, methods=["GET", "POST", "PATCH", "DELETE"])
    return True
''',
    "django": '''

try:
    from django.views.decorators.csrf import csrf_exempt
except ImportError:  # Django optional at import time; keep attribute parity with csrf_exempt
    def csrf_exempt(view_func):
        view_func.csrf_exempt = True
        return view_func


def _read_django_body(request, limit):
    """Read at most `limit` bytes from a Django request without buffering oversize bodies."""
    reader = getattr(request, "read", None)
    if callable(reader):
        return reader(limit)
    stream = getattr(request, "stream", None)
    if stream is not None and hasattr(stream, "read"):
        return stream.read(limit)
    meta = getattr(request, "META", None) or {}
    try:
        content_length = int(meta.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        content_length = 0
    if content_length > limit:
        return b" " * limit
    return bytes(getattr(request, "body", b"") or b"")[:limit]


@csrf_exempt
def django_diagnostics_view(request, rest="", workspace_root=None):
    """Django view handling `/api/diagnostics/<rest>` (loopback-gated, contract headers preserved)."""
    from django.http import HttpResponse

    meta = getattr(request, "META", None) or {}
    host = meta.get("REMOTE_ADDR", "")
    rel = "/" + str(rest or "").lstrip("/")
    method = getattr(request, "method", "GET")
    body = _read_django_body(request, _max_body_read(method, rel)) if observations_enabled() and _readable(host) else b""
    query = meta.get("QUERY_STRING", "")
    headers = dict(getattr(request, "headers", None) or {})
    status, resp_headers, payload = handle_diagnostics_request(
        method, rel, query, headers, host, body, workspace_root
    )
    response = HttpResponse(payload, status=status)
    for key, value in (resp_headers or {}).items():
        response[key] = value
    return response


def get_diagnostics_urlpatterns(workspace_root=None):
    """Return Django URL patterns for `/api/diagnostics/<rest>` (no trailing slash)."""
    if not observations_enabled():
        return []
    from django.urls import re_path

    base = DIAGNOSTICS_BASE_PATH.strip("/")

    @csrf_exempt
    def _view(request, rest=""):
        return django_diagnostics_view(request, rest=rest, workspace_root=workspace_root)

    return [re_path(rf"^{base}/(?P<rest>.*)$", _view, name="frontier_diagnostics")]


def register_observation_routes(app=None, workspace_root=None):
    """Django helper: returns True when enabled; mount ``get_diagnostics_urlpatterns()`` in urls.py."""
    return observations_enabled()
''',
    "generic": '''

def register_observation_routes(app=None, workspace_root=None):
    """Generic stack: call ``handle_diagnostics_request`` from your own router; nothing to mount."""
    return observations_enabled()
''',
}


def observation_block(framework: str) -> str:
    """Return the full observation section for a framework (unknown names use ``generic``)."""
    return COMMON + ADAPTERS.get(framework.lower(), ADAPTERS["generic"])
