"""Env, WSL script, Dockerfile and docker-run builders for Mini-CI Linux/host execution."""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import Any, Mapping

from mini_ci_detect import PY_TOKEN

DEFAULT_DOCKER_IMAGE = "python:3.12-slim"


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
    env.update({"CI": "true", "MPLBACKEND": "Agg", "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1", "FRONTIER_NO_PORT_PROBE": "1"})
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
