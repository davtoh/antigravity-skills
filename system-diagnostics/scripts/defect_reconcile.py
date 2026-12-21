"""Git safety helpers and AST-based defect reconciliation for the defect catalog."""

import ast
import subprocess
from pathlib import Path
from typing import Any, Optional

IGNORED_WORKSPACE_DIRS: frozenset[str] = frozenset({
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules", "vendor", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", "_build",
    "out", "target", ".idea", ".vscode", "scratch", "coverage", "htmlcov",
    "migrations", ".refactor", ".diagnostics", ".frontier", "evals",
})
IGNORED_RECONCILE_DIRS = IGNORED_WORKSPACE_DIRS
DEFAULT_SCAN_EXCLUDE_GLOBS: tuple[str, ...] = (
    ".frontier/", ".diagnostics/", ".TODO/archive/", "evals/",
)


def is_excluded_rel_path(rel_path: str, extra_excludes: tuple[str, ...] = ()) -> bool:
    """Return True when POSIX-normalized `rel_path` matches default or extra excluded prefixes."""
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    if not norm:
        return False
    padded = f"/{norm}/"
    for raw in (*DEFAULT_SCAN_EXCLUDE_GLOBS, *extra_excludes):
        token = raw.replace("\\", "/").strip("/")
        if token and f"/{token}/" in padded:
            return True
    return False


def git_changed_files(target: Path, extensions: tuple[str, ...]) -> list[Path] | None:
    """Return existing git-changed/untracked files under `target`, or None if git is unavailable."""
    base = target if target.is_dir() else target.parent
    try:
        top_res = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=base,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5.0, check=False,
        )
        if top_res.returncode != 0:
            return None
        repo_root = Path(top_res.stdout.strip()).resolve()
        res = subprocess.run(
            ["git", "status", "--porcelain", "-z", "-uall"], cwd=repo_root,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10.0, check=False,
        )
        if res.returncode != 0:
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    target_res = target.resolve()
    entries = res.stdout.split("\0")
    out: list[Path] = []
    idx = 0
    while idx < len(entries):
        entry = entries[idx]
        idx += 1
        if len(entry) < 4:
            continue
        code, rel = entry[:2], entry[3:]
        if code[0] in ("R", "C"):
            idx += 1  # skip original path in rename/copy NUL pair
        if code in (" D", "D ", "DD"):
            continue
        p = (repo_root / rel).resolve()
        if p.is_file() and p.suffix in extensions and p.is_relative_to(target_res):
            rel_t = p.relative_to(target_res).as_posix() if target_res.is_dir() else p.name
            if not any(part in IGNORED_WORKSPACE_DIRS for part in p.relative_to(repo_root).parts) and not is_excluded_rel_path(rel_t):
                out.append(p)
    return out


def check_git_dirty(workspace: Path) -> tuple[bool, list[str]]:
    """Check working tree for uncommitted changes, ignoring .diagnostics/ and .refactor/."""
    try:
        res = subprocess.run(["git", "status", "--porcelain"], cwd=workspace, capture_output=True, text=True, timeout=5.0, check=False)
        if res.returncode != 0:
            return False, []
    except Exception:
        return False, []
    dirty = [
        line[3:].strip().replace("\\", "/") for line in res.stdout.splitlines()
        if len(line.strip()) >= 3 and not line[3:].strip().replace("\\", "/").startswith((".diagnostics/", ".refactor/"))
    ]
    return len(dirty) > 0, dirty


def checkout_micro_branch(workspace: Path, branch_name: str) -> tuple[bool, str]:
    """Create and checkout micro-branch for defect isolation."""
    for flag in (["-b", branch_name], [branch_name]):
        try:
            res = subprocess.run(["git", "checkout", *flag], cwd=workspace, capture_output=True, text=True, timeout=5.0, check=False)
            if res.returncode == 0:
                return True, branch_name
        except Exception as exc:
            return False, str(exc)
    return False, f"Failed to checkout {branch_name}"


def _find_symbol_lineno(tree: ast.AST, symbol: str) -> Optional[int]:
    """Locate line number of `symbol` or `ClassName.method_name` in parsed AST."""
    if "." in symbol:
        cls_target, meth_target = symbol.split(".", 1)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == cls_target:
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name == meth_target:
                        return child.lineno
    short = symbol.split(".")[-1]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in (symbol, short):
            return node.lineno
    return None


def reconcile_defect(workspace: Path, defect: dict[str, Any]) -> dict[str, Any]:
    """Reconcile defect file and line number dynamically if code moved during refactoring."""
    target_path = workspace / defect.get("file", "")
    symbol = defect.get("symbol", "")
    if target_path.is_file() and target_path.suffix == ".py":
        try:
            lineno = _find_symbol_lineno(ast.parse(target_path.read_text(encoding="utf-8", errors="replace")), symbol)
            if lineno is not None:
                defect["line"] = lineno
        except Exception:
            pass
        return defect

    short = symbol.split(".")[-1] if symbol else ""
    if short:
        for p in workspace.rglob("*.py"):
            if any(part in IGNORED_RECONCILE_DIRS for part in p.parts):
                continue
            try:
                content = p.read_text(encoding="utf-8", errors="replace")
                if short in content:
                    lineno = _find_symbol_lineno(ast.parse(content), symbol)
                    if lineno is not None:
                        defect["file"] = str(p.relative_to(workspace)).replace("\\", "/")
                        defect["line"] = lineno
                        return defect
            except Exception:
                continue
    return defect
