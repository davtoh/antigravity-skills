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
import time
from pathlib import Path
from typing import Any, Iterable

import mini_ci_checks
import mini_ci_flake
import mini_ci_parallel
import mini_ci_record
import mini_ci_times
from mini_ci_detect import (
    DEFAULT_EXCLUDES, PY_TOKEN, _arch_block_step, build_ci_steps, detect_layout,
    effective_pip_packages, load_config, resolve_requirements_files, write_init_config,
)

from mini_ci_linux import (
    DEFAULT_DOCKER_IMAGE, build_docker_run_command, build_dockerfile, build_fast_env, build_wsl_script,
)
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


def _resolve_host_python(root: Path) -> str:
    try:
        import diagnose
        return diagnose.find_virtualenv_python(root)
    except Exception:
        return sys.executable


def refresh_arch_block(root: Path, py_bin: str, env: dict[str, str], dry_run: bool = False) -> None:
    """Local runs rewrite a stale generated ARCHITECTURE.md block and say so; with `CI` set the check stays strict."""
    if os.environ.get("CI") or dry_run or not _arch_block_step(root, py_bin):
        return
    argv = [py_bin, "system-diagnostics/scripts/arch_block.py", "--root", "."]
    if subprocess.run(argv + ["--check"], cwd=str(root), env=env, capture_output=True).returncode == 1:
        subprocess.run(argv + ["--write"], cwd=str(root), env=env, check=False)
        print("  [arch-block] ARCHITECTURE.md block was stale; refreshed it (commit the change)")


def resolve_jobs(root: Path, args: argparse.Namespace) -> int:
    """Test files to run at a time. Other repos and `--tests` stay serial unless `--jobs` asks: their tests may share a port or a database."""
    if getattr(args, "jobs", None):
        return max(1, args.jobs)
    return mini_ci_parallel.default_jobs() if detect_layout(root) == "skills_monorepo" and not args.tests else 1


def _run_fast(work_root: Path, config: dict[str, Any], args: argparse.Namespace) -> int:
    py_bin = _resolve_host_python(work_root)
    env = build_fast_env(config=config, simulate_ci_chrome=getattr(args, "simulate_ci_chrome", False))
    stress = getattr(args, "stress", False)
    env = mini_ci_flake.stress_env(env) if stress else env
    burners = mini_ci_flake.start_cpu_burner() if stress and not args.dry_run else []
    print(f"=== Mini-CI [{'checks' if args.checks else 'fast'}] ({detect_layout(work_root)} @ {work_root}) ===")
    if not args.tests:
        refresh_arch_block(work_root, py_bin, env, args.dry_run)
    start = time.monotonic()
    report: dict[str, Any] = {}
    try:
        return _run_plan(work_root, py_bin, env, config, args, report)
    finally:
        mini_ci_flake.stop_cpu_burner(burners)
        if not args.tests and not args.dry_run and (work_root / mini_ci_record.TOOL).is_file():
            print(mini_ci_times.summary("checks" if args.checks else "fast", time.monotonic() - start), flush=True)
        if report.get("failed_checks"):  # last, so it is seen without scrolling back
            print(f"[mini-ci] FAILED checks: {', '.join(report['failed_checks'])}", flush=True)


def _run_plan(root: Path, py_bin: str, env: dict[str, str], config: dict[str, Any], args: argparse.Namespace, report: dict[str, Any]) -> int:
    """The checks always run: they also read git refs, plan ledgers and private terms. The suites are skipped when the last full pass covers them."""
    checks, suites = mini_ci_checks.build_fast_plan(root, py_bin, config, args)
    state = mini_ci_record.start_full_run(root, args)
    hunting = getattr(args, "stress", False) or getattr(args, "repeat", 1) > 1  # looks for flaky tests: a retry or an old result would hide them
    normal = not hunting and not getattr(args, "simulate_ci_chrome", False)
    setup = mini_ci_record.run_setup(py_bin, suites) if state and suites else None
    kept = mini_ci_record.matching_pass(root, state, setup) if setup and normal and not args.force else None
    code = mini_ci_checks.run_steps(checks, [] if kept else suites, root, env, args.dry_run, resolve_jobs(root, args), not hunting, report)
    if kept and code == 0:
        mini_ci_record.print_reused(kept)
        return 0
    mini_ci_record.record(root, state, code, setup, clean=normal and not report.get("flaky"), total=report.get("total", ""))
    return code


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
    p.add_argument("--checks", action="store_true", help="Run only the quick checks (validator, records, regress-audit), no test suites")
    p.add_argument("--base", default=None, help="Base ref for the regress-audit check, e.g. a stacked PR's parent branch (default: merge-base with main)")
    p.add_argument("--linux", action="store_true", help="Run inside isolated Linux backend (WSL or Docker)")
    p.add_argument("--backend", choices=("auto", "wsl", "docker"), default="auto", help="Linux backend (default: auto)")
    p.add_argument("--wsl-distro", dest="wsl_distro", default=None, help="Specific WSL distro name")
    p.add_argument("--docker-image", dest="docker_image", default=None, help=f"Docker image (default: {DEFAULT_DOCKER_IMAGE})")
    p.add_argument("--tests", nargs="+", default=None, help="Targeted test files/dirs to run")
    p.add_argument("--jobs", type=int, default=None, help="Test files to run at a time; 1 runs whole suites one by one (default: half the CPU cores in a skills repo, else 1)")
    p.add_argument("--skip-lint", dest="skip_lint", action="store_true", help="Skip ruff lint step")
    p.add_argument("--clean-snapshot", dest="clean_snapshot", action="store_true", help="Run against a temp copy")
    p.add_argument("--simulate-ci-chrome", dest="simulate_ci_chrome", action="store_true", help="Set headless CI Chrome env vars")
    p.add_argument("--repeat", type=int, default=1, help="Repeat the run N times, stop on first failure")
    p.add_argument("--stress", action="store_true", help="Stress mode: slow Chrome start + CPU burner")
    p.add_argument("--dry-run", dest="dry_run", action="store_true", help="Print planned commands/script without executing")
    p.add_argument("--init", action="store_true", help="Scaffold .diagnostics/mini_ci.json from workflows/markers")
    p.add_argument("--force", action="store_true", help="Run the suites even when the last full run passed on this same code; with --init, overwrite .diagnostics/mini_ci.json")


def cmd_ci(args: argparse.Namespace) -> int:
    """CLI entrypoint for `diagnose.py ci`."""
    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"[diagnose ci] Error: Directory not found: {root}", file=sys.stderr)
        return 2
    if problem := mini_ci_checks.usage_error(args):
        print(f"[diagnose ci] Error: {problem}", file=sys.stderr)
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
