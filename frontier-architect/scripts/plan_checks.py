#!/usr/bin/env python3
"""CI tiers inside `plan_engine advance`: run the quick Checks every time, ask for the full run on the last milestone,
and say how many commits GitHub has not checked.

Applies only to a repository that ships `system-diagnostics/scripts/diagnose.py`; any other repo advances as before.
Nothing here blocks `advance`: it prints what it found. The tier table is in AGENTS.md section 4.
"""

import os
from pathlib import Path
import subprocess
import sys

from plan_milestone_verify import last_result, launcher
from plan_test_reach import print_uncovered

_SCRIPTS = Path("system-diagnostics") / "scripts"
_TIMEOUT = 300
_RED_TIMEOUT = 5.0  # `next` waits at most this long for GitHub's last result
_FULL_RUN_PROBLEMS = {
    "missing": "no full run is recorded",
    "stale": "the last full run tested different code",
    "failed": "the last full run FAILED",
    "unknown": "git could not tell whether the last full run covers this code",
}


def _checks_timeout() -> float:
    """Resolve Checks timeout from PLAN_CHECKS_TIMEOUT env var when valid, else `_TIMEOUT`."""
    raw = os.environ.get("PLAN_CHECKS_TIMEOUT", "").strip()
    if raw:
        try:
            val = float(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return float(_TIMEOUT)


def _run(root: Path, script: str, *args: str, timeout: float | None = None) -> tuple[int | None, str]:
    """`(exit code, output)` of one of the repo's own scripts; the code is None when it could not finish."""
    command = [sys.executable, (_SCRIPTS / script).as_posix(), *args]
    try:
        res = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", timeout=timeout or _checks_timeout())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, str(exc)
    return res.returncode, res.stdout


def run_checks(root: Path) -> str:
    """Run the Checks tier and print its findings. Returns `passed`, `failed`, `unverified`, or '' when the repo has no such tier."""
    if not (root / _SCRIPTS / "diagnose.py").is_file():
        return ""
    print("[plan_engine] Running Checks (typically 10 s to 5 min depending on repo size)...", flush=True)
    code, output = _run(root, "diagnose.py", "ci", "--root", ".", "--checks")
    if code == 0:
        print("[plan_engine] Checks passed.")
        for line in output.splitlines():
            if "UNVERIFIED, not run" in line:
                print(line)
        return "passed"
    print(output.rstrip())
    return "unverified" if code is None else "failed"


def _print_push_status(root: Path) -> None:
    """How many commits GitHub has not checked yet; the milestone being advanced is not committed, so it is not counted."""
    if not (root / _SCRIPTS / "push_status.py").is_file():
        return
    code, output = _run(root, "push_status.py", "--root", ".")
    for line in output.splitlines() if code == 0 else ["GitHub CI: UNVERIFIED (push_status.py did not finish)."]:
        print(f"[plan_engine] {line}")


def print_red_branch(root: Path) -> None:
    """In `next`: the last GitHub run when it FAILED, so it is read before work starts. Quiet without `gh`, a network or an answer in time.

    A run recorded with `push_status.py --explain` is one line that names the commit; a newer failed run is the full warning again.
    """
    if not (root / _SCRIPTS / "push_status.py").is_file():
        return
    code, output = _run(root, "push_status.py", "--root", ".", "--red-only", timeout=_RED_TIMEOUT)
    for line in output.splitlines() if code == 0 else []:
        print(f"\n[plan_engine] {line}")


def print_tier_notes(root: Path, checks: str, last_milestone: bool, changed: list[str], slug: str, index: int) -> None:
    """Next to the advance summary: what is still open before the commit, and before the plan is signed off."""
    if not checks:
        return
    if checks == "failed":
        print("[plan_engine] CHECKS FAILED: GitHub runs the same checks. Fix the findings printed above before committing.")
    elif checks == "unverified":
        print("[plan_engine] CHECKS UNVERIFIED: they did not finish (reason above). Run `diagnose.py ci --root . --checks`.")
    print_uncovered(root, changed, last_result(root, slug, index))
    _print_push_status(root)
    if not last_milestone or not (root / _SCRIPTS / "mini_ci_record.py").is_file():
        return
    code, output = _run(root, "mini_ci_record.py", "--root", ".")
    state = output.strip() if code == 0 else "unknown"
    if state == "passed":
        print("[plan_engine] Full run: `ci --fast` passed on this code.")
        return
    print(f"[plan_engine] FULL RUN NEEDED (last milestone): {_FULL_RUN_PROBLEMS.get(state, _FULL_RUN_PROBLEMS['unknown'])}. Run before sign-off (about 2 min):\n"
          f"  {launcher(root)} {(_SCRIPTS / 'diagnose.py').as_posix()} ci --root . --fast")
