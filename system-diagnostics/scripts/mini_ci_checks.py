#!/usr/bin/env python3
"""The Checks tier of `diagnose.py ci`: every CI step that is not a test suite, in under 10 seconds.

`ci --checks` runs only this tier. `ci --fast` runs it first, then the suites. `build_fast_plan` adds
the contract tests of changed skill docs, `leak-scan --all-files`, the line-ending check, the local plan ledger/checkbox drift check (`plan-doctor --check ledger`) and the
`regress-audit --no-tests` step that GitHub runs on pull requests, reading
uncommitted files too.
"""

from __future__ import annotations

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Mapping

import mini_ci_parallel
import regress_refs
from mini_ci_detect import build_ci_steps

_SUITE_MODULES = frozenset({"unittest", "pytest"})
_SUITE_COMMANDS = frozenset({"pytest", "npm", "yarn", "pnpm", "go", "cargo", "flutter", "dart", "make", "tox", "nox"})
_DIAGNOSE = "system-diagnostics/scripts/diagnose.py"
_PLAN_ENGINE = "frontier-architect/scripts/plan_engine.py"
REGRESS_CHILD_ENV = "DIAGNOSE_REGRESS_CHILD"
_PARALLEL = "system-diagnostics/scripts/mini_ci_parallel.py"
_LINE_ENDINGS = "system-diagnostics/scripts/line_endings.py"
# Fast tests that read a file as data: a changed doc breaks them, and no code test would say so.
_DOC_TESTS = ("test_skill_evals.py", "test_*_skill_evals.py", "test_eval_cases.py", "test_token_baseline.py")
_WORKFLOW_TESTS = ("test_mini_ci_checks.py",)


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


def changed_files(root: Path, base: str | None = None) -> list[str]:
    """Files that differ from the base (committed on this branch or not) plus untracked ones; without a base, only uncommitted ones."""
    ref = regress_refs.resolve_refs(root, None, base).get("base_sha") or "HEAD"
    names = regress_refs.git(root, "diff", "--name-only", "-z", ref)[1]
    return sorted(set((names + regress_refs.git(root, "ls-files", "--others", "--exclude-standard", "-z")[1]).split("\0")) - {""})


def contract_step(root: Path, python_bin: str, base: str | None = None) -> list[list[str]]:
    """The fast contract tests whose inputs changed: skill evals and token sizes for skill docs, workflow parity for workflows."""
    if not (root / _PARALLEL).is_file():
        return []
    patterns: tuple[str, ...] = ()
    changed = [Path(name).parts for name in changed_files(root, base)]
    if any(p[-1] == "SKILL.md" or (len(p) > 2 and p[1] in ("references", "evals")) for p in changed):
        patterns += _DOC_TESTS
    if any(p[:2] == (".github", "workflows") for p in changed):
        patterns += _WORKFLOW_TESTS
    files = sorted({f.relative_to(root).as_posix() for pattern in patterns for f in root.glob(f"*/tests/{pattern}")})
    return [[python_bin, _PARALLEL, "--root", ".", *files]] if files else []


def line_ending_step(root: Path, python_bin: str) -> list[list[str]]:
    """`line_endings.py`: a tracked file rewritten with CRLF where `.gitattributes` asks for LF, whichever tool wrote it."""
    return [[python_bin, _LINE_ENDINGS, "--root", "."]] if (root / _LINE_ENDINGS).is_file() else []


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
        base = getattr(args, "base", None)
        checks += contract_step(root, python_bin, base) + leak_step(root, python_bin) + line_ending_step(root, python_bin)
        checks += plan_drift_step(root, python_bin) + regress_step(root, python_bin, base)
    return checks, suites


def usage_error(args: Any) -> str | None:
    """Message for flag combinations that would silently skip what the user asked for."""
    if args.checks and (args.linux or args.tests):
        return "--checks runs the host checks only; drop --linux / --tests"
    if args.base and (args.linux or args.tests):
        return "--base only applies to the regress-audit check, which --linux / --tests do not run"
    return None


def run_steps(checks: list[list[str]], suites: list[list[str]], cwd: Path, env: dict[str, str], dry_run: bool,
              jobs: int = 1, retry: bool = True, report: dict[str, Any] | None = None) -> int:
    """Run every check, so one run lists all cheap failures; start the suites only when all checks passed.

    With ``jobs`` over 1 the checks run side by side, and the unittest suites run together, one process per file; other
    suites run one by one. ``report``: see ``mini_ci_parallel.run_parts``; ``failed_checks`` gets the names of the failed checks.
    """
    total = len(checks) + len(suites)
    if jobs > 1 and not dry_run:
        codes = _run_side_by_side(checks, total, cwd, env, jobs)
    else:
        codes = [_run_step(step, f"{idx}/{total}", cwd, env, dry_run) for idx, step in enumerate(checks, 1)]
    if any(codes):
        if report is not None:
            report["failed_checks"] = list(dict.fromkeys(check_name(step) for step, code in zip(checks, codes) if code))
        if suites:
            print("  [checks] failed, so the test suites were not started", flush=True)
        return [code for code in codes if code][-1]
    parts, rest = mini_ci_parallel.split_suites(suites, cwd) if jobs > 1 and not dry_run else ([], suites)
    if parts and (code := mini_ci_parallel.run_parts(parts, cwd, env, jobs, retry, report)):
        return code
    for idx, step in enumerate(rest, total - len(rest) + 1):
        if code := _run_step(step, f"{idx}/{total}", cwd, env, dry_run):
            return code
    return 0


def check_name(step: list[str]) -> str:
    """Short name of a check: the `diagnose.py` / `plan_engine.py` subcommand, the module after `-m`, the script, or the command."""
    if len(step) > 2 and (step[1] == "-m" or Path(step[1]).name in ("diagnose.py", "plan_engine.py")):
        return step[2]
    if len(step) > 1 and step[1].endswith(".py"):
        return Path(step[1]).stem
    return " ".join(step)


def _run_side_by_side(checks: list[list[str]], total: int, cwd: Path, env: dict[str, str], jobs: int) -> list[int]:
    """The checks only read the repo, so they can overlap. Each one's output is printed whole and in the usual order; returns the exit codes."""
    def run(step: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(step, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", check=False)

    codes = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for idx, (step, res) in enumerate(zip(checks, pool.map(run, checks)), 1):
            print(f"  [{idx}/{total}] {' '.join(step)}\n{res.stdout}", end="", flush=True)
            codes.append(res.returncode)
    return codes


def _run_step(step: list[str], label: str, cwd: Path, env: dict[str, str], dry_run: bool) -> int:
    print(f"  [{label}] {' '.join(step)}", flush=True)
    return 0 if dry_run else subprocess.run(step, cwd=str(cwd), env=env).returncode
