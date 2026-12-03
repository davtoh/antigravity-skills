#!/usr/bin/env python3
"""AST guard rules for silent shape skips, unsafe imwrite paths, and Windows DShow parity."""

import ast
from typing import Any

_SHAPE_ATTRS = frozenset({"shape", "ndim", "dim", "dims", "size", "channels", "dtype", "embedding_dim", "feat_dim"})
_LOG_CALLS = frozenset({"debug", "info", "warning", "warn", "error", "critical", "exception", "log", "print", "inc", "increment", "observe", "count"})
_UNSAFE_PATH_TOKENS = frozenset({
    "camera_id", "cam_id", "source_id", "device_id", "stream_id",
    "rtsp_url", "source_url", "video_url", "uri",
})
_SANITIZER_HINTS = ("sanitize", "slug", "safe_", "clean_name", "escape_filename")
_DSHOW_VIDEO_CLSID = "860bb310-5d01-11d0-bd3b-00a0c911ce86"
_DSHOW_PRIMARY_HINTS = (
    "cocreateinstance", "createclassenumerator", "icreatedevenum",
    "clsid_systemdeviceenum", "enumerate_dshow_com", "enumerate_dshow_ffmpeg",
    "list_devices",
)


def _test_checks_shape(test_node: ast.AST) -> bool:
    """Return True if an if-condition inspects tensor/array shape, ndim, or len()."""
    for sub in ast.walk(test_node):
        if isinstance(sub, ast.Attribute) and sub.attr in _SHAPE_ATTRS:
            return True
        if isinstance(sub, ast.Name) and any(tok in sub.id.lower() for tok in ("shape", "dim", "ndim")):
            return True
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "len":
            return True
    return False


def _has_observability_call(stmts: list[ast.stmt]) -> bool:
    """Return True if statements emit a log, warning, metric, or raise."""
    for stmt in stmts:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Raise):
                return True
            if isinstance(sub, ast.Call):
                fn = sub.func
                name = fn.attr.lower() if isinstance(fn, ast.Attribute) else (fn.id.lower() if isinstance(fn, ast.Name) else "")
                if name in _LOG_CALLS or any(k in name for k in ("log", "warn", "metric", "counter")):
                    return True
    return False


def _scan_loop_body(stmts: list[ast.stmt], rel: str, findings: list[dict[str, Any]]) -> None:
    for stmt in stmts:
        if isinstance(stmt, ast.If):
            has_continue = any(isinstance(b, ast.Continue) for b in stmt.body)
            if has_continue and _test_checks_shape(stmt.test) and not _has_observability_call(stmt.body):
                findings.append({
                    "rule_id": "SILENT_SHAPE_SKIP",
                    "category": "BAD_LOGIC",
                    "severity": "MEDIUM",
                    "track": "architectural",
                    "file": rel,
                    "line": stmt.lineno,
                    "symbol": "continue",
                    "message": "Shape/dimension-guarded 'continue' silently skips item without logging or metric.",
                    "suggested_fix": "Log a warning or increment a mismatch counter before 'continue'.",
                    "fp": f"shape_skip:{rel}:{stmt.lineno}",
                })
            _scan_loop_body(stmt.body, rel, findings)
            _scan_loop_body(stmt.orelse, rel, findings)


def check_silent_shape_skips(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Flag loop branches that skip mismatched shapes/dimensions with silent continue."""
    findings: list[dict[str, Any]] = []
    for rel, tree in parsed_files:
        for node in ast.walk(tree):
            if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                _scan_loop_body(node.body, rel, findings)
    return findings


def _fn_has_filename_sanitizer(fn_node: ast.AST) -> bool:
    """Return True if the scope uses re.sub, colon replacement, or a safe-name helper."""
    for sub in ast.walk(fn_node):
        if isinstance(sub, ast.Call):
            fn = sub.func
            if isinstance(fn, ast.Attribute):
                if fn.attr == "sub" and isinstance(fn.value, ast.Name) and fn.value.id == "re":
                    return True
                if fn.attr == "replace" and sub.args and isinstance(sub.args[0], ast.Constant) and sub.args[0].value == ":":
                    return True
                if any(h in fn.attr.lower() for h in _SANITIZER_HINTS):
                    return True
            elif isinstance(fn, ast.Name) and any(h in fn.id.lower() for h in _SANITIZER_HINTS):
                return True
        elif isinstance(sub, ast.Name) and any(h in sub.id.lower() for h in _SANITIZER_HINTS):
            return True
    return False


def _expr_uses_unsafe_path_token(expr: ast.AST, assigns: dict[str, ast.AST], depth: int = 0) -> str | None:
    """Return the first untrusted path token name referenced in expr (up to 3 local hops)."""
    if depth > 3:
        return None
    for sub in ast.walk(expr):
        if isinstance(sub, ast.Name):
            if sub.id.lower() in _UNSAFE_PATH_TOKENS:
                return sub.id
            if sub.id in assigns:
                hit = _expr_uses_unsafe_path_token(assigns[sub.id], assigns, depth + 1)
                if hit:
                    return hit
        elif isinstance(sub, ast.Attribute) and sub.attr.lower() in _UNSAFE_PATH_TOKENS:
            return sub.attr
    return None


def _is_cv2_imwrite_call(node: ast.AST) -> bool:
    """Return True if node is a `cv2.imwrite(...)` call with at least one argument."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "imwrite"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "cv2"
        and bool(node.args)
    )


def _collect_local_assigns(scope: ast.AST) -> dict[str, ast.AST]:
    """Map simple local variable names to their assigned AST value in scope."""
    assigns: dict[str, ast.AST] = {}
    for sub in ast.walk(scope):
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
            assigns[sub.targets[0].id] = sub.value
        elif isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name) and sub.value is not None:
            assigns[sub.target.id] = sub.value
    return assigns


def check_unsafe_imwrite_filenames(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Flag cv2.imwrite() paths interpolating unsanitized camera/source/URI identifiers."""
    findings: list[dict[str, Any]] = []
    for rel, tree in parsed_files:
        scopes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] or [tree]
        for scope in scopes:
            if _fn_has_filename_sanitizer(scope):
                continue
            assigns = _collect_local_assigns(scope)
            for node in ast.walk(scope):
                if not _is_cv2_imwrite_call(node):
                    continue
                token = _expr_uses_unsafe_path_token(node.args[0], assigns)
                if token:
                    findings.append({
                        "rule_id": "UNSAFE_IMWRITE_FILENAME",
                        "category": "BAD_LOGIC",
                        "severity": "HIGH",
                        "track": "tactical",
                        "file": rel,
                        "line": node.lineno,
                        "symbol": "cv2.imwrite",
                        "message": f"cv2.imwrite() path interpolates unsanitized '{token}'; ':' or '/' characters cause silent write failure on Windows.",
                        "suggested_fix": f"Sanitize '{token}' with re.sub(r'[^A-Za-z0-9._-]+', '_', str({token})) before building the filename.",
                        "fp": f"imwrite_unsafe:{rel}:{node.lineno}",
                    })
    return findings


def _tree_has_dshow_primary_enum(tree: ast.AST) -> bool:
    """Return True if a Python AST implements COM SystemDeviceEnum or FFmpeg dshow listing."""
    has_dshow_flag = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.lower()
            if any(h in low for h in _DSHOW_PRIMARY_HINTS):
                return True
            if low == "dshow":
                has_dshow_flag = True
        elif isinstance(node, ast.Name) and any(h in node.id.lower() for h in _DSHOW_PRIMARY_HINTS):
            return True
        elif isinstance(node, ast.Attribute) and any(h in node.attr.lower() for h in _DSHOW_PRIMARY_HINTS):
            return True
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(h in node.name.lower() for h in _DSHOW_PRIMARY_HINTS):
            return True
    return has_dshow_flag


def _find_dshow_registry_clsid_line(tree: ast.AST) -> int | None:
    """Return line number if AST uses winreg with the DirectShow video-input CLSID."""
    uses_winreg = False
    clsid_line: int | None = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == "winreg" for a in node.names):
            uses_winreg = True
        elif isinstance(node, ast.ImportFrom) and node.module == "winreg":
            uses_winreg = True
        elif isinstance(node, ast.Name) and node.id == "winreg":
            uses_winreg = True
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _DSHOW_VIDEO_CLSID in node.value.lower() and clsid_line is None:
                clsid_line = getattr(node, "lineno", 1)
    return clsid_line if (uses_winreg and clsid_line is not None) else None


def check_win_dshow_registry_only_enum(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Flag Windows camera enumeration relying solely on DirectShow registry CLSID without COM/FFmpeg."""
    if any(_tree_has_dshow_primary_enum(tree) for _, tree in parsed_files):
        return []
    findings: list[dict[str, Any]] = []
    for rel, tree in parsed_files:
        line = _find_dshow_registry_clsid_line(tree)
        if line is not None:
            findings.append({
                "rule_id": "WIN_DSHOW_REGISTRY_ONLY_ENUM",
                "category": "BAD_LOGIC",
                "severity": "HIGH",
                "track": "architectural",
                "file": rel,
                "line": line,
                "symbol": "winreg",
                "message": "Windows DirectShow registry CLSID omits @device_pnp_ physical UVC cameras and shifts cv2.CAP_DSHOW indices.",
                "suggested_fix": "Enumerate via COM SystemDeviceEnum (ICreateDevEnum::CreateClassEnumerator) or ffmpeg -f dshow first, keeping registry as last-resort fallback.",
                "fp": f"dshow_reg_only:{rel}:{line}",
            })
    return findings


def check_ast_guard_rules(parsed_files: list[tuple[str, ast.AST]]) -> list[dict[str, Any]]:
    """Run all Python AST guard rules (shape skips, unsafe imwrite paths, DShow registry parity)."""
    return (
        check_silent_shape_skips(parsed_files)
        + check_unsafe_imwrite_filenames(parsed_files)
        + check_win_dshow_registry_only_enum(parsed_files)
    )
