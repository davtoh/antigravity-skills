#!/usr/bin/env python3
"""Run the unittest files of the discovered suites in parallel parts, one process per file, and print one total.

A file that fails is run again alone after the others. If it then passes it is reported as FLAKY by name; if it fails
again, the run fails. Logs of failed files are kept in `.diagnostics/ci_parts/<run>/`. The last line,
`[mini-ci] TOTAL: ...`, is what `plan_engine verify` records.

As a script it runs the files it is given, `mini_ci_parallel.py --root . <test file>...`, or every suite with `--all` (GitHub).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import mini_ci_times
from mini_ci_detect import discover_skill_test_dirs

MAX_CHROME_PARTS = 4
LOG_DIR = Path(".diagnostics") / "ci_parts"
KEEP_RUNS = 5  # log folders of earlier runs
PROGRESS_SECONDS = 15.0
TAIL_LINES = 60
_NO_TESTS_RAN = 5  # unittest's exit code since Python 3.12 for a file without tests; a whole-suite run ignores such files
_CHROME = re.compile(r"find_chrome|chrome_available|Chrome/Chromium")
_IMPORT = re.compile(r"^\s*(?:from|import)\s+(\w+)", re.M)
_RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
_BAD = re.compile(r"\b(?:failures|errors|unexpected successes)=(\d+)")
_SKIPPED = re.compile(r"\bskipped=(\d+)")
_RESULT = re.compile(r"^(?:OK|FAILED|NO TESTS RAN)\b.*$", re.M)


@dataclass(frozen=True)
class Part:
    """One test file and the command that runs only it."""
    name: str
    command: tuple[str, ...]
    chrome: bool = False
    size: int = 0


@dataclass(frozen=True)
class Outcome:
    part: Part
    code: int
    passed: int
    failed: int
    skipped: int
    seconds: float
    log: Path

    @property
    def ok(self) -> bool:
        return self.code == 0


def default_jobs() -> int:
    """At most half the CPU cores: the other half keeps timing tests and the user's machine usable."""
    return max(1, (os.cpu_count() or 2) // 2)


def chrome_files(tests_dir: Path) -> set[str]:
    """Names of the files in ``tests_dir`` that start Chrome, themselves or through a sibling they import."""
    texts = {p.stem: p.read_text(encoding="utf-8", errors="replace") for p in tests_dir.glob("*.py")}
    found = {stem for stem, text in texts.items() if _CHROME.search(text)}
    imports = {stem: set(_IMPORT.findall(text)) & texts.keys() for stem, text in texts.items()}
    while more := {stem for stem, used in imports.items() if stem not in found and used & found}:
        found |= more
    return {f"{stem}.py" for stem in found}


def expand(step: list[str], root: Path) -> list[Part]:
    """One part per test file of a `python -m unittest discover -s DIR -p PATTERN` step; [] when it must run as it is."""
    if len(step) < 8 or step[1:5] != ["-m", "unittest", "discover", "-s"] or step[6] != "-p":
        return []
    tests_dir, pattern = root / step[5], step[7]
    files = sorted(tests_dir.glob(pattern))
    if not files or any(p.parent != tests_dir for p in tests_dir.rglob(pattern)):  # discovery also enters packages
        return []
    chrome = chrome_files(tests_dir)
    return [Part(f"{step[5]}/{f.name}", (*step[:7], f.name, *step[8:]), f.name in chrome, f.stat().st_size) for f in files]


def split_suites(suites: list[list[str]], root: Path) -> tuple[list[Part], list[list[str]]]:
    """`(parts, steps that cannot be split)`."""
    parts: list[Part] = []
    rest: list[list[str]] = []
    for step in suites:
        found = expand(step, root)
        parts += found
        if not found:
            rest.append(step)
    return parts, rest


def parse_result(text: str, code: int) -> tuple[int, int, int]:
    """`(passed, failed, skipped)` of one unittest log; a file that broke before its summary counts as one failure."""
    ran, results = _RAN.findall(text), _RESULT.findall(text)
    if not ran or not results:
        return 0, int(code != 0), 0
    failed = sum(int(n) for n in _BAD.findall(results[-1]))
    skipped = sum(int(n) for n in _SKIPPED.findall(results[-1]))
    failed = max(failed, int(code not in (0, _NO_TESTS_RAN)))
    return max(0, int(ran[-1]) - failed - skipped), failed, skipped


def run_part(part: Part, root: Path, env: dict[str, str] | None, logs: Path, suffix: str = "") -> Outcome:
    log = logs / f"{part.name.replace('/', '__')}{suffix}.log"
    start = time.monotonic()
    with log.open("wb") as fh:
        code = subprocess.run(part.command, cwd=str(root), env=env, stdout=fh, stderr=subprocess.STDOUT, check=False).returncode
    counts = parse_result(log.read_text(encoding="utf-8", errors="replace"), code)
    return Outcome(part, 0 if code == _NO_TESTS_RAN else code, *counts, time.monotonic() - start, log)


class _Queue:
    """Hands out the slowest parts of the last run first, never more than `MAX_CHROME_PARTS` Chrome ones at a time.

    Parts without a time go before those, Chrome ones first and then by file size.
    """

    def __init__(self, parts: list[Part], times: dict[str, float] | None = None) -> None:
        known = times or {}
        self._waiting = sorted(parts, key=lambda p: (p.name in known, -known.get(p.name, 0.0), not p.chrome, -p.size))
        self._chrome = 0
        self.running: dict[str, float] = {}
        self._lock = threading.Lock()

    def take(self) -> Part | None:
        with self._lock:
            part = next((p for p in self._waiting if not p.chrome or self._chrome < MAX_CHROME_PARTS), None)
            if part:
                self._waiting.remove(part)
                self._chrome += part.chrome
                self.running[part.name] = time.monotonic()
            return part

    def done(self, part: Part) -> None:
        with self._lock:
            self._chrome -= part.chrome
            self.running.pop(part.name, None)

    def longest(self) -> str:
        with self._lock:
            if not self.running:
                return "nothing"
            name = min(self.running, key=self.running.__getitem__)
            return f"{name} for {time.monotonic() - self.running[name]:.0f} s"


def _run_all(parts: list[Part], root: Path, env: dict[str, str] | None, jobs: int, logs: Path) -> list[Outcome]:
    """First pass over every part, with a progress line now and then so that a hang shows its file."""
    queue, outcomes, last = _Queue(parts, mini_ci_times.load(root)), [], time.monotonic()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        active: dict[Future[Outcome], Part] = {}
        while True:
            while len(active) < jobs and (part := queue.take()):
                active[pool.submit(run_part, part, root, env, logs)] = part
            if not active:
                return outcomes
            finished, _ = wait(active, timeout=PROGRESS_SECONDS, return_when=FIRST_COMPLETED)
            for future in finished:
                queue.done(active.pop(future))
                outcomes.append(future.result())
            if active and time.monotonic() - last >= PROGRESS_SECONDS:
                last = time.monotonic()
                bad = sum(not o.ok for o in outcomes)
                print(f"  [tests] {len(outcomes)}/{len(parts)} files, {bad} failed so far; longest running: {queue.longest()}", flush=True)


def _print_failure(outcome: Outcome, root: Path) -> None:
    lines = outcome.log.read_text(encoding="utf-8", errors="replace").splitlines()
    print(f"  FAILED {outcome.part.name} (exit {outcome.code}), log: {outcome.log.relative_to(root).as_posix()}")
    for line in lines[-TAIL_LINES:]:
        print(f"    | {line}")


def _new_log_dir(root: Path) -> Path:
    """A folder for this run only, so two runs at the same time keep their own logs; older folders are pruned."""
    base = root / LOG_DIR
    base.mkdir(parents=True, exist_ok=True)
    for old in sorted(d for d in base.iterdir() if d.is_dir())[:-KEEP_RUNS]:
        shutil.rmtree(old, ignore_errors=True)
    return Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=base))


def _retry_failed(firsts: list[Outcome], root: Path, env: dict[str, str] | None, logs: Path) -> tuple[list[Outcome], list[Outcome]]:
    """`(last outcome of every part, first outcome of the flaky ones)`; each failed part runs again with nothing beside it."""
    final, flaky = [], []
    for first in firsts:
        last = first
        if not first.ok:
            print(f"  [tests] {first.part.name} failed; running it again alone", flush=True)
            last = run_part(first.part, root, env, logs, ".retry")
            if last.ok:
                flaky.append(first)
        final.append(last)
    return final, flaky


def run_parts(parts: list[Part], root: Path, env: dict[str, str] | None, jobs: int, retry: bool = True,
              report: dict[str, Any] | None = None) -> int:
    """Run every part, retry the failed ones alone, print the failures, the flaky files and one total.

    ``report`` receives ``total`` (the printed line) and ``flaky`` (file names).
    """
    start = time.monotonic()
    logs = _new_log_dir(root)
    print(f"  [tests] {len(parts)} files, up to {jobs} at a time", flush=True)
    firsts = _run_all(parts, root, env, jobs, logs)
    final, flaky = _retry_failed(firsts, root, env, logs) if retry else (firsts, [])
    for outcome in final:
        if outcome.ok:
            outcome.log.unlink(missing_ok=True)
    if not any(logs.iterdir()):
        logs.rmdir()
    bad = [o for o in final if not o.ok]
    for outcome in bad:
        _print_failure(outcome, root)
    for outcome in flaky:
        print(f"  FLAKY {outcome.part.name}: failed, then passed alone. First log: {outcome.log.relative_to(root).as_posix()}")
    total = (f"[mini-ci] TOTAL: {sum(o.passed for o in final)} passed, {sum(o.failed for o in final)} failed, "
             f"{sum(o.skipped for o in final)} skipped, {len(flaky)} flaky files, {len(final)} files in {time.monotonic() - start:.0f} s")
    print(total, flush=True)
    mini_ci_times.save(root, {o.part.name: o.seconds for o in firsts if o.ok})
    if report is not None:
        report.update(total=total, flaky=[o.part.name for o in flaky])
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run test files in parallel parts and print one total")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    parser.add_argument("--jobs", type=int, default=default_jobs(), help="Files to run at a time (default: half the CPU cores)")
    parser.add_argument("--all", action="store_true", help="Run the suites of every skill, the ones `diagnose.py ci --fast` runs")
    parser.add_argument("files", nargs="*", help="Test files, relative to the root")
    args = parser.parse_args(argv)
    if args.all == bool(args.files):
        parser.error("pass test files or --all")
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console may not know a character in a failed test's log
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(args.root).resolve()
    wanted = [f"{folder}/test_*.py" for folder in discover_skill_test_dirs(root)] if args.all else args.files
    steps = [[sys.executable, "-m", "unittest", "discover", "-s", Path(f).parent.as_posix(), "-p", Path(f).name] for f in wanted]
    if not steps:
        print(f"[mini-ci] Error: no test suites under {root}", file=sys.stderr)
        return 2
    parts, missing = split_suites(steps, root)
    if missing:
        print(f"[mini-ci] Error: no such test file: {', '.join(f'{s[5]}/{s[7]}' for s in missing)}", file=sys.stderr)
        return 2
    return run_parts(parts, root, None, max(1, args.jobs))


if __name__ == "__main__":
    sys.exit(main())
