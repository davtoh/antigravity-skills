#!/usr/bin/env python3
"""Cross-platform, standard-library static surface scanners for codebases.

Extracts DOM element IDs, interactive controls, inline event handlers,
JavaScript window.* exports, event listeners, Python routes, mutable globals,
and stylesheet custom properties from raw text without external dependencies.
"""

import argparse
import ast
import os
import re
import textwrap
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    from defect_catalog import DEFAULT_SCAN_EXCLUDE_GLOBS, IGNORED_WORKSPACE_DIRS, is_excluded_rel_path
except ImportError:
    try:
        from .defect_catalog import DEFAULT_SCAN_EXCLUDE_GLOBS, IGNORED_WORKSPACE_DIRS, is_excluded_rel_path  # type: ignore[no-redef]
    except ImportError:
        DEFAULT_SCAN_EXCLUDE_GLOBS: tuple[str, ...] = (".frontier/", ".diagnostics/", ".TODO/archive/", "evals/")  # type: ignore[no-redef]
        IGNORED_WORKSPACE_DIRS: frozenset[str] = frozenset({  # type: ignore[no-redef]
            ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
            "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
            "dist", "build", "_build", "out", "target", ".idea", ".vscode",
            "scratch", "coverage", "htmlcov", "migrations", ".refactor", ".diagnostics", ".frontier", "evals",
        })
        def is_excluded_rel_path(rel_path: str, extra_excludes: tuple[str, ...] = ()) -> bool:  # type: ignore[misc]
            norm = rel_path.replace(chr(92), "/").removeprefix("./").lstrip("/")
            padded = f"/{norm}/"
            return any(f"/{r.strip('/')}/" in padded for r in (*DEFAULT_SCAN_EXCLUDE_GLOBS, *extra_excludes) if r.strip("/"))

@dataclass
class HtmlSurface:
    """Extracted interactive surface of an HTML file or template."""
    ids: list[str] = field(default_factory=list)
    selects: list[str] = field(default_factory=list)
    buttons: list[str] = field(default_factory=list)
    modals: list[str] = field(default_factory=list)
    inline_handlers: list[dict[str, str]] = field(default_factory=list)
    script_srcs: list[str] = field(default_factory=list)
    stylesheet_hrefs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

@dataclass
class JsSurface:
    """Extracted DOM queries, globals, and event bindings of a JS/TS module."""
    queried_ids: list[str] = field(default_factory=list)
    global_exports: list[str] = field(default_factory=list)
    global_reads: list[str] = field(default_factory=list)
    event_listeners: list[str] = field(default_factory=list)
    es_exports: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

@dataclass
class PythonSurface:
    """Extracted public API symbols, routes, and mutable globals of a Python module."""
    classes: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    all_exports: list[str] = field(default_factory=list)
    routes: list[dict[str, str]] = field(default_factory=list)
    mutable_globals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

@dataclass
class CssSurface:
    """Extracted CSS custom properties, keyframes, and specificity invariants."""
    custom_properties: list[str] = field(default_factory=list)
    important_count: int = 0
    keyframes: list[str] = field(default_factory=list)
    fullscreen_rules: list[str] = field(default_factory=list)
    import_urls: list[str] = field(default_factory=list)
    important_occurrences: list[dict[str, Any]] = field(default_factory=list)
    section_banners: list[dict[str, Any]] = field(default_factory=list)
    has_crlf: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

_HTML_ID_RE = re.compile(r'\bid=["\']([a-zA-Z0-9_\-]+)["\']')
_HTML_SELECT_RE = re.compile(r'<select[^>]*\bid=["\']([a-zA-Z0-9_\-]+)["\']', re.IGNORECASE)
_HTML_BUTTON_RE = re.compile(r'<button[^>]*\bid=["\']([a-zA-Z0-9_\-]+)["\']', re.IGNORECASE)
_HTML_MODAL_RE = re.compile(r'<div[^>]*\bclass=["\'][^"\']*\bmodal\b[^"\']*["\'][^>]*\bid=["\']([a-zA-Z0-9_\-]+)["\']', re.IGNORECASE)
_HTML_HANDLER_RE = re.compile(r'\b(on[a-z]+)\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_HTML_SCRIPT_RE = re.compile(r'<script[^>]*\bsrc=["\']([^"\']+)["\']', re.IGNORECASE)
_HTML_LINK_CSS_RE = re.compile(r'<link[^>]*\brel=["\']stylesheet["\'][^>]*\bhref=["\']([^"\']+)["\']|<link[^>]*\bhref=["\']([^"\']+)["\'][^>]*\brel=["\']stylesheet["\']', re.IGNORECASE)

def scan_html_surface(text: str) -> HtmlSurface:
    """Extract interactive DOM elements, inline handlers, and asset sequences."""
    ids = sorted(set(_HTML_ID_RE.findall(text)))
    selects = sorted(set(_HTML_SELECT_RE.findall(text)))
    buttons = sorted(set(_HTML_BUTTON_RE.findall(text)))
    modals = sorted(set(_HTML_MODAL_RE.findall(text)))

    handlers: list[dict[str, str]] = []
    for ev_name, code in _HTML_HANDLER_RE.findall(text):
        m_fn = re.match(r'([a-zA-Z0-9_$.]+)\s*(?:\(|$)', code.strip())
        fn_name = m_fn.group(1) if m_fn else code.strip()
        handlers.append({"event": ev_name.lower(), "target": fn_name, "raw": code.strip()})

    scripts = _HTML_SCRIPT_RE.findall(text)
    styles: list[str] = []
    for m in _HTML_LINK_CSS_RE.findall(text):
        styles.append(m[0] or m[1])

    return HtmlSurface(
        ids=ids,
        selects=selects,
        buttons=buttons,
        modals=modals,
        inline_handlers=handlers,
        script_srcs=scripts,
        stylesheet_hrefs=styles,
    )

_JS_GET_ELEM_RE = re.compile(r'\b(?:document\.)?getElementById\s*\(\s*["\']([a-zA-Z0-9_\-]+)["\']\s*\)')
_JS_QUERY_SEL_RE = re.compile(r'\bquerySelector(?:All)?\s*\(\s*["\']#([a-zA-Z0-9_\-]+)["\']\s*\)')
_JS_HELPER_ID_RE = re.compile(r'\b(?:el|bindOnce)\s*\(\s*["\']([a-zA-Z0-9_\-]+)["\']')
_JS_DYNAMIC_GET_RE = re.compile(r'\b(?:document\.getElementById|el|bindOnce)\s*\(\s*[a-zA-Z_$][a-zA-Z0-9_$]*')
_JS_TABLE_CONTROL_ID_RE = re.compile(r'["\']((?:btn|drawer-btn|modal|tab)-[a-zA-Z0-9_\-]+|[a-zA-Z0-9_\-]+-btn)["\']')
_JS_CSS_CLASS_CTX_RE = re.compile(r'(?:className\s*[+=]\s*|classList\.[a-zA-Z]+\s*\(\s*|class\s*=\s*["\'][^"\']*)$')
_JS_CSS_UTILITY_RE = re.compile(
    r'^(?:btn-(?:primary|secondary|danger|warning|success|info|ghost|outline|sm|md|lg|xs|icon|ack|active|disabled|ok)|'
    r'tab-(?:active|inactive|pane|panel)|modal-(?:open|close|backdrop|dialog|header|body|footer))$'
)
_JS_GLOBAL_EXPORT_RE = re.compile(
    r'\b(?:(?:window|globalThis|self)\.([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)?)|root\.([A-Z][a-zA-Z0-9_]*))\s*=(?!=)'
)
_JS_GLOBAL_READ_RE = re.compile(r'\b(?:window|globalThis)\.([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)?)')
_JS_EVENT_LISTENER_RE = re.compile(r'\baddEventListener\s*\(\s*["\']([a-zA-Z0-9_\-]+)["\']')
_JS_ES_EXPORT_RE = re.compile(r'^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var)\s+([a-zA-Z0-9_]+)', re.MULTILINE)
_JS_TOPLEVEL_FN_RE = re.compile(r'^\s*(?:async\s+)?function\s+([a-zA-Z0-9_]+)\s*\(', re.MULTILINE)

# Standard browser DOM interfaces on window that must never be treated as custom app exports
_JS_BUILTIN_WINDOW_PROPS = frozenset({
    "location", "document", "navigator", "history", "console",
    "localStorage", "sessionStorage", "screen", "performance",
    "visualViewport", "crypto", "indexedDB", "customElements",
    "innerWidth", "innerHeight", "outerWidth", "outerHeight",
    "scrollX", "scrollY", "pageXOffset", "pageYOffset",
})

def _extract_table_control_ids(text: str, ev_strs: set[str]) -> set[str]:
    """Extract lookup-table control IDs while skipping CSS class contexts and utility tokens."""
    if not _JS_DYNAMIC_GET_RE.search(text):
        return set()
    ids: set[str] = set()
    for match in _JS_TABLE_CONTROL_ID_RE.finditer(text):
        token = match.group(1)
        if token in ev_strs or _JS_CSS_UTILITY_RE.match(token):
            continue
        prefix = text[max(0, match.start() - 60):match.start()]
        if _JS_CSS_CLASS_CTX_RE.search(prefix):
            continue
        ids.add(token)
    return ids


def scan_js_surface(text: str) -> JsSurface:
    """Extract DOM queries, window exports/reads, and event listener attachments."""
    ev_strs = set(re.findall(r'\b(?:addEventListener|removeEventListener|CustomEvent)\s*\(\s*["\']([a-zA-Z0-9_\-]+)["\']', text))
    table_ids = _extract_table_control_ids(text, ev_strs)
    queried = set(_JS_GET_ELEM_RE.findall(text)) | set(_JS_QUERY_SEL_RE.findall(text)) | set(_JS_HELPER_ID_RE.findall(text)) | table_ids
    raw_exports = {g0 or g1 for g0, g1 in _JS_GLOBAL_EXPORT_RE.findall(text) if (g0 or g1)}
    toplevel_fns = set(_JS_TOPLEVEL_FN_RE.findall(text))
    exports = {exp for exp in (raw_exports | toplevel_fns) if exp.split(".")[0] not in _JS_BUILTIN_WINDOW_PROPS}
    reads = set(_JS_GLOBAL_READ_RE.findall(text))
    events = set(_JS_EVENT_LISTENER_RE.findall(text))
    es_exp = set(_JS_ES_EXPORT_RE.findall(text))

    return JsSurface(
        queried_ids=sorted(queried),
        global_exports=sorted(exports),
        global_reads=sorted(reads),
        event_listeners=sorted(events),
        es_exports=sorted(es_exp),
    )

_HTTP_METHODS = frozenset({
    "get", "post", "put", "delete", "patch", "head", "options", "websocket", "route", "api_route"
})

def scan_python_surface(text: str, rel_path: str = "") -> PythonSurface:
    """Extract classes, functions, route decorators, and mutable globals using Python AST."""
    classes: list[str] = []
    functions: list[str] = []
    all_exports: list[str] = []
    routes: list[dict[str, Any]] = []
    mutable_globals: list[str] = []

    try:
        tree = ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError):
        return PythonSurface()

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)
            for dec in node.decorator_list:
                parsed_routes = _parse_route_decorator(dec, node=node, rel_path=rel_path)
                if parsed_routes:
                    routes.extend(parsed_routes)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    if target.id == "__all__" and isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                all_exports.append(elt.value)
                    elif not target.id.startswith("_") and not target.id.isupper():
                        mutable_globals.append(target.id)

    return PythonSurface(
        classes=sorted(classes),
        functions=sorted(functions),
        all_exports=sorted(all_exports),
        routes=routes,
        mutable_globals=sorted(mutable_globals),
    )

def _extract_decorator_methods(dec: ast.Call, attr_name: str) -> list[str]:
    """Resolve HTTP methods from a route decorator call."""
    if attr_name not in {"route", "api_route"}:
        return [attr_name.upper()]

    methods: list[str] = []
    for kw in dec.keywords:
        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple, ast.Set)):
            for elt in kw.value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    methods.append(elt.value.upper())
    return methods or ["GET"]

def _parse_route_decorator(
    dec: ast.expr, node: ast.FunctionDef | ast.AsyncFunctionDef | None = None, rel_path: str = "",
) -> list[dict[str, Any]]:
    """Detect FastAPI / Flask route decorators like @router.get('/path') with line locations."""
    if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)):
        return []
    attr_name = dec.func.attr.lower()
    if attr_name not in _HTTP_METHODS or not dec.args:
        return []
    first_arg = dec.args[0]
    if not (isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str)):
        return []
    line_no = getattr(dec, "lineno", None)
    end_line_no = getattr(node, "end_lineno", line_no) if node else line_no
    base = {
        k: v for k, v in (("line", line_no), ("end_line", end_line_no), ("handler", node.name if node else ""), ("file", rel_path))
        if v is not None and v != ""
    }
    return [{"method": m, "path": first_arg.value, **base} for m in _extract_decorator_methods(dec, attr_name)]

_CSS_VAR_RE = re.compile(r'(--[a-zA-Z0-9_\-]+)\s*:')
_CSS_IMPORTANT_RE = re.compile(r'!important\b', re.IGNORECASE)
_CSS_KEYFRAME_RE = re.compile(r'@keyframes\s+([a-zA-Z0-9_\-]+)', re.IGNORECASE)
_CSS_FULLSCREEN_RE = re.compile(r'([^{]*:fullscreen[^{]*)', re.IGNORECASE)
_CSS_IMPORT_RE = re.compile(r'@import\s+(?:url\s*\(\s*["\']?([^"\')]+)["\']?\s*\)|["\']([^"\']+)["\'])')
_CSS_BANNER_RE = re.compile(
    r'^\s*/\*+\s*(?:[=\-_*#~]{3,}\s*)?([A-Za-z0-9][A-Za-z0-9\s.,&/\(\)\'\"\-]{2,60}?)(?:\s*[=\-_*#~]{3,})?\*+/\s*$'
)


def scan_css_surface(text: str) -> CssSurface:
    """Extract custom properties, keyframes, fullscreen rules, and count !important."""
    important_occurrences: list[dict[str, Any]] = []
    section_banners: list[dict[str, Any]] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        if _CSS_IMPORTANT_RE.search(line):
            important_occurrences.append({"line": idx, "content": line.strip()})
        m_banner = _CSS_BANNER_RE.match(line)
        if m_banner:
            title = m_banner.group(1).strip()
            if not title.startswith(("!", "TODO", "FIXME", "eslint", "stylelint", "http")):
                section_banners.append({"line": idx, "title": title})
    return CssSurface(
        custom_properties=sorted(set(_CSS_VAR_RE.findall(text))),
        important_count=len(_CSS_IMPORTANT_RE.findall(text)),
        keyframes=sorted(set(_CSS_KEYFRAME_RE.findall(text))),
        fullscreen_rules=[m.strip() for m in _CSS_FULLSCREEN_RE.findall(text)],
        import_urls=[m[0] or m[1] for m in _CSS_IMPORT_RE.findall(text)],
        important_occurrences=important_occurrences,
        section_banners=section_banners,
        has_crlf="\r\n" in text,
    )


def walk_source_files(root: Path, include_tests: bool = True) -> dict[str, list[Path]]:
    """Collect HTML, JS/TS, Python, and CSS source files while skipping ignored dirs."""
    files: dict[str, list[Path]] = {"html": [], "js": [], "py": [], "css": []}
    ext_map = {"html": "html", "htm": "html", "jinja": "html", "jinja2": "html", "js": "js", "mjs": "js", "ts": "js", "jsx": "js", "tsx": "js", "py": "py", "css": "css", "scss": "css"}
    if root.is_file():
        bucket = ext_map.get(root.suffix.lstrip(".").lower())
        if bucket:
            files[bucket].append(root)
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        rel_base = Path(dirpath).relative_to(root).as_posix()
        rel_prefix = "" if rel_base == "." else f"{rel_base}/"
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORED_WORKSPACE_DIRS and not d.startswith(".")
            and not is_excluded_rel_path(f"{rel_prefix}{d}/")
            and (include_tests or d not in ("tests", "test", "__tests__"))
        )
        for fn in sorted(filenames):
            if not fn.endswith((".min.js", ".min.css")) and (bucket := ext_map.get(fn.rsplit(".", 1)[-1].lower() if "." in fn else "")):
                files[bucket].append(Path(dirpath) / fn)
    return files


def cmd_surface(args: argparse.Namespace) -> int:
    """Scan directory surface for HTML element IDs, JS globals, and Python routes."""
    try:
        from surface_contracts import run_surface_cli
        from surface_verifier import verify_surface_contracts
    except ImportError:
        from .surface_contracts import run_surface_cli  # type: ignore[no-redef]
        from .surface_verifier import verify_surface_contracts  # type: ignore[no-redef]
    return run_surface_cli(
        args, walk_source_files, scan_html_surface, scan_js_surface,
        scan_python_surface, scan_css_surface, verify_surface_contracts,
    )
