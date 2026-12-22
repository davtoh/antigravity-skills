#!/usr/bin/env python3
"""The Checks tier of `diagnose.py ci`: every CI step that is not a test suite, in about 10 seconds.

`ci --checks` runs only this tier. `ci --fast` runs it first, then the suites. `build_fast_plan` adds
`leak-scan --all-files`, the local plan ledger/checkbox drift check (`plan-doctor --check ledger`) and the
`regress-audit --no-tests` step that GitHub runs on pull requests, reading
uncommitted files too.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, Mapping

import regress_refs
from mini_ci_detect import build_ci_steps

_SUITE_MODULES = frozenset({"unittest", "pytest"})
_SUITE_COMMANDS = frozenset({"pytest", "npm", "yarn", "pnpm", "go", "cargo", "flutter", "dart", "make", "tox", "nox"})
_DIAGNOSE = "system-diagnostics/scripts/diagnose.py"
_PLAN_ENGINE = "frontier-architect/scripts/plan_engine.py"
REGRESS_CHILD_ENV = "DIAGNOSE_REGRESS_CHILD"


def is_suite_step(step: list[str]) -> bool:
    """True when the step runs a test suite (the slow part) and not a check."""
    if len(step) >= 3 and step[1] == "-m" and step[2] in _SUITE_MODULES:
        return True
    if "manage.py" in step[:2] and "test" in step:
        return True
    name = Path(step[0]).stem.lower() if step else ""
    return name in _SUITE_COMMANDS and (name in ("pytest", "tox", "nox") or any("test" in arg for arg in step[1:]))


def regress_step(root: Path, python_bin: str, base: str | None = None) -> list[list[str]]:
    """The pull-request `regress-audit`, when this repo ships it and a base exists; says so when it cannot run."""
    if os.environ.get(REGRESS_CHILD_ENV) == "1" or not (root / _DIAGNOSE).is_file():
        return []
    resolved = regress_refs.resolve_refs(root, None, base)
    if "error" in resolved and not base:
        print(f"  [regress-audit] UNVERIFIED, not run: {resolved['message']}")
        return []
    return [[python_bin, _DIAGNOSE, "regress-audit", "HEAD", *([base] if base else []), "--root", ".", "--no-tests", "--uncommitted"]]


def _has_pending(root: Path) -> bool:
    try:
        res = subprocess.run(["git", "status", "--porcelain=v1"], cwd=str(root), capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return res.returncode == 0 and bool(res.stdout.strip())


def leak_step(root: Path, python_bin: str) -> list[list[str]]:
    """`leak-scan --all-files` over tracked files, plus `--pending` when uncommitted changes exist."""
    if not (root / _DIAGNOSE).is_file():
        return []
    steps = [[python_bin, _DIAGNOSE, "leak-scan", "--root", ".", "--all-files"]]
    if _has_pending(root):
        steps.append([python_bin, _DIAGNOSE, "leak-scan", "--root", ".", "--pending"])
    return steps


def plan_drift_step(root: Path, python_bin: str) -> list[list[str]]:
    """`plan-doctor --check ledger`: a ledger that disagrees with its plan's checkboxes; prose headers never fail. The ledgers live only on the
    local machine (`.frontier/plans/`, git-ignored), so on GitHub this step is skipped."""
    if not (root / _PLAN_ENGINE).is_file() or not (root / ".frontier" / "plans").is_dir():
        return []
    return [[python_bin, _PLAN_ENGINE, "plan-doctor", "--root", ".", "--check", "ledger"]]


def build_fast_plan(root: Path, python_bin: str, config: Mapping[str, Any], args: Any) -> tuple[list[list[str]], list[list[str]]]:
    """`(checks, suites)` for a host run. `--tests` runs only its targets; a configured `steps` list is never extended."""
    steps = build_ci_steps(root, python_bin, config=config, tests=args.tests, skip_lint=args.skip_lint)
    if args.tests:
        return [], steps
    checks = [s for s in steps if not is_suite_step(s)]
    suites = [] if getattr(args, "checks", False) else [s for s in steps if is_suite_step(s)]
    if not config.get("steps"):
        checks += leak_step(root, python_bin) + plan_drift_step(root, python_bin) + regress_step(root, python_bin, getattr(args, "base", None))
    return checks, suites


def usage_error(args: Any) -> str | None:
    """Message for flag combinations that would silently skip what the user asked for."""
    if args.checks and (args.linux or args.tests):
        return "--checks runs the host checks only; drop --linux / --tests"
    if args.base and (args.linux or args.tests):
        return "--base only applies to the regress-audit check, which --linux / --tests do not run"
    return None


def run_steps(checks: list[list[str]], suites: list[list[str]], cwd: Path, env: dict[str, str], dry_run: bool) -> int:
    """Run every check, so one run lists all cheap failures; start the suites only when all checks passed."""
    total, failed = len(checks) + len(suites), 0
    for idx, step in enumerate([*checks, *suites], 1):
        if failed and idx > len(checks):
            break
        print(f"  [{idx}/{total}] {' '.join(step)}", flush=True)
        if dry_run:
            continue
        code = subprocess.run(step, cwd=str(cwd), env=env).returncode
        if code != 0 and idx > len(checks):
            return code
        failed = failed or code
    if failed and suites:
        print("  [checks] failed, so the test suites were not started", flush=True)
    return failed
