#!/usr/bin/env python3
"""Detached ``git worktree`` per ref plus a pipe-free test runner for ``regress-audit`` (AGENTS.md Rule 12).

The user's working tree is never touched: worktrees live under a scratch dir and are removed in ``finally``.
"""

import os
import re
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from regress_refs import git

_PY_TEST = re.compile(r"^\s*(?:async\s+)?def (test\w*)\(", re.M)
_JS_TEST = re.compile(r"""^\s*(?:it|test)\(\s*['"`]([^'"`]+)""", re.M)
_UNITTEST_FAILED = re.compile(r"^={70}\n(?:FAIL|ERROR): (\S+)(?: \(([\w.]+)\))?", re.M)
_PYTEST_FAILED = re.compile(r"^(?:FAILED|ERROR) (\S+::\S+)", re.M)
_TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py|[^/]*\.(test|spec)\.[jt]sx?)$")


@contextmanager
def worktree(root: Path, sha: str, scratch: Path, label: str) -> Iterator[Path]:
    """Create ``<scratch>/<label>`` as a detached worktree of ``sha``; always remove it, even on exceptions."""
    dest = (scratch / label).resolve()
    rc, _ = git(root, "worktree", "add", "--detach", "--force", str(dest), sha, timeout=300)
    try:
        if rc != 0:
            raise RuntimeError(f"git worktree add failed for {sha[:10]}")
        yield dest
    finally:
        git(root, "worktree", "remove", "--force", str(dest))
        shutil.rmtree(dest, ignore_errors=True)
        git(root, "worktree", "prune")


def collect_tests(tree: Path) -> set[str]:
    """Set of ``<file>::<name>`` test identifiers found by static scan (python ``def test*``, js ``it/test``)."""
    found: set[str] = set()
    for path in tree.rglob("*"):
        rel = path.relative_to(tree).as_posix()
        if ".git/" in f"{rel}/" or "node_modules/" in rel or not path.is_file() or not _TEST_FILE.search(rel):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rx = _PY_TEST if rel.endswith(".py") else _JS_TEST
        found.update(f"{rel}::{name}" for name in rx.findall(text))
    return found


def parse_counts(log: str) -> dict[str, int]:
    """Pass/fail/skip counts from unittest or pytest summaries (zeros when neither is recognised)."""
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    ran = re.findall(r"^Ran (\d+) tests?", log, re.M)
    if ran:
        total = sum(int(n) for n in ran)
        bad = sum(int(n) for _k, n in re.findall(r"(failures|errors)=(\d+)", log))
        skipped = sum(int(n) for n in re.findall(r"skipped=(\d+)", log))
        counts.update(failed=bad, skipped=skipped, passed=max(total - bad - skipped, 0))
        return counts
    for key, word in (("passed", "passed"), ("failed", "failed|error|errors"), ("skipped", "skipped")):
        m = re.search(rf"(\d+) (?:{word})\b", log.splitlines()[-1] if log.strip() else "")
        counts[key] = int(m.group(1)) if m else 0
    return counts


def failed_tests(log: str) -> list[str]:
    """Names of failing tests in unittest or pytest output, sorted; empty when neither format is recognised."""
    names = set(_PYTEST_FAILED.findall(log))
    for name, where in _UNITTEST_FAILED.findall(log):
        # Python 3.11+ prints `test_a (mod.Case.test_a)`, 3.10 prints `test_a (mod.Case)`.
        names.add(where if where.endswith(f".{name}") else f"{where}.{name}" if where else name)
    return sorted(names)


def run_tests(cwd: Path, command: list[str] | None, log_path: Path, timeout: int, env: dict[str, str] | None = None) -> dict[str, Any]:
    """Run ``command`` in ``cwd`` with stdout+stderr redirected to ``log_path`` (never a pipe)."""
    if not command:
        return {"status": "UNVERIFIED", "exit": None, "counts": {}, "log": None}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    status, code = "pass", 0
    try:
        with log_path.open("wb") as fh:
            code = subprocess.run(command, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, env=env).returncode
        status = "pass" if code == 0 else "fail"
    except subprocess.TimeoutExpired:
        status, code = "timeout", -1
    except OSError as exc:
        log_path.write_text(f"cannot run {command[0]}: {exc}\n", encoding="utf-8")
        status, code = "fail", 127
    text = log_path.read_text(encoding="utf-8", errors="replace")
    result: dict[str, Any] = {"status": status, "exit": code, "counts": parse_counts(text), "failed_tests": failed_tests(text), "log": str(log_path)}
    if status == "timeout":
        result["last_running"] = [" ".join(command)]
    return result


def classify_delta(base: dict[str, Any], head: dict[str, Any]) -> str:
    """``fixed`` / ``new failure`` / ``still failing`` / ``unchanged`` / ``timeout`` / ``unverified`` from two run results."""
    if "UNVERIFIED" in (base["status"], head["status"]):
        return "unverified"
    if "timeout" in (base["status"], head["status"]):
        return "timeout"
    b_ok, h_ok = base["status"] == "pass", head["status"] == "pass"
    if b_ok and not h_ok:
        return "new failure"
    if not b_ok and h_ok:
        return "fixed"
    if b_ok:
        return "unchanged"
    # Treat a run with any failure name absent from base as a new failure rather than "still failing".
    new_failures = set(head.get("failed_tests") or ()) - set(base.get("failed_tests") or ())
    return "new failure" if new_failures else "still failing"


def _related_name(a: str, b: str) -> bool:
    """True when one test name extends the other (a rename that narrows/widens the suffix), min 15 chars."""
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 15 and long_.startswith(short)


def _shared_stem(a: str, b: str) -> bool:
    """True when two in-file test names share a meaningful prefix stem (>= 15 chars, >= 3 tokens)."""
    prefix = os.path.commonprefix([a, b]).rstrip("_")
    return len(prefix) >= 15 and len([tok for tok in prefix.split("_") if tok]) >= 3


def _take_target(file_: str, name: str, added_by_name: dict[str, list[str]]) -> str | None:
    """Pop an added test matching ``name`` exactly, prefix-related (rename), or same-file shared-stem rename."""
    if added_by_name.get(name):
        return added_by_name[name].pop(0)
    for other, items in added_by_name.items():
        if items and _related_name(name, other):
            return items.pop(0)
    for other, items in added_by_name.items():
        if not items or not _shared_stem(name, other):
            continue
        for idx, candidate in enumerate(items):
            if candidate.rsplit("::", 1)[0] == file_:
                return items.pop(idx)
    return None


def _partition_relocations(removed: list[str], added: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Separate moved/split/renamed tests (same, prefix-related, or same-file shared-stem) from removals/additions."""
    added_by_name: dict[str, list[str]] = {}
    for item in added:
        added_by_name.setdefault(item.rsplit("::", 1)[-1], []).append(item)
    truly_removed: list[str] = []
    relocated: list[str] = []
    for item in removed:
        file_, name = item.rsplit("::", 1)
        target = _take_target(file_, name, added_by_name)
        if target:
            relocated.append(f"{item} -> {target}")
        else:
            truly_removed.append(item)
    truly_added = sorted(item for items in added_by_name.values() for item in items)
    return truly_removed, truly_added, relocated


def compute_delta(base_tests: set[str], head_tests: set[str], base_run: dict[str, Any], head_run: dict[str, Any]) -> dict[str, Any]:
    """Delta table row: status class, tests added/removed/relocated and the weakened flag (removed or existing pass->skip)."""
    removed, added, relocated = _partition_relocations(sorted(base_tests - head_tests), sorted(head_tests - base_tests))
    base_counts = base_run.get("counts", {})
    head_counts = head_run.get("counts", {})
    skip_delta = head_counts.get("skipped", 0) - base_counts.get("skipped", 0)
    timed_out = "timeout" in (base_run.get("status"), head_run.get("status"))
    passed_dropped = head_counts.get("passed", 0) < base_counts.get("passed", 0)
    # Brand-new @skipUnless tests increase skipped without lowering passed or exceeding len(added).
    # On timeout, partial passed counts drop because a ref stopped early, so preserve skip_delta without flagging more_skips.
    more_skips = (not timed_out) and skip_delta > 0 and (passed_dropped or skip_delta > len(added))
    return {
        "delta": classify_delta(base_run, head_run),
        "tests_added": added,
        "tests_removed": removed,
        "tests_relocated": relocated,
        "skip_delta": skip_delta,
        "weakened": bool(removed) or more_skips,
        "more_skips": more_skips,
    }


def is_dirty(root: Path) -> bool:
    rc, out = git(root, "status", "--porcelain")
    return rc == 0 and bool(out.strip())
