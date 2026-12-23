#!/usr/bin/env python3
"""Clock-domain precision checks extracted from `cross_module_rules.py`."""

from __future__ import annotations

import ast
import re
from typing import Any

try:
    from ast_walk import walk
except ImportError:
    from .ast_walk import walk  # type: ignore[no-redef]

_EPOCH_KEY_RE = re.compile(
    r"^(?:ts|timestamp|epoch|now|time|wall(?:_?time)?|date|created_at|updated_at|recorded_at|event_ts|unix_ts|at)$",
    re.IGNORECASE,
)
_EPOCH_VAR_RE = re.compile(
    r"(?:^|_)(?:ts|timestamp|epoch|wall(?:_?time)?|created_at|updated_at|recorded_at|event_ts|unix_ts|time_sec|now_ts)(?:$|_)",
    re.IGNORECASE,
)
_TIMING_CALL_NAMES = frozenset({"min", "max", "sleep", "wait", "abs"})
_MATH_PARENTS = (ast.BinOp, ast.Compare, ast.AugAssign)


def _imported_time_aliases(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "time":
            for alias in node.names:
                if alias.name == "time":
                    names.add(alias.asname or alias.name)
    return names


def _is_wall_time_call(node: ast.AST, time_aliases: set[str]) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        return node.func.value.id == "time" and node.func.attr == "time"
    return isinstance(node.func, ast.Name) and node.func.id in time_aliases


def _find_scope_node(tree: ast.AST, scope: str) -> ast.AST | None:
    if not scope:
        return tree
    cls_name, fn_name = scope.split(".", 1) if "." in scope else (None, scope)
    for node in getattr(tree, "body", ()):
        if cls_name and isinstance(node, ast.ClassDef) and node.name == cls_name:
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name == fn_name:
                    return member
        elif not cls_name and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == fn_name:
            return node
    return None


def _build_parents(root: ast.AST) -> dict[ast.AST, ast.AST]:
    parents: dict[ast.AST, ast.AST] = {}
    for parent in walk(root):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    return parents


def _var_used_in_math(scope_node: ast.AST, parents: dict[ast.AST, ast.AST], var_name: str) -> bool:
    for node in walk(scope_node):
        if isinstance(node, ast.Name) and node.id == var_name and isinstance(node.ctx, ast.Load):
            parent = parents.get(node)
            if isinstance(parent, _MATH_PARENTS):
                return True
            if isinstance(parent, ast.Call):
                callee = parent.func.id if isinstance(parent.func, ast.Name) else (
                    parent.func.attr if isinstance(parent.func, ast.Attribute) else ""
                )
                if callee in _TIMING_CALL_NAMES:
                    return True
    return False


def _is_independent_epoch_use(
    call: ast.Call,
    scope_node: ast.AST,
    parents: dict[ast.AST, ast.AST],
) -> bool:
    """Return True only when `time.time()` is serialized as an epoch field, never mixed into math."""
    parent = parents.get(call)
    if isinstance(parent, ast.Dict):
        for key, val in zip(parent.keys, parent.values):
            if val is call and isinstance(key, ast.Constant) and isinstance(key.value, str):
                return bool(_EPOCH_KEY_RE.match(key.value.strip()))
        return False
    if isinstance(parent, ast.keyword) and parent.value is call and parent.arg:
        return bool(_EPOCH_KEY_RE.match(parent.arg))
    if isinstance(parent, ast.Assign) and parent.value is call and len(parent.targets) == 1:
        target = parent.targets[0]
        if isinstance(target, ast.Name) and _EPOCH_VAR_RE.search(target.id):
            return not _var_used_in_math(scope_node, parents, target.id)
        if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant) and isinstance(target.slice.value, str):
            return bool(_EPOCH_KEY_RE.match(target.slice.value.strip()))
        if isinstance(target, ast.Attribute) and _EPOCH_VAR_RE.search(target.attr):
            return True
    if isinstance(parent, ast.AnnAssign) and parent.value is call and isinstance(parent.target, ast.Name):
        return bool(_EPOCH_VAR_RE.search(parent.target.id)) and not _var_used_in_math(scope_node, parents, parent.target.id)
    if isinstance(parent, ast.Call):
        callee = parent.func.id if isinstance(parent.func, ast.Name) else (
            parent.func.attr if isinstance(parent.func, ast.Attribute) else ""
        )
        if callee in ("int", "round", "float", "str"):
            return _is_independent_epoch_use(parent, scope_node, parents)
    return False


def _scope_only_serializes_epoch(tree: ast.AST, scope: str, time_aliases: set[str]) -> bool:
    scope_node = _find_scope_node(tree, scope)
    if scope_node is None:
        return False
    parents = _build_parents(scope_node)
    calls = [n for n in walk(scope_node) if _is_wall_time_call(n, time_aliases)]
    if not calls:
        return False
    return all(_is_independent_epoch_use(c, scope_node, parents) for c in calls)


_MIXED_CLOCK_FIX = "Unify elapsed/deadline timing on time.monotonic() and reserve time.time() for wall-clock/epoch timestamps."


def _emit_mixed_clock(add_fn: Any, line: int, sym: str, msg: str, fp: str) -> None:
    add_fn("MIXED_CLOCK_DOMAIN", "BAD_LOGIC", "HIGH", "architectural", line, sym, msg, _MIXED_CLOCK_FIX, fp)


def check_mixed_clock_domains(
    rel_path: str,
    time_calls: list[tuple[int, str]],
    monotonic_calls: list[tuple[int, str]],
    add_fn: Any,
    timing_re: Any,
    tree: ast.AST | None = None,
) -> None:
    """Flag mixed `time.time()` and `time.monotonic()` in a scope or timing module (exempts pure epoch serialization)."""
    if not (time_calls and monotonic_calls):
        return
    by_scope_m = {s: ln for ln, s in monotonic_calls}
    time_calls = [(ln, s) for ln, s in time_calls if s in by_scope_m or not any(k in s.lower() for k in ("wall", "epoch"))]
    if not time_calls:
        return
    aliases = _imported_time_aliases(tree) if tree is not None else set()
    by_scope_t = {s: ln for ln, s in time_calls}
    shared = sorted(set(by_scope_t) & set(by_scope_m))
    if shared:
        for sc in shared:
            if tree is not None and _scope_only_serializes_epoch(tree, sc, aliases):
                continue
            msg = f"Mixed clock domains in '{sc or rel_path}': time.time() (L{by_scope_t[sc]}) and time.monotonic() (L{by_scope_m[sc]})."
            _emit_mixed_clock(add_fn, min(by_scope_t[sc], by_scope_m[sc]), sc or rel_path, msg, f"clock:{sc}")
    elif timing_re.search(rel_path):
        if tree is not None and all(_scope_only_serializes_epoch(tree, s, aliases) for _, s in time_calls):
            return
        t_ln, m_ln = time_calls[0][0], monotonic_calls[0][0]
        msg = f"Timing/worker module mixes time.time() (L{t_ln}) and time.monotonic() (L{m_ln})."
        _emit_mixed_clock(add_fn, min(t_ln, m_ln), rel_path, msg, f"clock:{rel_path}")
