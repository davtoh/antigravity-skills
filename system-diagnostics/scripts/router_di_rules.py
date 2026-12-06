#!/usr/bin/env python3
"""ROUTER_BARE_DI_LOOKUP: bare service-locator calls inside FastAPI router modules (AUD-07)."""

import ast
from pathlib import PurePosixPath
from typing import Any

_DI_GETTERS = frozenset({"get_db", "get_camera_pool", "get_scenario_mgr"})


def _is_router_module(rel: str) -> bool:
    p = PurePosixPath(rel.replace("\\", "/"))
    return p.suffix == ".py" and "routers" in p.parts[:-1] and not p.name.startswith("test_")


def _is_exempt_scope(name: str) -> bool:
    return name.startswith(("test_", "_test", "fake_", "mock_")) or name in _DI_GETTERS


def _getter_name(fn: ast.expr) -> str:
    """Getter name for `get_db()` or `mod.get_db()`; '' for non-getters and `*.app.state.*` lookups."""
    if isinstance(fn, ast.Name):
        return fn.id if fn.id in _DI_GETTERS else ""
    if isinstance(fn, ast.Attribute) and fn.attr in _DI_GETTERS:
        chain, node = [], fn.value
        while isinstance(node, ast.Attribute):
            chain.append(node.attr)
            node = node.value
        return "" if "state" in chain else fn.attr
    return ""


def _bare_calls(node: ast.AST, scope: str, out: list[tuple[ast.Call, str, str]]) -> None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope = node.name
    if isinstance(node, ast.Call) and not _is_exempt_scope(scope):
        name = _getter_name(node.func)
        if name:
            out.append((node, scope, name))
    for child in ast.iter_child_nodes(node):
        _bare_calls(child, scope, out)


def check_router_bare_di(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Flag eager get_db()/get_camera_pool()/get_scenario_mgr() calls (incl. `Depends(get_db())`, `mod.get_db()`) in routers/**/*.py."""
    findings: list[dict[str, Any]] = []
    for rel, tree in parsed_files:
        if not _is_router_module(rel):
            continue
        hits: list[tuple[ast.Call, str, str]] = []
        _bare_calls(tree, "", hits)
        for call, scope, name in hits:
            findings.append({
                "rule_id": "ROUTER_BARE_DI_LOOKUP", "category": "BAD_LOGIC",
                "severity": "HIGH", "track": "architectural", "file": rel, "line": call.lineno,
                "symbol": scope or name,
                "message": f"Bare {name}() in router '{scope or '<module>'}' bypasses FastAPI dependency injection.",
                "suggested_fix": f"Add a parameter `x = Depends({name})` (or read from request.app.state).",
                "fp": f"router_di:{rel}:{call.lineno}:{name}",
            })
    return findings
