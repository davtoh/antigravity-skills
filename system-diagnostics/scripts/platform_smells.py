#!/usr/bin/env python3
"""Cross-OS AST smell checks (unguarded POSIX exec-bit and raw read_bytes size checks)."""

import ast
from pathlib import Path
from typing import Any

_POSIX_EXEC_NAMES = frozenset({"S_IXUSR", "S_IXGRP", "S_IXOTH"})
_SIZE_ASSERT_NAMES = frozenset({
    "assertLess", "assertLessEqual", "assertGreater", "assertGreaterEqual",
    "assertEqual", "assertNotEqual",
})


def _is_platform_guard_expr(node: ast.AST) -> bool:
    """Return True if an expression references os.name, sys.platform, or platform.system."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name):
            if (sub.value.id, sub.attr) in {("os", "name"), ("sys", "platform"), ("platform", "system")}:
                return True
    return False


def _has_platform_skip_decorator(node: ast.AST) -> bool:
    """Return True if a function/class has a skipIf/skipUnless decorator referencing OS."""
    for dec in getattr(node, "decorator_list", ()):
        if _is_platform_guard_expr(dec):
            return True
    return False


def _is_posix_exec_bitand(node: ast.AST) -> bool:
    """Return True for `*.st_mode & <exec_mask>` expressions."""
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.BitAnd):
        return False
    sides = (node.left, node.right)
    has_st_mode = any(isinstance(s, ast.Attribute) and s.attr == "st_mode" for s in sides)
    if not has_st_mode:
        return False
    for s in sides:
        if isinstance(s, ast.Constant) and isinstance(s.value, int) and (s.value & 0o111):
            return True
        if isinstance(s, ast.Attribute) and s.attr in _POSIX_EXEC_NAMES:
            return True
        if isinstance(s, ast.Name) and s.id in _POSIX_EXEC_NAMES:
            return True
    return False


def _is_raw_read_bytes_len(node: ast.AST) -> bool:
    """Return True for `len(<expr>.read_bytes())` without line-ending normalization."""
    if not isinstance(node, ast.Call):
        return False
    if not (isinstance(node.func, ast.Name) and node.func.id == "len" and len(node.args) == 1):
        return False
    arg = node.args[0]
    return (
        isinstance(arg, ast.Call)
        and isinstance(arg.func, ast.Attribute)
        and arg.func.attr == "read_bytes"
    )


def _walk_cross_os(node: ast.AST, path_str: str, guarded: bool, smells: list[dict[str, Any]]) -> None:
    """Recursively scan an AST for unguarded POSIX-only checks."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        if _has_platform_skip_decorator(node):
            guarded = True
    if isinstance(node, ast.If) and _is_platform_guard_expr(node.test):
        for child in node.body:
            _walk_cross_os(child, path_str, True, smells)
        for child in node.orelse:
            _walk_cross_os(child, path_str, True, smells)
        return
    if not guarded and _is_posix_exec_bitand(node):
        smells.append({
            "type": "unguarded_posix_exec_bit",
            "file": path_str,
            "line": getattr(node, "lineno", 1),
            "message": "Unguarded POSIX execute-bit check on st_mode (always 0 for extensionless files on Windows). Guard with `if os.name != 'nt':`.",
        })
    if isinstance(node, ast.Compare):
        if any(_is_raw_read_bytes_len(x) for x in (node.left, *node.comparators)):
            smells.append({
                "type": "raw_read_bytes_size_check",
                "file": path_str,
                "line": getattr(node, "lineno", 1),
                "message": "Comparing raw `len(path.read_bytes())` drifts across LF/CRLF checkouts. Normalize with `.replace(b'\\r\\n', b'\\n')`.",
            })
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _SIZE_ASSERT_NAMES:
        if any(_is_raw_read_bytes_len(a) for a in node.args):
            smells.append({
                "type": "raw_read_bytes_size_check",
                "file": path_str,
                "line": getattr(node, "lineno", 1),
                "message": "Asserting raw `len(path.read_bytes())` drifts across LF/CRLF checkouts. Normalize with `.replace(b'\\r\\n', b'\\n')`.",
            })
    for child in ast.iter_child_nodes(node):
        _walk_cross_os(child, path_str, guarded, smells)


def audit_cross_os_smells(tree: ast.AST, path: Path) -> list[dict[str, Any]]:
    """Return cross-OS AST smells for one parsed Python module."""
    smells: list[dict[str, Any]] = []
    _walk_cross_os(tree, str(path), False, smells)
    return smells
