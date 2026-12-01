#!/usr/bin/env python3
"""Project-agnostic stack, tool, and requirements detection for Mini-CI."""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Mapping

PY_TOKEN = "__MINI_CI_PYTHON__"
DEFAULT_EXCLUDES = frozenset({
    ".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "node_modules", ".tox", "dist", "build", ".eggs", ".frontier", ".diagnostics",
})

_PYTEST_TOML_RE = re.compile(r"^\s*\[tool\.pytest(?:\.ini_options)?\]", re.MULTILINE)
_RUFF_TOML_RE = re.compile(r"^\s*\[tool\.ruff(?:\.[^\]]+)?\]", re.MULTILINE)
_REQ_INCLUDE_RE = re.compile(r"^(?:-r|--requirement)(?:\s+|=)(\S+)")
_PYTHON_MARKERS = (
    "pytest.ini", "conftest.py", "pyproject.toml", "setup.py", "setup.cfg",
    "manage.py", "requirements.txt",
)
_NESTED_REQ_CANDIDATES = (
    "requirements/local.txt", "requirements/dev.txt",
    "requirements/test.txt", "requirements/base.txt",
)


def load_config(root: Path) -> dict[str, Any]:
    """Load optional `.diagnostics/mini_ci.json` override config."""
    cfg_path = root / ".diagnostics" / "mini_ci.json"
    if not cfg_path.is_file():
        return {}
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{cfg_path} must contain a JSON object.")
    return raw


def discover_skill_test_dirs(root: Path) -> list[str]:
    """Return sorted relative POSIX paths of `*/tests` dirs containing `test_*.py`."""
    if not root.is_dir():
        return []
    found: list[str] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if (not entry.is_dir() or entry.name.startswith(".")
                or entry.name in DEFAULT_EXCLUDES or entry.name.endswith("-workspace")):
            continue
        tests_dir = entry / "tests"
        if tests_dir.is_dir() and any(tests_dir.glob("test_*.py")):
            found.append(f"{entry.name}/tests")
    return found


def _has_python_layout(root: Path) -> bool:
    if any((root / marker).is_file() for marker in _PYTHON_MARKERS):
        return True
    if any((root / rel).is_file() for rel in _NESTED_REQ_CANDIDATES):
        return True
    tests_dir = root / "tests"
    if tests_dir.is_dir() and any(tests_dir.glob("test_*.py")):
        return True
    return any(root.glob("test_*.py"))


def detect_layout(root: Path) -> str:
    """Auto-detect repository layout across Python, skills monorepo, and non-Python stacks."""
    if (root / ".github" / "scripts" / "validate_skills.py").is_file():
        return "skills_monorepo"
    if len(discover_skill_test_dirs(root)) >= 2:
        return "skills_monorepo"
    if _has_python_layout(root):
        return "python_repo"
    if (root / "package.json").is_file():
        return "node_repo"
    if (root / "go.mod").is_file():
        return "go_repo"
    if (root / "Cargo.toml").is_file():
        return "rust_repo"
    if (root / "pubspec.yaml").is_file():
        return "flutter_repo"
    return "python_repo"


def _read_pyproject(root: Path) -> str:
    pyproject = root / "pyproject.toml"
    return pyproject.read_text(encoding="utf-8", errors="replace") if pyproject.is_file() else ""


def has_pytest_manifest(root: Path) -> bool:
    """Return True when target repo declares pytest via ini, conftest, or pyproject.toml."""
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file():
        return True
    return bool(_PYTEST_TOML_RE.search(_read_pyproject(root)))


def has_ruff_manifest(root: Path) -> bool:
    """Return True when target repo declares ruff via ruff.toml or pyproject.toml."""
    if (root / "ruff.toml").is_file() or (root / ".ruff.toml").is_file():
        return True
    return bool(_RUFF_TOML_RE.search(_read_pyproject(root)))


def _venv_has_tool(python_bin: str, tool: str) -> bool:
    """Check whether `tool` is installed in the target interpreter's virtualenv."""
    if not python_bin or python_bin == PY_TOKEN:
        return False
    py_path = Path(python_bin)
    parent = py_path.parent
    if not parent.is_dir():
        return False
    for suffix in ("", ".exe", ".cmd", ".bat"):
        if (parent / f"{tool}{suffix}").is_file():
            return True
    venv_root = parent.parent
    win_pkg = venv_root / "Lib" / "site-packages" / tool
    if win_pkg.exists():
        return True
    posix_lib = venv_root / "lib"
    if posix_lib.is_dir():
        for py_dir in posix_lib.glob("python*"):
            if (py_dir / "site-packages" / tool).exists():
                return True
    return False


def effective_pip_packages(root: Path, config: Mapping[str, Any] | None = None) -> list[str]:
    """Return configured `pip_packages`, defaulting to `['pyyaml']` for `skills_monorepo`."""
    cfg = config or {}
    if "pip_packages" in cfg:
        return [str(p) for p in cfg["pip_packages"]]
    return ["pyyaml"] if detect_layout(root) == "skills_monorepo" else []


def _collect_req_tree(root_resolved: Path, current: Path, visited: set[Path], ordered: list[str]) -> None:
    if current in visited or not current.is_file():
        return
    try:
        rel = current.relative_to(root_resolved).as_posix()
    except ValueError:
        return
    visited.add(current)
    ordered.append(rel)
    for raw_line in current.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        match = _REQ_INCLUDE_RE.match(line)
        if match:
            child = (current.parent / match.group(1)).resolve()
            _collect_req_tree(root_resolved, child, visited, ordered)


def resolve_requirements_files(root: Path, config: Mapping[str, Any] | None = None) -> tuple[list[str], list[str]]:
    """Return `(entry_files, all_staged_files)` as POSIX relative paths, recursively resolving `-r`."""
    cfg = config or {}
    root_resolved = root.resolve()
    raw_entries = cfg.get("requirements_files")
    candidates: list[str] = []
    if raw_entries is not None:
        candidates = [str(p).replace("\\", "/") for p in raw_entries]
    elif (root / "requirements.txt").is_file():
        candidates = ["requirements.txt"]
    else:
        for rel in _NESTED_REQ_CANDIDATES:
            if (root / rel).is_file():
                candidates = [rel]
                break
    entries: list[str] = []
    staged: list[str] = []
    visited: set[Path] = set()
    for rel in candidates:
        target = (root_resolved / rel).resolve()
        try:
            norm = target.relative_to(root_resolved).as_posix()
        except ValueError:
            continue
        if target.is_file() and norm not in entries:
            entries.append(norm)
            _collect_req_tree(root_resolved, target, visited, staged)
    return entries, staged


def _target_to_step(root: Path, python_bin: str, target: str, use_pytest: bool) -> list[str]:
    if use_pytest:
        return [python_bin, "-m", "pytest", target]
    norm = target.replace("\\", "/")
    if (root / norm).is_dir():
        return [python_bin, "-m", "unittest", "discover", "-s", norm, "-p", "test_*.py", "-v"]
    if norm.endswith(".py"):
        return [python_bin, "-m", "unittest", "discover", "-s", Path(norm).parent.as_posix() or ".", "-p", Path(norm).name, "-v"]
    return [python_bin, "-m", "unittest", target, "-v"]


def _parse_config_steps(raw_steps: list[Any], python_bin: str) -> list[list[str]]:
    steps: list[list[str]] = []
    for item in raw_steps:
        tokens = [str(t) for t in item] if isinstance(item, list) else shlex.split(str(item))
        steps.append([python_bin if t == "{python}" else t for t in tokens])
    return steps


def _is_lint_step(step: list[str]) -> bool:
    """Return True when a configured CI step invokes a linter (ruff/flake8)."""
    if not step:
        return False
    head = Path(step[0]).name.lower()
    if head in ("ruff", "ruff.exe", "flake8", "flake8.exe"):
        return True
    return len(step) >= 3 and step[1] == "-m" and step[2] in ("ruff", "flake8")


def _non_python_steps(root: Path, layout: str) -> list[list[str]]:
    if layout == "node_repo":
        return [["npm", "test"]]
    if layout == "go_repo":
        return [["go", "test", "./..."]]
    if layout == "rust_repo":
        return [["cargo", "test"]]
    if layout == "flutter_repo":
        pubspec = (root / "pubspec.yaml").read_text(encoding="utf-8", errors="replace")
        return [["flutter", "test"]] if re.search(r"^\s*flutter\s*:", pubspec, re.MULTILINE) else [["dart", "test"]]
    return []


def _resolve_tool_availability(root: Path, python_bin: str, which_fn: Any) -> tuple[bool, bool, bool]:
    """Return `(use_pytest, has_venv_ruff, has_which_ruff)` without leaking host PATH."""
    pytest_manifest = has_pytest_manifest(root)
    if python_bin == PY_TOKEN:
        return pytest_manifest, has_ruff_manifest(root), False
    venv_pytest = _venv_has_tool(python_bin, "pytest")
    venv_ruff = _venv_has_tool(python_bin, "ruff")
    which_pytest = bool(which_fn("pytest")) if which_fn is not None else False
    which_ruff = bool(which_fn("ruff")) if which_fn is not None else False
    return pytest_manifest and (venv_pytest or which_pytest), venv_ruff, (not venv_ruff and which_ruff)


def build_ci_steps(
    root: Path,
    python_bin: str,
    *,
    config: Mapping[str, Any] | None = None,
    tests: list[str] | None = None,
    skip_lint: bool = False,
    which_fn: Any = None,
) -> list[list[str]]:
    """Build ordered CI command argv lists for `root`."""
    use_pytest, venv_ruff, which_ruff = _resolve_tool_availability(root, python_bin, which_fn)
    if tests:
        return [_target_to_step(root, python_bin, t, use_pytest) for t in tests]
    if (config or {}).get("steps"):
        steps = _parse_config_steps(config["steps"], python_bin)
        return [s for s in steps if not (skip_lint and _is_lint_step(s))]
    layout = detect_layout(root)
    if layout == "skills_monorepo":
        val = [[python_bin, ".github/scripts/validate_skills.py"]] if (root / ".github" / "scripts" / "validate_skills.py").is_file() else []
        return val + [[python_bin, "-m", "unittest", "discover", "-s", d, "-p", "test_*.py"] for d in discover_skill_test_dirs(root)]
    if layout != "python_repo":
        return _non_python_steps(root, layout)
    steps: list[list[str]] = []
    if not skip_lint:
        if venv_ruff:
            steps.append([python_bin, "-m", "ruff", "check", "."])
        elif which_ruff:
            steps.append(["ruff", "check", "."])
    if (root / "manage.py").is_file():
        steps.append([python_bin, "manage.py", "check"])
    if use_pytest:
        return steps + [[python_bin, "-m", "pytest"]]
    start_dir = "tests" if (root / "tests").is_dir() else "."
    return steps + [[python_bin, "-m", "unittest", "discover", "-s", start_dir, "-p", "test_*.py"]]


_WF_APT_RE = re.compile(r"apt-get\s+install\s+([^\n;&|#]+)")
_WF_PIP_RE = re.compile(r"pip3?\s+install\s+([^\n;&|#]+)")
_WF_PYVER_RE = re.compile(r"python-version\s*:\s*['\"]?(\d+\.\d+)['\"]?")
_APT_PKG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_-]*$")
_PIP_SPEC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\-\[\],<>=!~]*$")
_SKIP_PIP_PKGS = frozenset({"pip", "setuptools", "wheel", "."})


def _extract_pip_hints(tokens: list[str], root: Path, req_files: list[str], pip_pkgs: list[str]) -> bool:
    editable, idx = False, 0
    while idx < len(tokens):
        tok = tokens[idx].strip("'\"")
        if tok in ("-r", "--requirement") and idx + 1 < len(tokens):
            rel = tokens[idx + 1].strip("'\"").replace("\\", "/")
            if (root / rel).is_file() and rel not in req_files:
                req_files.append(rel)
            idx += 2
        elif tok in ("-e", "--editable") and idx + 1 < len(tokens):
            val = tokens[idx + 1].strip("'\"")
            editable = editable or val in (".", "./") or val.startswith(".[")
            idx += 2
        else:
            if not tok.startswith(("-", "$")) and tok.lower() not in _SKIP_PIP_PKGS and _PIP_SPEC_RE.match(tok) and tok not in pip_pkgs:
                pip_pkgs.append(tok)
            idx += 1
    return editable


def _parse_workflow_hints(root: Path) -> dict[str, Any]:
    wf_dir = root / ".github" / "workflows"
    apt: list[str] = []
    pip_pkgs: list[str] = []
    req_files: list[str] = []
    editable, image = False, None
    if wf_dir.is_dir():
        for wf in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
            text = wf.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ")
            if image is None and (m_py := _WF_PYVER_RE.search(text)):
                image = f"python:{m_py.group(1)}-slim"
            for m in _WF_APT_RE.finditer(text):
                apt.extend(t for t in m.group(1).split() if not t.startswith("-") and _APT_PKG_RE.match(t) and t not in apt)
            for m in _WF_PIP_RE.finditer(text):
                editable = _extract_pip_hints(m.group(1).split(), root, req_files, pip_pkgs) or editable
    return {"apt": apt, "pip": pip_pkgs, "reqs": req_files, "editable": editable, "image": image}


def scaffold_config(root: Path) -> dict[str, Any]:
    """Generate a `.diagnostics/mini_ci.json` dict from `.github/workflows/*.yml` and repo markers."""
    hints = _parse_workflow_hints(root)
    req_entries = hints["reqs"] or resolve_requirements_files(root, {})[0]
    pip_pkgs = list(dict.fromkeys([*effective_pip_packages(root, {}), *hints["pip"]]))
    steps = [["{python}" if t == PY_TOKEN else t for t in s] for s in build_ci_steps(root, PY_TOKEN)]
    cfg: dict[str, Any] = {"steps": steps}
    for key, val in (("requirements_files", req_entries), ("editable_install", hints["editable"]),
                     ("apt_packages", hints["apt"]), ("pip_packages", pip_pkgs), ("docker_image", hints["image"])):
        if val:
            cfg[key] = val
    return cfg


def write_init_config(root: Path, *, force: bool = False, dry_run: bool = False) -> int:
    """Scaffold `.diagnostics/mini_ci.json`; refuse to overwrite unless `force=True`."""
    cfg_path = root / ".diagnostics" / "mini_ci.json"
    payload = json.dumps(scaffold_config(root), indent=2) + "\n"
    if dry_run:
        print(payload, end="")
        return 0
    if cfg_path.exists() and not force:
        print(f"[diagnose ci --init] Refusing to overwrite existing {cfg_path} (pass --force to overwrite).", file=sys.stderr)
        return 2
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_bytes(payload.encode("utf-8"))
    print(f"[diagnose ci --init] Wrote {cfg_path}")
    return 0
