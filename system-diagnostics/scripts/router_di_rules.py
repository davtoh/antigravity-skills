#!/usr/bin/env python3
"""ROUTER_BARE_DI_LOOKUP: bare service-locator calls inside FastAPI router modules (AUD-07)."""

import ast
from pathlib import PurePosixPath
from typing import Any

_DI_GETTERS = frozenset({"get_db", "get_camera_pool", "get_scenario_mgr"})


def _is_router_module(rel: str) -> bool:
    p = PurePosixPath(rel.replace("\\", "/"))
    return p.suffix == ".py" and p.parent.name == "routers" and not p.name.startswith("test_")


def _is_exempt_scope(name: str) -> bool:
    return name.startswith(("test_", "_test", "fake_", "mock_")) or name in _DI_GETTERS


def _bare_calls(node: ast.AST, scope: str, in_depends: bool, out: list[tuple[ast.Call, str]]) -> None:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        scope = node.name
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id in _DI_GETTERS and not in_depends and not _is_exempt_scope(scope):
            out.append((node, scope))
        if isinstance(fn, ast.Name) and fn.id == "Depends":
            in_depends = True
    for child in ast.iter_child_nodes(node):
        _bare_calls(child, scope, in_depends, out)


def check_router_bare_di(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Flag get_db()/get_camera_pool()/get_scenario_mgr() calls outside Depends(...) in routers/*.py."""
    findings: list[dict[str, Any]] = []
    for rel, tree in parsed_files:
        if not _is_router_module(rel):
            continue
        hits: list[tuple[ast.Call, str]] = []
        _bare_calls(tree, "", False, hits)
        for call, scope in hits:
            name = call.func.id  # type: ignore[attr-defined]
            findings.append({
                "rule_id": "ROUTER_BARE_DI_LOOKUP", "category": "BAD_LOGIC",
                "severity": "HIGH", "track": "architectural", "file": rel, "line": call.lineno,
                "symbol": scope or name,
                "message": f"Bare {name}() in router '{scope or '<module>'}' bypasses FastAPI dependency injection.",
                "suggested_fix": f"Add a parameter `x = Depends({name})` (or read from request.app.state).",
                "fp": f"router_di:{rel}:{call.lineno}:{name}",
            })
    return findings
