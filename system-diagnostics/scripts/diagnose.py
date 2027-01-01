#!/usr/bin/env python3
"""Unified Diagnostics CLI (system-diagnostics).

Single entrypoint for browser UI/layout inspection, Docker runtime/sync audit,
AST interactive surface scanning, and automated virtualenv test runs.

Zero external dependencies; standard library Python 3.10+ only.
Cross-platform: Windows, macOS, Linux.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import surface_scanners
import probe_runner
import static_auditor
import shadow_prober
import changelog_manager
import trace_recorder
import runtime_runner
import skill_packager
import arch_mapper
import transcript_auditor
import debug_retro
import observation_cli
import brief
import audit_brief
import mini_ci
import expose_cli
import commit_hint
import regress_audit
import leak_scan
import perf_profiler
import diagnose_cli
import diagnose_probe
from diagnose_probe import _print_probe_run_result  # noqa: F401
import run_state
from native_exec import run_native
import runs_cli

# Configure UTF-8 stdout/stderr across all platforms
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

def _is_airplay(port: int) -> bool:
    """True when the listener is macOS AirPlay Receiver (owns :5000/:7000, answers 403 with Server: AirTunes)."""
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.3)
    try:
        conn.request("HEAD", "/")
        server = conn.getresponse().getheader("Server", "") or ""
        return "airtunes" in server.lower() or "airplay" in server.lower()
    except Exception:
        return False
    finally:
        conn.close()

def probe_local_port(ports: list[int] | None = None) -> str | None:
    """Probe common dev server ports on 127.0.0.1 to auto-discover an app; FRONTIER_NO_PORT_PROBE=1 disables probing."""
    if os.getenv("FRONTIER_NO_PORT_PROBE") == "1":
        return None
    target_ports = ports or [8000, 3000, 5000, 8080, 5173, 4200]
    for port in target_ports:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.15):
                pass
        except (OSError, ConnectionRefusedError, TimeoutError):
            continue
        if not _is_airplay(port):
            print(f"[diagnose] auto-detected http://localhost:{port} (pass --url to choose)", file=sys.stderr)
            return f"http://localhost:{port}"
    return None

def probe_docker_container() -> str | None:
    """Probe active Docker containers and return the first running application container."""
    if not shutil.which("docker"):
        return None
    try:
        res = subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
        )
        if res.returncode == 0:
            lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
            for name in lines:
                if not any(k in name.lower() for k in ("db", "redis", "postgres", "mysql", "mongo")):
                    return name
            return lines[0] if lines else None
    except Exception:
        return None
    return None

def find_virtualenv_python(root: Path) -> str:
    """Auto-discover virtualenv python binary inside root or common sibling directories."""
    candidates = [
        root / ".venv", root / "venv", root / "env",
        root.parent / ".venv", root.parent / "venv",
    ]
    for v in candidates:
        if v.is_dir():
            py_bin = v / "Scripts" / "python.exe" if os.name == "nt" else v / "bin" / "python"
            if py_bin.is_file():
                return str(py_bin)
    return sys.executable

def cmd_ui(args: argparse.Namespace) -> int:
    """Execute CDP browser layout and UI inspection."""
    target_url = args.url or os.getenv("APP_URL") or probe_local_port()
    if not target_url and not args.list_tabs:
        print("[diagnose ui] Error: No --url provided and no local dev server detected on common ports (8000, 3000, 5000, 8080, 5173).", file=sys.stderr)
        return 2
    cmd = diagnose_cli.build_ui_command(SCRIPTS_DIR, target_url, args)
    print(f"=== Diagnose UI: Browser Inspection ({target_url or 'Live Tabs'}) ===")
    return run_native(cmd)

def cmd_container(args: argparse.Namespace) -> int:
    """Execute Docker runtime, process top, and host-container sync audit."""
    target_container = args.container or os.getenv("DOCKER_CONTAINER") or probe_docker_container()
    cmd = [sys.executable, str(SCRIPTS_DIR / "docker_audit.py")]
    if target_container:
        cmd.extend(["--container", target_container])
    if args.workdir:
        cmd.extend(["--workdir", args.workdir])
    if args.sync_check:
        cmd.extend(["--sync-check", *args.sync_check])
    if args.lines:
        cmd.extend(["--tail-errors", str(args.lines)])

    print(f"=== Diagnose Container: Runtime Audit ({target_container or 'All Containers'}) ===")
    return run_native(cmd)

def _walk_source_files(root: Path) -> dict[str, list[Path]]:
    """Delegate source collection to surface_scanners.walk_source_files."""
    return surface_scanners.walk_source_files(root, include_tests=True)


def cmd_surface(args: argparse.Namespace) -> int:
    """Delegate directory surface scanning to surface_scanners.cmd_surface."""
    return surface_scanners.cmd_surface(args)

def _resolve_unittest_args(raw_args: list[str], target_path: Path, start_dir: str) -> tuple[list[str], Path]:
    """Convert a directory or .py file argument into unittest discover args."""
    if not raw_args:
        return ["discover", "-s", start_dir, "-p", "test_*.py"], target_path
    if len(raw_args) == 1 and not raw_args[0].startswith("-"):
        candidate = (target_path / raw_args[0]) if not Path(raw_args[0]).is_absolute() else Path(raw_args[0])
        if candidate.is_dir():
            return ["discover", "-s", str(candidate), "-p", "test_*.py"], target_path
        if candidate.is_file() and candidate.suffix == ".py":
            return ["discover", "-s", str(candidate.parent), "-p", candidate.name], target_path
    return raw_args, target_path


def cmd_tests(args: argparse.Namespace) -> int:
    """Execute automated test runner using virtualenv Python if available."""
    target_path = Path(args.path).resolve() if args.path else Path.cwd()
    if target_path.name in ("tests", "test") and not (target_path / "tests").is_dir():
        parent = target_path.parent
        if any((parent / m).exists() for m in (".venv", "venv", "pyproject.toml", "setup.py", ".git")):
            start_dir, target_path = target_path.name, parent
        else:
            start_dir = "."
    else:
        start_dir = "tests" if (target_path / "tests").is_dir() else "."
    py_bin = find_virtualenv_python(target_path)
    test_args, target_path = _resolve_unittest_args(list(args.args or []), target_path, start_dir)
    env = diagnose_cli.unittest_pythonpath(test_args, target_path)
    cmd = [py_bin, "-m", "unittest", *test_args]
    raw_timeout = getattr(args, "timeout", 180.0)
    timeout = raw_timeout if (raw_timeout is not None and raw_timeout > 0) else None

    print(f"=== Diagnose Tests: Test Suite Runner (Interpreter: {py_bin}) ===")
    print(f"Command: {' '.join(cmd)}\n")
    rc = run_native(cmd, cwd=target_path, env=env, timeout=timeout)
    if rc == 124:
        print(f"[TIMEOUT] Test runner exceeded {timeout}s — check for un-signaled events or blocking I/O.", file=sys.stderr)
    return rc

def cmd_audit(args: argparse.Namespace) -> int:
    """Execute static quality, defect, and code smell audit."""
    raw_paths = args.path if isinstance(args.path, list) else ([args.path] if args.path else [])
    targets = [Path(p).resolve() for p in raw_paths] if raw_paths else [Path.cwd()]
    py_bin = find_virtualenv_python(targets[0])
    overall_code = 0
    if getattr(args, "json", False) and len(targets) > 1:
        reports = []
        for target_path in targets:
            rc, rep, _line_cnt = static_auditor.run_audit_report(target_path, py_bin, args)
            reports.append(rep)
            overall_code = max(overall_code, rc)
        status = "DEFECTS_FOUND" if any(r.get("status") == "DEFECTS_FOUND" for r in reports) else "PASS"
        print(json.dumps({"status": status, "targets": reports}, indent=2))
        return overall_code
    for target_path in targets:
        rc = static_auditor.cmd_audit(target_path, py_bin, args)
        overall_code = max(overall_code, rc)
    return overall_code

def cmd_scan(args: argparse.Namespace) -> int:
    """Execute polyglot defect scan and update .diagnostics/ SSOT catalog."""
    return shadow_prober.cmd_scan(args)

def cmd_scaffold_defect(args: argparse.Namespace) -> int:
    """Execute JIT defect scaffolding for remediation."""
    return shadow_prober.cmd_scaffold_defect(args)

def cmd_resolve_defect(args: argparse.Namespace) -> int:
    """Mark one or more catalog defects as resolved."""
    return shadow_prober.cmd_status_transition(args, "resolved")

def cmd_dismiss_defect(args: argparse.Namespace) -> int:
    """Mark one or more catalog defects as dismissed."""
    return shadow_prober.cmd_status_transition(args, "dismissed")

def cmd_all(args: argparse.Namespace) -> int:
    """Execute unified 3-tier diagnostic audit in 1 command."""
    return diagnose_cli.run_all_tiers(sys.modules[__name__], args)

def cmd_probe(args: argparse.Namespace) -> int:
    """Execute dynamic probe commands (list, run, new, save)."""
    return diagnose_probe.cmd_probe(args, find_virtualenv_python)


LONG_COMMANDS = frozenset({"audit", "tests", "all", "ci"})

def build_parser() -> argparse.ArgumentParser:
    """Build unified CLI argument parser with subcommands."""
    parser = argparse.ArgumentParser(
        prog="diagnose.py",
        description="Unified System Diagnostics CLI - Browser, Container, Surface & Test Engine",
    )
    sub = parser.add_subparsers(dest="subcommand", help="Diagnostic domain to run")
    diagnose_cli.register_ui_parser(sub)
    diagnose_cli.register_core_parsers(sub)
    for mod in (
        probe_runner, static_auditor, shadow_prober, changelog_manager,
        trace_recorder, runtime_runner, skill_packager, arch_mapper, transcript_auditor, debug_retro, observation_cli, brief, audit_brief, mini_ci, expose_cli, commit_hint, runs_cli, regress_audit, leak_scan, perf_profiler,
    ):
        reg = getattr(mod, "register_parsers", None) or getattr(mod, "register_parser")
        reg(sub)
    return parser

def _build_dispatch() -> dict:
    return {
        "ui": cmd_ui,
        "container": cmd_container,
        "surface": cmd_surface,
        "tests": cmd_tests,
        "all": cmd_all,
        "probe": cmd_probe,
        "audit": cmd_audit,
        "scan": cmd_scan,
        "defects": cmd_scan,
        "scaffold-defect": cmd_scaffold_defect,
        "resolve-defect": cmd_resolve_defect,
        "dismiss-defect": cmd_dismiss_defect,
        "changelog": changelog_manager.cmd_changelog,
        "traces": trace_recorder.cmd_traces,
        "run": runtime_runner.cmd_run,
        "package-skill": skill_packager.cmd_package_skill,
        "arch-map": arch_mapper.cmd_arch_map,
        "transcript-audit": transcript_auditor.cmd_transcript_audit,
        "debug-retro": debug_retro.cmd_debug_retro,
        "observations": observation_cli.cmd_observations,
        "brief": brief.cmd_brief,
        "audit-brief": audit_brief.cmd_audit_brief,
        "ci": mini_ci.cmd_ci,
        "expose": expose_cli.cmd_expose,
        "commit-hint": commit_hint.cmd_commit_hint,
        "runs": runs_cli.cmd_runs,
        "regress-audit": regress_audit.main,
        "leak-scan": leak_scan.cmd_leak_scan,
        "perf": perf_profiler.cmd_perf,
    }


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.subcommand:
        parser.print_help()
        return 0
    handler = _build_dispatch().get(args.subcommand)
    if not handler:
        parser.print_help()
        return 2
    if args.subcommand in LONG_COMMANDS and not getattr(args, "json", False):
        quiet = os.getenv("DIAGNOSE_QUIET", "") == "1"
        return run_state.run_tracked(Path.cwd(), args.subcommand, lambda _run: handler(args), quiet=quiet)
    return handler(args)

if __name__ == "__main__":
    sys.exit(main())
