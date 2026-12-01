#!/usr/bin/env python3
"""Project-agnostic, stdlib-only local Mini-CI runner (`diagnose.py ci`)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Mapping

import mini_ci_flake
from mini_ci_detect import (
    DEFAULT_EXCLUDES, PY_TOKEN, build_ci_steps, detect_layout,
    discover_skill_test_dirs, effective_pip_packages, load_config, resolve_requirements_files, write_init_config,
)

DEFAULT_DOCKER_IMAGE = "python:3.12-slim"
_WIN_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/]?(.*)$")


def windows_to_wsl_path(path: str | Path) -> str:
    """Convert a Windows drive path (e.g. `C:\\repo`) to `/mnt/c/repo`."""
    text = str(path)
    match = _WIN_DRIVE_RE.match(text)
    if not match:
        return text.replace("\\", "/")
    drive, rest = match.group(1).lower(), match.group(2).replace("\\", "/").lstrip("/")
    return f"/mnt/{drive}/{rest}" if rest else f"/mnt/{drive}"


def select_linux_backend(preferred: str = "auto", *, is_windows: bool | None = None, which_fn: Any = shutil.which) -> str:
    """Select Linux execution backend (`wsl` or `docker`)."""
    if preferred in ("wsl", "docker"):
        return preferred
    if preferred != "auto":
        raise ValueError(f"Unsupported Linux backend: {preferred}")
    on_win = (os.name == "nt") if is_windows is None else is_windows
    if on_win and (which_fn("wsl.exe") or which_fn("wsl")):
        return "wsl"
    if which_fn("docker"):
        return "docker"
    raise RuntimeError("No Linux backend available (install WSL or Docker).")


def create_clean_snapshot(root: Path, dest: Path | None = None, exclude_dirs: Iterable[str] | None = None) -> Path:
    """Copy `root` into an isolated temp snapshot without VCS/venv/cache dirs."""
    excludes = set(DEFAULT_EXCLUDES) | set(exclude_dirs or ())
    target = dest if dest is not None else Path(tempfile.mkdtemp(prefix="mini_ci_snap_"))
    shutil.copytree(root, target, ignore=lambda _c, names: {n for n in names if n in excludes}, symlinks=True, dirs_exist_ok=True)
    return target


def _chrome_stress_env(simulate_ci_chrome: bool = False, stress: bool = False) -> dict[str, str]:
    extra: dict[str, str] = {}
    if simulate_ci_chrome:
        extra.update({"CI_SIMULATE_CHROME": "1", "CI_SIMULATE_CHROME_DELAY": "0.5", "CHROME_NO_SANDBOX": "1", "HEADLESS": "1"})
    if stress:
        extra.update({"CI_SIMULATE_CHROME": "1", "CI_STRESS": "1", "CI_SIMULATE_CHROME_DELAY": "1.0", "CHROME_NO_SANDBOX": "1", "HEADLESS": "1"})
    return extra


def build_fast_env(base_env: Mapping[str, str] | None = None, config: Mapping[str, Any] | None = None, simulate_ci_chrome: bool = False) -> dict[str, str]:
    """Construct clean host CI environment without mutating caller env."""
    env = dict(base_env if base_env is not None else os.environ)
    env.update({"CI": "true", "MPLBACKEND": "Agg", "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"})
    env.update(_chrome_stress_env(simulate_ci_chrome=simulate_ci_chrome))
    for key, val in (config or {}).get("env", {}).items():
        env[str(key)] = str(val)
    return env


def _build_linux_extra_env(config: Mapping[str, Any] | None, *, simulate_ci_chrome: bool = False, stress: bool = False) -> dict[str, str]:
    env = _chrome_stress_env(simulate_ci_chrome=simulate_ci_chrome, stress=stress)
    for key, val in (config or {}).get("env", {}).items():
        env[str(key)] = str(val)
    return env


def _render_shell_step(step: list[str], py_var: str = '"$PY_BIN"') -> str:
    return " ".join(py_var if tok == PY_TOKEN else shlex.quote(tok) for tok in step)


def _wsl_venv_lines(req_entries: list[str], hash_files: list[str], pip_pkgs: list[str], apt_pkgs: list[str], editable: bool) -> list[str]:
    extra = " ".join(shlex.quote(p) for p in pip_pkgs)
    apt_hint = " ".join(["python3-venv", *apt_pkgs])
    cat_parts = [f"[ -f {shlex.quote(f)} ] && cat {shlex.quote(f)};" for f in hash_files]
    hash_seed = f"{extra}|editable={int(editable)}"
    hash_cmd = " ".join(cat_parts) + f' printf "%s" {shlex.quote(hash_seed)};'
    lines = [
        f'REQ_HASH="$({{ {hash_cmd} }} | sha256sum | cut -c1-12)"',
        'VENV_DIR="/tmp/mini_ci_venvs/$REQ_HASH"',
        'if [ ! -f "$VENV_DIR/.ready" ]; then',
        '  if ! python3 -c "import ensurepip" >/dev/null 2>&1; then',
        '    echo "[diagnose ci --linux/wsl] Missing python3-venv in WSL. Install with:" >&2',
        f'    echo "  sudo apt-get update && sudo apt-get install -y {apt_hint}" >&2',
        '    echo "Or run with Docker instead: diagnose.py ci --path . --linux --backend docker" >&2',
        "    exit 2",
        "  fi",
        '  rm -rf "$VENV_DIR" && python3 -m venv "$VENV_DIR"',
        '  "$VENV_DIR/bin/python" -m pip install -q --upgrade pip setuptools wheel',
    ]
    for req in req_entries:
        qreq = shlex.quote(req)
        lines.append(f'  [ -f {qreq} ] && "$VENV_DIR/bin/python" -m pip install -q -r {qreq}')
    if pip_pkgs:
        lines.append(f'  "$VENV_DIR/bin/python" -m pip install -q {extra}')
    if editable:
        lines.append('  "$VENV_DIR/bin/python" -m pip install -q --no-build-isolation --no-deps -e .')
    lines.extend(['  touch "$VENV_DIR/.ready"', "fi", 'PY_BIN="$VENV_DIR/bin/python"'])
    return lines


def build_wsl_script(
    wsl_workdir: str, steps: list[list[str]], *, config: Mapping[str, Any] | None = None,
    has_requirements: bool = False, requirements_files: list[str] | None = None,
    staged_files: list[str] | None = None, pip_packages: list[str] | None = None,
    simulate_ci_chrome: bool = False, stress: bool = False,
) -> str:
    """Build an isolated-HOME bash script streamed to `wsl ... bash -s`."""
    cfg = config or {}
    apt_pkgs = [str(p) for p in cfg.get("apt_packages", [])]
    pip_pkgs = [str(p) for p in (pip_packages if pip_packages is not None else cfg.get("pip_packages", []))]
    req_entries = requirements_files if requirements_files is not None else (["requirements.txt"] if has_requirements else [])
    hash_files = staged_files if staged_files is not None else req_entries
    editable = bool(cfg.get("editable_install", False))
    extra_env = _build_linux_extra_env(cfg, simulate_ci_chrome=simulate_ci_chrome, stress=stress)
    lines = [
        "set -euo pipefail", 'CLEAN_HOME="$(mktemp -d)"', 'trap \'rm -rf "$CLEAN_HOME"\' EXIT',
        'export HOME="$CLEAN_HOME" XDG_CONFIG_HOME="$CLEAN_HOME/.config" XDG_CACHE_HOME="$CLEAN_HOME/.cache"',
        "export CI=true MPLBACKEND=Agg QT_QPA_PLATFORM=offscreen PYTHONUTF8=1",
        *[f"export {k}={shlex.quote(v)}" for k, v in extra_env.items()],
        f"cd {shlex.quote(wsl_workdir)}", 'PY_BIN="python3"',
    ]
    if req_entries or pip_pkgs or editable:
        lines.extend(_wsl_venv_lines(req_entries, hash_files, pip_pkgs, apt_pkgs, editable))
    lines.extend(_render_shell_step(s) for s in steps)
    return "\n".join(lines) + "\n"


def build_dockerfile(
    docker_image: str = DEFAULT_DOCKER_IMAGE, *, config: Mapping[str, Any] | None = None,
    has_requirements: bool = False, requirements_files: list[str] | None = None,
    staged_files: list[str] | None = None, pip_packages: list[str] | None = None,
) -> str:
    """Generate a minimal cached Dockerfile for `--linux --backend docker`."""
    cfg = config or {}
    apt_pkgs = [str(p) for p in cfg.get("apt_packages", [])]
    pip_pkgs = [str(p) for p in (pip_packages if pip_packages is not None else cfg.get("pip_packages", []))]
    req_entries = requirements_files if requirements_files is not None else (["requirements.txt"] if has_requirements else [])
    copy_files = staged_files if staged_files is not None else req_entries
    lines = [f"FROM {docker_image}"]
    if apt_pkgs:
        joined = " ".join(shlex.quote(p) for p in apt_pkgs)
        lines.append(f"RUN apt-get update && apt-get install -y --no-install-recommends {joined} && rm -rf /var/lib/apt/lists/*")
    lines.append("WORKDIR /workspace")
    if copy_files:
        for rel in copy_files:
            lines.append("COPY requirements.txt ." if rel == "requirements.txt" else f"COPY {rel} ./{rel}")
        req_flags = " ".join(f"-r {shlex.quote(r)}" for r in req_entries)
        lines.append(f"RUN python3 -m pip install --no-cache-dir --upgrade pip setuptools wheel && pip install --no-cache-dir {req_flags}")
    if pip_pkgs:
        lines.append(f"RUN pip install --no-cache-dir {' '.join(shlex.quote(p) for p in pip_pkgs)}")
    return "\n".join(lines) + "\n"


def build_docker_run_command(
    host_root: Path, image: str, steps: list[list[str]], *, config: Mapping[str, Any] | None = None,
    simulate_ci_chrome: bool = False, stress: bool = False,
) -> list[str]:
    """Build `docker run --rm` argv with isolated `/tmp/mini_ci_home` HOME."""
    cfg = config or {}
    cmd = [
        "docker", "run", "--rm", "-v", f"{host_root}:/workspace", "-w", "/workspace",
        "-e", "HOME=/tmp/mini_ci_home", "-e", "CI=true", "-e", "MPLBACKEND=Agg", "-e", "QT_QPA_PLATFORM=offscreen",
    ]
    for key, val in _build_linux_extra_env(cfg, simulate_ci_chrome=simulate_ci_chrome, stress=stress).items():
        cmd.extend(["-e", f"{key}={val}"])
    commands = ["mkdir -p /tmp/mini_ci_home"]
    if cfg.get("editable_install"):
        commands.append("python3 -m pip install -q --no-build-isolation --no-deps -e .")
    commands.extend(_render_shell_step(s, py_var="python3") for s in steps)
    return cmd + [image, "bash", "-c", " && ".join(commands)]


def _resolve_host_python(root: Path) -> str:
    try:
        import diagnose
        return diagnose.find_virtualenv_python(root)
    except Exception:
        return sys.executable


def _run_fast(work_root: Path, config: dict[str, Any], args: argparse.Namespace) -> int:
    py_bin = _resolve_host_python(work_root)
    steps = build_ci_steps(work_root, py_bin, config=config, tests=args.tests, skip_lint=args.skip_lint)
    env = build_fast_env(config=config, simulate_ci_chrome=getattr(args, "simulate_ci_chrome", False))
    stress = getattr(args, "stress", False)
    env = mini_ci_flake.stress_env(env) if stress else env
    burners = mini_ci_flake.start_cpu_burner() if stress and not args.dry_run else []
    print(f"=== Mini-CI [fast] ({detect_layout(work_root)} @ {work_root}) ===")
    try:
        for idx, step in enumerate(steps, 1):
            print(f"  [{idx}/{len(steps)}] {' '.join(step)}")
            if not args.dry_run:
                res = subprocess.run(step, cwd=str(work_root), env=env)
                if res.returncode != 0:
                    return res.returncode
        return 0
    finally:
        mini_ci_flake.stop_cpu_burner(burners)


def _docker_image_tag(dockerfile: str, req_files: Path | Iterable[Path] | None) -> str:
    """Compute a content-addressed Docker tag from Dockerfile and all staged requirements files."""
    digest = hashlib.sha256(dockerfile.encode("utf-8"))
    files = [req_files] if isinstance(req_files, Path) else list(req_files or ())
    for req_file in files:
        if req_file and req_file.is_file():
            digest.update(b"\0")
            digest.update(req_file.name.encode("utf-8"))
            digest.update(b"\0")
            digest.update(req_file.read_bytes())
    return f"mini-ci-{digest.hexdigest()[:12]}"


def _ensure_docker_image(tag: str, dockerfile: str, work_root: Path, staged_files: list[str]) -> int:
    """Reuse cached Docker image or build from a minimal temp context with staged requirements."""
    probe = subprocess.run(["docker", "image", "inspect", tag], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if probe.returncode == 0:
        return 0
    with tempfile.TemporaryDirectory(prefix="mini_ci_docker_") as tmp:
        ctx = Path(tmp)
        (ctx / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        for rel in staged_files:
            src = work_root / rel
            if src.is_file():
                dst = ctx / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        return subprocess.run(["docker", "build", "-t", tag, str(ctx)]).returncode


def _run_docker(work_root: Path, config: dict[str, Any], steps: list[list[str]], args: argparse.Namespace) -> int:
    base_image = args.docker_image or config.get("docker_image") or DEFAULT_DOCKER_IMAGE
    req_entries, staged_files = resolve_requirements_files(work_root, config)
    pip_pkgs = effective_pip_packages(work_root, config)
    need_build = bool(staged_files) or bool(config.get("apt_packages")) or bool(pip_pkgs)
    dockerfile = build_dockerfile(
        base_image, config=config, requirements_files=req_entries, staged_files=staged_files, pip_packages=pip_pkgs,
    )
    tag = _docker_image_tag(dockerfile, [work_root / r for r in staged_files]) if need_build else base_image
    run_cmd = build_docker_run_command(
        work_root, tag, steps, config=config,
        simulate_ci_chrome=getattr(args, "simulate_ci_chrome", False),
        stress=getattr(args, "stress", False),
    )
    print(f"=== Mini-CI [linux:docker] ({tag}) ===")
    if args.dry_run:
        if need_build:
            print(f"# docker build -t {tag} <minimal-ctx>\n{dockerfile}")
        print(" ".join(shlex.quote(c) for c in run_cmd))
        return 0
    if need_build:
        rc = _ensure_docker_image(tag, dockerfile, work_root, staged_files)
        if rc != 0:
            return rc
    return subprocess.run(run_cmd).returncode


def _run_linux(work_root: Path, config: dict[str, Any], args: argparse.Namespace) -> int:
    backend = select_linux_backend(args.backend)
    steps = build_ci_steps(work_root, PY_TOKEN, config=config, tests=args.tests, skip_lint=args.skip_lint)
    if backend == "docker":
        return _run_docker(work_root, config, steps, args)
    req_entries, staged_files = resolve_requirements_files(work_root, config)
    pip_pkgs = effective_pip_packages(work_root, config)
    wsl_path = windows_to_wsl_path(work_root)
    script = build_wsl_script(
        wsl_path, steps, config=config, requirements_files=req_entries, staged_files=staged_files,
        pip_packages=pip_pkgs, simulate_ci_chrome=getattr(args, "simulate_ci_chrome", False),
        stress=getattr(args, "stress", False),
    )
    distro = args.wsl_distro or config.get("wsl_distro")
    cmd = ["wsl.exe", *(["-d", distro] if distro else []), "--", "bash", "-s"]
    print(f"=== Mini-CI [linux:wsl] ({wsl_path}) ===")
    if args.dry_run:
        print(script, end="")
        return 0
    return subprocess.run(cmd, input=script.encode("utf-8")).returncode


def register_parser(sub: Any) -> None:
    """Register `diagnose.py ci` subcommand."""
    p = sub.add_parser("ci", help="Project-agnostic local Mini-CI runner (host --fast or --linux WSL/Docker)")
    p.add_argument("--path", "--root", dest="path", default=".", help="Target repository root (default: .)")
    p.add_argument("--fast", action="store_true", help="Run on host virtualenv Python (default)")
    p.add_argument("--linux", action="store_true", help="Run inside isolated Linux backend (WSL or Docker)")
    p.add_argument("--backend", choices=("auto", "wsl", "docker"), default="auto", help="Linux backend (default: auto)")
    p.add_argument("--wsl-distro", dest="wsl_distro", default=None, help="Specific WSL distro name")
    p.add_argument("--docker-image", dest="docker_image", default=None, help=f"Docker image (default: {DEFAULT_DOCKER_IMAGE})")
    p.add_argument("--tests", nargs="+", default=None, help="Targeted test files/dirs to run")
    p.add_argument("--skip-lint", dest="skip_lint", action="store_true", help="Skip ruff lint step")
    p.add_argument("--clean-snapshot", dest="clean_snapshot", action="store_true", help="Run against a temp copy")
    p.add_argument("--simulate-ci-chrome", dest="simulate_ci_chrome", action="store_true", help="Set headless CI Chrome env vars")
    p.add_argument("--repeat", type=int, default=1, help="Repeat the run N times, stop on first failure")
    p.add_argument("--stress", action="store_true", help="Stress mode: slow Chrome start + CPU burner")
    p.add_argument("--dry-run", dest="dry_run", action="store_true", help="Print planned commands/script without executing")
    p.add_argument("--init", action="store_true", help="Scaffold .diagnostics/mini_ci.json from workflows/markers")
    p.add_argument("--force", action="store_true", help="Overwrite existing .diagnostics/mini_ci.json with --init")


def cmd_ci(args: argparse.Namespace) -> int:
    """CLI entrypoint for `diagnose.py ci`."""
    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"[diagnose ci] Error: Directory not found: {root}", file=sys.stderr)
        return 2
    if getattr(args, "init", False):
        return write_init_config(root, force=getattr(args, "force", False), dry_run=getattr(args, "dry_run", False))
    try:
        config = load_config(root)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"[diagnose ci] Error: Invalid .diagnostics/mini_ci.json: {exc}", file=sys.stderr)
        return 2
    snap_dir = create_clean_snapshot(root, exclude_dirs=config.get("exclude_dirs")) if args.clean_snapshot else None
    try:
        work_root = snap_dir or root
        mini_ci_flake.print_gap_warning(root, select_linux_backend(args.backend) if args.linux else None)
        run_once = (lambda: _run_linux(work_root, config, args)) if args.linux else (lambda: _run_fast(work_root, config, args))
        return mini_ci_flake.run_repeat(run_once, getattr(args, "repeat", 1))
    except (ValueError, RuntimeError) as exc:
        print(f"[diagnose ci] Error: {exc}", file=sys.stderr)
        return 2
    finally:
        if snap_dir and snap_dir.exists():
            shutil.rmtree(snap_dir, ignore_errors=True)
