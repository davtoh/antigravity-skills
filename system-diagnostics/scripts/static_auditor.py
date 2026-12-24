#!/usr/bin/env python3
"""Modular Static Quality, Defect & Code Smell Auditor (system-diagnostics).

Scans repositories or subpaths for:
1. Virtualenv-native static type & lint errors (ruff, mypy, pyright, dart analyze)
2. Dynamic platform import smells (try..except ImportError ladders vs static sys.platform)
3. Callable & constructor signature smoke testing (catching initialization TypeErrors)
4. Modularity budget overruns (functions > 40L, classes > 12 methods, CSS !important)

Strictly token-budgeted: caps console output to top 5 issues per category to
prevent context window explosion during AI agent interactions.
"""

import ast
import contextlib
import ctypes
import enum
import importlib
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import audit_stages
    from defect_catalog import IGNORED_WORKSPACE_DIRS as IGNORED_DIRS
    from function_length import code_lines
    from git_files import not_ignored
    from platform_smells import audit_cross_os_smells
except ImportError:
    from . import audit_stages  # type: ignore[no-redef]
    from .defect_catalog import IGNORED_WORKSPACE_DIRS as IGNORED_DIRS  # type: ignore[no-redef]
    from .function_length import code_lines  # type: ignore[no-redef]
    from .git_files import not_ignored  # type: ignore[no-redef]
    from .platform_smells import audit_cross_os_smells  # type: ignore[no-redef]

PLATFORM_MODULE_HINTS = frozenset({
    "win32api", "win32con", "win32gui", "win32process", "_winreg", "winreg",
    "msvcrt", "ctypes.windll", "fcntl", "termios", "tty", "pty", "posix",
    "_xlmac", "AppKit", "Foundation", "objc",
})


def _find_py_files(target: Path) -> list[Path]:
    """Find all Python source files except build/cache directories and what git ignores (their code would be imported too)."""
    if target.is_file() and target.suffix == ".py":
        return [target]
    if not target.is_dir():
        return []
    return not_ignored(target, [
        p for p in target.rglob("*.py")
        if not any(part in IGNORED_DIRS for part in p.parts)
        and p.name != "setup.py"
    ])


_LIFECYCLE_TOKENS = ("pool", "manager", "source", "capture", "thread", "worker", "loop", "server", "stream", "watcher", "app", "lifecycle")


def _smoke_check_class(name: str, obj: Any, p: Path) -> dict[str, Any] | None:
    """Validate class signature and parameterless instantiation unless lifecycle/abstract."""
    if inspect.isabstract(obj) or getattr(obj, "_is_protocol", False) or issubclass(obj, (BaseException, enum.Enum, ctypes.Structure, ctypes.Union)):
        return None
    try:
        sig = inspect.signature(obj)
    except (ValueError, TypeError) as se:
        return {"type": "invalid_signature", "file": str(p), "line": 1, "message": f"Invalid class signature {name}: {se}"}
    req = [prm for prm in sig.parameters.values() if prm.default is inspect.Parameter.empty and prm.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)]
    has_lc = any(hasattr(obj, a) for a in ("stop", "close", "start", "run", "shutdown"))
    if req or has_lc or any(t in name.lower() for t in _LIFECYCLE_TOKENS):
        return None
    try:
        obj()
    except TypeError as te:
        try:
            _, lineno = inspect.getsourcelines(obj)
        except (OSError, TypeError):
            lineno = 1
        return {"type": "initialization_type_error", "file": str(p), "line": lineno, "message": f"Initialization TypeError in {name}(): {te}"}
    except Exception:
        pass
    return None


def _smoke_check_member(mod_name: str, name: str, obj: Any, p: Path) -> dict[str, Any] | None:
    """Safely inspect one module member; skip lazy proxies (e.g., Django LazySettings)."""
    try:
        is_cls = inspect.isclass(obj)
        owner = getattr(obj, "__module__", None)
        is_fn = not is_cls and inspect.isfunction(obj)
    except Exception:
        return None
    if owner != mod_name:
        return None
    if is_cls:
        return _smoke_check_class(name, obj, p)
    if is_fn:
        try:
            inspect.signature(obj)
        except (ValueError, TypeError) as se:
            return {"type": "invalid_signature", "file": str(p), "line": 1, "message": f"Invalid function signature {name}: {se}"}
    return None


def audit_callable_smoke(target: Path, files: list[Path] | None = None) -> list[dict[str, Any]]:
    """Inspect Python signatures and instantiate parameterless classes to detect TypeErrors (*files*: already found ones)."""
    issues: list[dict[str, Any]] = []
    root = target if target.is_dir() else target.parent
    while (root / "__init__.py").is_file() and root.parent != root:
        root = root.parent
    if (root_str := str(root.resolve())) not in sys.path:
        sys.path.insert(0, root_str)
    for p in _find_py_files(target) if files is None else files:
        try:
            ast.parse(p.read_text(encoding="utf-8", errors="replace"), filename=str(p))
        except SyntaxError as err:
            issues.append({"type": "syntax_error", "file": str(p), "line": err.lineno or 1, "message": f"SyntaxError: {err.msg}"})
            continue
        try:
            with contextlib.redirect_stdout(sys.stderr):  # imported code may print; stdout may be `--json`
                mod = importlib.import_module(".".join(p.relative_to(root).with_suffix("").parts))
                members = list(vars(mod).items())
        except (Exception, SystemExit):  # a script that exits on import must not end the audit
            continue
        for name, obj in members:
            with contextlib.redirect_stdout(sys.stderr):
                issue = _smoke_check_member(mod.__name__, name, obj, p)
            if issue:
                issues.append(issue)
    return issues


def audit_platform_smells(target: Path, files: list[Path] | None = None) -> list[dict[str, Any]]:
    """Detect dynamic try..except ImportError ladders on platform-specific modules."""
    py_files = _find_py_files(target) if files is None else files
    smells: list[dict[str, Any]] = []

    for p in py_files:
        try:
            code = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(code, filename=str(p))
        except Exception:
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                catches_import_error = False
                for handler in node.handlers:
                    if handler.type:
                        for h_node in ast.walk(handler.type):
                            if isinstance(h_node, ast.Name) and h_node.id in ("ImportError", "ModuleNotFoundError"):
                                catches_import_error = True
                                break
                if catches_import_error:
                    for body_item in node.body:
                        for imp_node in ast.walk(body_item):
                            mod_name = ""
                            if isinstance(imp_node, ast.Import):
                                for alias in imp_node.names:
                                    mod_name = alias.name
                            elif isinstance(imp_node, ast.ImportFrom) and imp_node.module:
                                mod_name = imp_node.module
                            if mod_name and (mod_name in PLATFORM_MODULE_HINTS or any(mod_name.startswith(h) for h in PLATFORM_MODULE_HINTS)):
                                smells.append({
                                    "type": "dynamic_platform_import_ladder",
                                    "file": str(p),
                                    "line": node.lineno,
                                    "message": f"Dynamic try..except on platform module '{mod_name}'. Use static guard `if sys.platform == 'win32':` instead.",
                                })
        smells.extend(audit_cross_os_smells(tree, p))
    return smells


def run_static_typecheckers(target: Path, py_bin: str, only: str | None = None, timeout: float = 120.0) -> tuple[int, list[str]]:
    """Execute ruff/mypy stages (see audit_stages) on Python targets with token-capped output."""
    return audit_stages.run_typecheck_stages(target, py_bin, only, timeout)


def _opt_int(args: Any, name: str) -> int | None:
    """Return integer attribute from args, ignoring unset or MagicMock values."""
    val = getattr(args, name, None)
    return val if isinstance(val, int) and not isinstance(val, bool) else None


def audit_modularity_budgets(
    target: Path,
    *,
    max_lines: int = 350,
    max_fn_lines: int = 40,
    max_methods: int = 12,
    files: list[Path] | None = None,
) -> list[dict[str, Any]]:
    """Flag files, classes, and functions exceeding modularity line or method budgets."""
    issues: list[dict[str, Any]] = []
    for p in _find_py_files(target) if files is None else files:
        try:
            code = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(code, filename=str(p))
        except Exception:
            continue
        lines = len(code.splitlines())
        if lines >= max_lines:
            issues.append({"type": "file_budget_overrun", "file": str(p), "line": 1, "message": f"File has {lines} lines (budget < {max_lines})."})
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and getattr(node, "end_lineno", None):
                if (span := code_lines(code, node)) > max_fn_lines:
                    issues.append({"type": "function_budget_overrun", "file": str(p), "line": node.lineno, "message": f"Function '{node.name}' is {span} lines (budget <= {max_fn_lines})."})
            elif isinstance(node, ast.ClassDef):
                methods = sum(1 for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)))
                if methods > max_methods:
                    issues.append({"type": "class_budget_overrun", "file": str(p), "line": node.lineno, "message": f"Class '{node.name}' has {methods} methods (budget <= {max_methods})."})
    return issues


def _print_audit_report(target: Path, results: dict[str, Any], line_cnt: int | None) -> None:
    """Render token-capped console summary for cmd_audit."""
    print(f"\n=== Static Quality & Defect Audit ({target.name}) ===")
    if line_cnt is not None:
        tag = "HARD >=500L" if line_cnt >= 500 else ("WARN >=350L" if line_cnt >= 350 else "OK <350L")
        print(f"  [lines] {target.name}: {line_cnt} lines ({tag})")
    for log in results["typecheck_logs"]:
        print(f"  {log}")
    if results["issues"]:
        print(f"\n[Latent Defects & Smells Flagged: {len(results['issues'])}]")
        for issue in results["issues"][:5]:
            p_rel = os.path.relpath(issue["file"], str(target)).replace("\\", "/") if target.is_dir() else Path(issue["file"]).name
            print(f"  - [{issue['type']}] {p_rel}:{issue['line']} -> {issue['message']}")
        if len(results["issues"]) > 5:
            print(f"  ... and {len(results['issues']) - 5} more issue(s) omitted to conserve tokens (use --json for full list).")
    else:
        print("  ✓ Zero latent defects or platform smells detected.")
    skipped = f" ({' and '.join(results['not_run'])} not run)" if results["not_run"] and results["status"] == "PASS" else ""
    print(f"\nAudit Result: {results['status']}{skipped}\n")


def _checks_not_run(logs: list[str]) -> list[str]:
    """What nobody checked because the tool is not installed; ``status`` stays PASS for the programs that compare it."""
    return [label for tool, label in (("ruff", "lint"), ("mypy", "types")) if any(ln.startswith(f"[{tool}] SKIPPED") for ln in logs)]


def _stage_timeout(args: Any) -> float:
    val = getattr(args, "stage_timeout", None)
    return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0 else audit_stages.DEFAULT_STAGE_TIMEOUT


def _smells_stage(target: Path, files: list[Path]) -> list[dict[str, Any]]:
    audit_stages.mark_stage("smells")
    return audit_platform_smells(target, files)


def run_audit_report(target: Path, py_bin: str, args: Any) -> tuple[int, dict[str, Any], int | None]:
    """Run static audit checks for one target and return `(exit_code, report_dict, line_count)`."""
    only = getattr(args, "only", None) if isinstance(getattr(args, "only", None), str) else None
    typecheck = getattr(args, "typecheck", None)
    do_all = not (getattr(args, "callable_smoke", False) or getattr(args, "smells", False) or typecheck is True or only)
    tc_on = (do_all and typecheck is not False) or typecheck is True or only in ("ruff", "mypy")
    smells_on = do_all or getattr(args, "smells", False) or only == "smells"
    results: dict[str, Any] = {"target": str(target), "issues": [], "typecheck_logs": [], "status": "PASS"}
    line_cnt = len(target.read_text(encoding="utf-8", errors="replace").splitlines()) if target.is_file() else None
    if line_cnt is not None:
        results["line_count"] = line_cnt
    overall_code = 0
    if not target.exists():
        results["issues"].append({"type": "missing_file", "file": str(target), "line": 0, "message": "Target path does not exist."})
        results["status"], overall_code = "DEFECTS_FOUND", 1
    elif tc_on:
        tc_only = only if only in ("ruff", "mypy") else None
        tc_code, results["typecheck_logs"] = run_static_typecheckers(target, py_bin, tc_only, _stage_timeout(args))
        if tc_code != 0:
            overall_code, results["status"] = max(overall_code, tc_code), "DEFECTS_FOUND"
    results["not_run"] = _checks_not_run(results["typecheck_logs"])
    max_l, max_fn = _opt_int(args, "max_lines"), _opt_int(args, "max_fn_lines")
    files = _find_py_files(target)  # once: it asks git
    checks = (
        (smells_on, _smells_stage(target, files), getattr(args, "strict", False)),
        (do_all or getattr(args, "callable_smoke", False), audit_callable_smoke(target, files), True),
        (do_all and only is None or max_l is not None or max_fn is not None, audit_modularity_budgets(target, max_lines=max_l or 350, max_fn_lines=max_fn or 40, files=files), getattr(args, "strict", False) or max_l is not None or max_fn is not None),
    )
    for enabled, found, fail_on in checks:
        if enabled and found:
            results["issues"].extend(found)
            results["status"] = "DEFECTS_FOUND"
            overall_code = max(overall_code, 1) if fail_on else overall_code
    return overall_code, results, line_cnt


def cmd_audit(target: Path, py_bin: str, args: Any) -> int:
    """Entrypoint for `diagnose.py audit` subcommand."""
    overall_code, results, line_cnt = run_audit_report(target, py_bin, args)
    if getattr(args, "json", False):
        print(json.dumps(results, indent=2))
        return overall_code
    _print_audit_report(target, results, line_cnt)
    return overall_code


def register_parser(subparsers: Any) -> Any:
    """Register 'audit' subparser into diagnose.py CLI."""
    p_aud = subparsers.add_parser("audit", help="Static quality, defect, typecheck and code smell audit")
    p_aud.add_argument("--path", "--root", dest="path", nargs="+", default=None, help="Root directory or file(s) to audit")
    p_aud.add_argument("--typecheck", action="store_true", help="Run virtualenv typecheckers (ruff/mypy)")
    p_aud.add_argument("--no-typecheck", action="store_false", dest="typecheck", help="Skip typecheckers")
    p_aud.set_defaults(typecheck=None)
    p_aud.add_argument("--smells", action="store_true", help="Scan for platform import smells")
    p_aud.add_argument("--callable-smoke", action="store_true", help="Run callable signature and constructor smoke checks")
    p_aud.add_argument("--only", choices=("smells", "ruff", "mypy"), default=None, help="Run a single stage only")
    p_aud.add_argument("--stage-timeout", type=float, default=120.0, help="Per-stage timeout in seconds (default 120)")
    p_aud.add_argument("--json", action="store_true", help="Output JSON report")
    p_aud.add_argument("--strict", action="store_true", help="Exit code 1 if any smells or defects found")
    p_aud.add_argument("--max-lines", type=int, default=None, help="Custom file line-count ceiling (fails if >= N)")
    p_aud.add_argument("--max-fn-lines", type=int, default=None, help="Custom function line-count ceiling (default: 40)")
    return p_aud

