#!/usr/bin/env python3
"""Zero-dependency code graph (system-diagnostics Tier 1).

Indexes symbols (functions/classes/methods), imports and call names for Python
(``ast``) and JS/TS (lightweight regex scanner). The graph is cached in
``<root>/.diagnostics/code_graph.json`` and refreshed incrementally by
``(mtime_ns, size)`` so repeat lookups only re-parse changed files.

Queries: ``find_symbol`` (file:line, signature, direct callers) and
``find_dependents`` (reverse imports). Python 3.10+ stdlib only.
"""

import ast
import json
import posixpath
import re
from pathlib import Path
from typing import Any

try:
    import surface_scanners
except ImportError:
    from . import surface_scanners

CACHE_REL = ".diagnostics/code_graph.json"
SCHEMA = 2
_JS_DEF = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?\s+(?P<fn>[A-Za-z_$][\w$]*)\s*(?P<fsig>\([^)]*\))"
    r"|class\s+(?P<cls>[A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+(?P<var>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?P<vsig>\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>)"
    r"|^\s*(?:window|globalThis|global)\.(?P<gname>[A-Za-z_$][\w$]*)\s*=\s*(?:(?:async\s+)?function\s*(?P<gsig>\([^)]*\))|\{|class\b|[A-Za-z_$(\[])"
    r"|^\s*(?:export\s+)?(?:const|let|var)\s+(?P<oname>[A-Za-z_$][\w$]*)\s*=\s*(?:\{|\(function\b)"
    r"|^\s*(?:async\s+)?(?P<mname>[A-Za-z_$][\w$]*)\s*(?::\s*(?:async\s+)?function\s*(?P<msig1>\([^)]*\))|(?P<msig2>\([^)]*\))\s*\{)",
    re.M,
)
_JS_IMPORT = re.compile(r"""(?:\bimport\s[^'"]*?from\s*|\bimport\s*|\brequire\(\s*|\bexport\s[^'"]*?from\s*)['"]([^'"]+)['"]""")
_JS_CALL = re.compile(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(|\.([A-Za-z_$][\w$]*)\s*\(")
_JS_KEYWORDS = frozenset({"if", "for", "while", "switch", "catch", "function", "return", "typeof", "await", "import", "require", "else", "try", "finally", "constructor"})


def _py_sig(node: ast.AST) -> str:
    if not hasattr(node, "args"):
        return ""
    sig = f"({ast.unparse(node.args)})"  # type: ignore[attr-defined]
    ret = getattr(node, "returns", None)
    return f"{sig} -> {ast.unparse(ret)}" if ret is not None else sig


def _py_imports(tree: ast.Module) -> list[str]:
    out: list[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = "." * n.level + (n.module or "")
            sep = "" if not base or base.endswith(".") else "."
            out += [base] + [f"{base}{sep}{a.name}" for a in n.names if a.name != "*"]
    return out


def _py_symbols(tree: ast.Module) -> list[dict[str, Any]]:
    syms: list[dict[str, Any]] = []

    def visit(body: list[ast.stmt], owner: str) -> None:
        for n in body:
            if isinstance(n, ast.ClassDef):
                syms.append({"name": n.name, "kind": "class", "line": n.lineno, "sig": "", "owner": owner})
                visit(n.body, n.name)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                syms.append({"name": n.name, "kind": "method" if owner else "function", "line": n.lineno, "sig": _py_sig(n), "owner": owner})
    visit(tree.body, "")
    return syms


def _py_calls(tree: ast.Module) -> list[list[Any]]:
    calls = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, "attr", "")
            if name:
                calls.append([name, n.lineno])
    return calls


def _index_python(text: str) -> dict[str, Any]:
    tree = ast.parse(text)
    return {"symbols": _py_symbols(tree), "imports": _py_imports(tree), "calls": _py_calls(tree)}


def _index_js(text: str) -> dict[str, Any]:
    symbols, calls = [], []
    def_lines = set()
    for m in _JS_DEF.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        name = m.group("fn") or m.group("cls") or m.group("var") or m.group("gname") or m.group("oname") or m.group("mname")
        if not name or name in _JS_KEYWORDS:
            continue
        kind = "class" if m.group("cls") else "global" if m.group("gname") else "object" if m.group("oname") else "method" if m.group("mname") else "function"
        sig = m.group("fsig") or m.group("vsig") or m.group("gsig") or m.group("msig1") or m.group("msig2") or ""
        symbols.append({"name": name, "kind": kind, "line": line, "sig": sig, "owner": ""})
        def_lines.add((name, line))
    for m in _JS_CALL.finditer(text):
        name = m.group(1) or m.group(2)
        line = text.count("\n", 0, m.start()) + 1
        if name not in _JS_KEYWORDS and (name, line) not in def_lines:
            calls.append([name, line])
    return {"symbols": symbols, "imports": _JS_IMPORT.findall(text), "calls": calls}


def _index_file(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        return _index_python(text) if path.suffix == ".py" else _index_js(text)
    except SyntaxError:
        return {"symbols": [], "imports": [], "calls": [], "error": "syntax"}


def _source_files(root: Path) -> list[Path]:
    buckets = surface_scanners.walk_source_files(root, include_tests=True)
    return sorted(p for p in buckets["py"] + buckets["js"])


def _load_cache(cache: Path) -> dict[str, Any]:
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
        if data.get("schema") == SCHEMA:
            return data.get("files", {})
    except (OSError, ValueError):
        pass
    return {}


def build_graph(root: Path, use_cache: bool = True) -> dict[str, Any]:
    """Return ``{"files": {rel: entry}, "stats": {...}}``, re-indexing only changed files."""
    root = root.resolve()
    cache = root / CACHE_REL
    old = _load_cache(cache) if use_cache else {}
    files: dict[str, Any] = {}
    reparsed = 0
    for p in _source_files(root):
        rel = p.relative_to(root).as_posix()
        st = p.stat()
        sig = [st.st_mtime_ns, st.st_size]
        prev = old.get(rel)
        if prev and prev.get("stamp") == sig:
            files[rel] = prev
            continue
        files[rel] = {"stamp": sig, **_index_file(p)}
        reparsed += 1
    if use_cache and (reparsed or set(old) != set(files)):
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(json.dumps({"schema": SCHEMA, "files": files}).encode("utf-8"))
    return {"files": files, "stats": {"files": len(files), "reparsed": reparsed}}


def find_symbol(graph: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """Exact-name (or ``Owner.symbol``) definitions with ``file:line``, signature and direct callers."""
    owner_q, sym_q = name.rsplit(".", 1) if "." in name else (None, name)
    callers = sorted(f"{crel}:{ln}" for crel, ce in graph["files"].items() for cn, ln in ce["calls"] if cn == sym_q)
    results = []
    for rel, entry in graph["files"].items():
        for s in entry["symbols"]:
            if s["name"] != sym_q or (owner_q is not None and s["owner"] != owner_q):
                continue
            results.append({**s, "file": rel, "location": f"{rel}:{s['line']}", "callers": callers})
    return results


def _py_module_keys(rel: str) -> set[str]:
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return {".".join(parts[i:]) for i in range(len(parts))} if parts else set()


def _resolve_js(src: str, spec: str, known: set[str]) -> str | None:
    if not spec.startswith("."):
        return None
    stem = posixpath.normpath(posixpath.join(posixpath.dirname(src), spec))
    for cand in [stem] + [stem + e for e in (".js", ".mjs", ".ts", ".jsx", ".tsx")] + [f"{stem}/index{e}" for e in (".js", ".ts", ".tsx")]:
        if cand in known:
            return cand
    return None


def _resolve_py(src: str, spec: str, keys: dict[str, set[str]]) -> set[str]:
    if spec.startswith("."):
        level = len(spec) - len(spec.lstrip("."))
        pkg = src.split("/")[:-1]
        pkg = pkg[: len(pkg) - (level - 1)] if level > 1 else pkg
        spec = ".".join(pkg + [p for p in spec.lstrip(".").split(".") if p])
    return {rel for rel, ks in keys.items() if spec in ks}


def find_dependents(graph: dict[str, Any], target: str) -> list[str]:
    """Reverse imports: files that import ``target`` (repo-relative POSIX path)."""
    known = set(graph["files"])
    keys = {r: _py_module_keys(r) for r in known if r.endswith(".py")}
    deps = set()
    for rel, entry in graph["files"].items():
        for spec in entry["imports"]:
            hits = _resolve_py(rel, spec, keys) if rel.endswith(".py") else {h for h in [_resolve_js(rel, spec, known)] if h}
            if target in hits and rel != target:
                deps.add(rel)
    return sorted(deps)


def format_symbol(results: list[dict[str, Any]], name: str) -> str:
    if not results:
        return f"No definition found for symbol '{name}'."
    lines = []
    for r in results:
        owner = f"{r['owner']}." if r["owner"] else ""
        lines.append(f"{r['location']}  {r['kind']} {owner}{r['name']}{r['sig']}")
        lines += [f"  <- {c}" for c in r["callers"]] or ["  <- (no direct callers found)"]
    return "\n".join(lines)


def run_lookup(args: Any, root: Path) -> int:
    """CLI entry for ``arch-map --symbol/--dependents``."""
    graph = build_graph(root)
    as_json = getattr(args, "json", False)
    if sym := getattr(args, "symbol", None):
        res = find_symbol(graph, sym)
        print(json.dumps(res, indent=2) if as_json else format_symbol(res, sym))
        return 0 if res else 1
    target = args.dependents.replace("\\", "/")
    deps = find_dependents(graph, target)
    print(json.dumps(deps, indent=2) if as_json else ("\n".join(deps) or f"No dependents found for '{target}'."))
    return 0 if deps else 1
