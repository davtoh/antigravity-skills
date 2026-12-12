"""Window-global (`window.Obj = {...}`) member extraction and dead-read checks for the surface verifier."""

import re

_JS_WIN_OBJ_RE = re.compile(r"""\b(?:window|globalThis|self)\.([A-Z][a-zA-Z0-9_]*)\s*=\s*\{""")
_JS_WIN_CALL_RE = re.compile(r"""\bwindow\.([a-zA-Z0-9_]+)\.([a-zA-Z0-9_]+)\s*\(""")


def _top_level_obj_text(body: str) -> str:
    """Keep only depth-0 characters of a JS object literal body."""
    out, depth, in_q = [], 0, ""
    for i, ch in enumerate(body):
        if in_q:
            if ch == in_q and (i == 0 or body[i - 1] != "\\"):
                in_q = ""
            out.append(" ")
        elif ch in ("'", '"', "`"):
            in_q = ch
            out.append(" ")
        elif ch in "([{":
            depth += 1
            out.append(" ")
        elif ch in ")]}":
            depth = max(0, depth - 1)
            out.append(" ")
        else:
            out.append(ch if depth == 0 else " ")
    return "".join(out)


def extract_window_object_members(cleaned_js: str) -> dict[str, set[str]]:
    """Extract method/property/shorthand names defined inside `window.Obj = { ... }`."""
    members: dict[str, set[str]] = {}
    for m in _JS_WIN_OBJ_RE.finditer(cleaned_js):
        obj_name, start, depth, i = m.group(1), m.end(), 1, m.end()
        while i < len(cleaned_js) and depth > 0:
            depth += 1 if cleaned_js[i] == "{" else (-1 if cleaned_js[i] == "}" else 0)
            i += 1
        top_text = _top_level_obj_text(cleaned_js[start:max(start, i - 1)])
        keys = set(re.findall(r"(?:^|[,;\n])\s*(?:async\s+|get\s+|set\s+)?([a-zA-Z_$][a-zA-Z0-9_$]*)\s*(?=[:(,\n}]|$)", top_text))
        members.setdefault(obj_name, set()).update(keys)
    return members


def check_window_method_calls(
    js_texts: list[tuple[str, str]],
    js_exports: set[str],
    obj_members: dict[str, set[str]],
) -> list[dict[str, str]]:
    """Flag `window.<Obj>.<method>()` calls where `<Obj>` is defined in JS without `<method>`."""
    missing: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for rel, cleaned in js_texts:
        for obj, meth in _JS_WIN_CALL_RE.findall(cleaned):
            if obj in obj_members:
                full = f"{obj}.{meth}"
                if meth not in obj_members[obj] and full not in js_exports:
                    if (full, rel) not in seen:
                        seen.add((full, rel))
                        missing.append({"symbol": full, "file": rel})
    return missing


def _find_dead_window_reads(js_reads: list[dict[str, str]], js_writes: set[str]) -> list[dict[str, str]]:
    dead: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in js_reads:
        sym = item["symbol"]
        if sym not in js_writes and sym.split(".")[0] not in js_writes:
            key = (sym, item["file"])
            if key not in seen:
                seen.add(key)
                dead.append(item)
    return dead


_BUILTIN_WINDOW_PROPS = frozenset(
    "location document navigator history console localStorage sessionStorage screen performance visualViewport "
    "crypto indexedDB customElements innerWidth innerHeight outerWidth outerHeight scrollX scrollY pageXOffset "
    "pageYOffset addEventListener removeEventListener dispatchEvent setTimeout clearTimeout setInterval "
    "clearInterval requestAnimationFrame cancelAnimationFrame fetch alert confirm prompt open close focus blur "
    "getComputedStyle matchMedia devicePixelRatio onload onbeforeunload onhashchange onresize WebSocket URL Blob "
    "File FormData Headers Request Response Event CustomEvent MutationObserver ResizeObserver IntersectionObserver "
    "AbortController TextDecoder TextEncoder Image Audio Option HTMLElement parent top self frames name closed "
    "opener atob btoa encodeURIComponent decodeURIComponent parseInt parseFloat isNaN isFinite structuredClone "
    "queueMicrotask reportError getSelection print stop scrollTo scrollBy postMessage URLSearchParams Intl Math "
    "JSON Object Array Number String Boolean Date RegExp Promise Map Set".split()
)
