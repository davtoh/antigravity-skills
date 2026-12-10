"""`diagnose.py probe` subcommand handlers (list, run, new, save)."""

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

import probe_runner


def _print_probe_run_result(result: dict, as_json: bool) -> None:
    """Format and print probe execution result."""
    if as_json:
        print(json.dumps(result, indent=2))
        return
    sym = {"ok": "✓", "warning": "⚠", "error": "✗"}.get(result.get("status", ""), "•")
    print(f"\n[{sym}] Diagnostic Probe: {result.get('probe')} ({result.get('latency_ms', 0)}ms)\n    Summary: {result.get('summary')}")
    details = result.get("details", {})
    if isinstance(details, dict):
        for k, v in details.items():
            print(f"    - {k}: {v}")
    else:
        print(f"    - Output: {details}")
    print()

def _run_probe_list_or_exec(action: str, root: Path | None, args: argparse.Namespace, find_python: Callable[[Path], str]) -> int:
    """Handle 'list' and 'run' probe actions."""
    if action == "list":
        probes = probe_runner.list_probes(workspace_root=root)
        if getattr(args, "json", False):
            print(json.dumps([p.to_dict() for p in probes], indent=2))
            return 0
        print(f"\n=== Registered Diagnostic Probes ({len(probes)}) ===")
        if not probes:
            print("  No probes registered yet. Use 'diagnose.py probe new <name>' to scaffold one.")
            return 0
        for p in probes:
            print(f"  - {p.name:<20} [{p.scope}] {p.description}")
        print()
        return 0
    if not args.name:
        print("[diagnose probe run] Error: Probe name or path required.", file=sys.stderr)
        return 2
    py_bin = find_python(root or Path.cwd())
    res = probe_runner.run_probe(
        args.name,
        probe_args=args.probe_args,
        python_bin=py_bin,
        workspace_root=root,
        timeout=getattr(args, "timeout", 60.0),
    )
    _print_probe_run_result(res, getattr(args, "json", False))
    return 0 if res.get("status") in ("ok", "warning") else 1

def cmd_probe(args: argparse.Namespace, find_python: Callable[[Path], str]) -> int:
    """Execute dynamic probe commands (list, run, new, save)."""
    action = getattr(args, "probe_action", None)
    if not action:
        print("[diagnose probe] Error: Probe action required. Use 'list', 'run', 'new', or 'save'.", file=sys.stderr)
        return 2
    root = Path(args.path).resolve() if getattr(args, "path", None) else None
    if action in ("list", "run"):
        return _run_probe_list_or_exec(action, root, args, find_python)
    if action == "new":
        if not getattr(args, "name", None):
            print("[diagnose probe new] Error: Probe name required.", file=sys.stderr)
            return 2
        domain = getattr(args, "domain", "general") or "general"
        dest = probe_runner.scaffold_probe(args.name, domain=domain, target_dir=(root / ".diagnostics" / "probes" if root else None))
        print(f"[diagnose probe new] Scaffolded new probe template: {dest}")
        return 0
    if action == "save":
        if not getattr(args, "source", None) or not getattr(args, "name", None):
            print("[diagnose probe save] Error: Both source script and probe name are required.", file=sys.stderr)
            return 2
        scope = "workspace" if getattr(args, "workspace", False) else "global"
        dest = probe_runner.save_probe(args.source, args.name, scope=scope, workspace_root=root)
        print(f"[diagnose probe save] Successfully registered probe '{args.name}' ({scope}): {dest}")
        return 0
    print(f"[diagnose probe] Error: Unknown probe action '{action}'.", file=sys.stderr)
    return 2
