#!/usr/bin/env python3
"""``diagnose.py regress-audit [<branch>] [<base>]``: gather branch-vs-base evidence as JSON (+ short markdown table).

The engine only collects evidence (decision D2); the recipe judges it. Exit codes: 0 clean, 1 findings, 2 usage/ref error.
Never edits skills, never commits, never touches the user's working tree (worktrees under ``.frontier/scratch/``).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any

import commit_message_guard
import mini_ci_checks
import mini_ci_detect
import mini_ci_parallel
import regress_checks as checks
import regress_origin as origin
import regress_profile as profile_mod
import regress_record
import regress_refs as refs
import regress_worktree as wt


def register_parser(sub: Any) -> None:
    p = sub.add_parser("regress-audit", help="Branch-vs-base improvement & regression evidence (tests on both refs, evals, contracts, budgets)")
    p.add_argument("branch", nargs="?", default=None, help="Branch/ref to audit (default: HEAD)")
    p.add_argument("base", nargs="?", default=None, help="Commit, tag, branch, PR number or URL (default: merge-base with main)")
    p.add_argument("--root", "--path", default=".", help="Repository root (default: .)")
    p.add_argument("--test-cmd", default=None, help="Override the discovered test command (shell-split)")
    p.add_argument("--no-tests", action="store_true", help="Skip running tests on both refs")
    p.add_argument("--uncommitted", action="store_true", help="Audit HEAD plus staged, unstaged and untracked files (default: committed code only)")
    p.add_argument("--timeout", type=int, default=900, help="Per-ref test timeout in seconds (default: 900)")
    p.add_argument("--due", action="store_true", help="Only say whether skill code changed since this branch's last full audit (exit 0 either way)")
    p.add_argument("--json", action="store_true", help="Output the full JSON document")


MAX_NAMED = 5  # failing tests named in a finding; the JSON run result lists them all


def _is_ci_fast_command(command: list[str] | None) -> bool:
    """True when `command` invokes `diagnose.py ci ... --fast`."""
    if not command or "ci" not in command or "--fast" not in command:
        return False
    return any(Path(part.replace("\\", "/")).name == "diagnose.py" for part in command)


def _run_tree_tests(tree: Path, command: list[str] | None, log_path: Path, timeout: int) -> dict[str, Any]:
    """Run suites directly when command is `diagnose.py ci --fast`, avoiding recursive `ci --checks` aborts."""
    child_env = {**os.environ, mini_ci_checks.REGRESS_CHILD_ENV: "1"}
    if not _is_ci_fast_command(command):
        return wt.run_tests(tree, command, log_path, timeout, env=child_env)
    steps = mini_ci_detect.build_ci_steps(tree, sys.executable)
    suites = [s for s in steps if mini_ci_checks.is_suite_step(s)]
    if not suites:
        return wt.run_tests(tree, command, log_path, timeout, env=child_env)
    return _run_suites(tree, suites, log_path, timeout, child_env)


_NO_TESTS_RAN = 5  # unittest exit code (Python 3.12+) for a file with zero tests


def _terminate_proc(proc: subprocess.Popen[bytes]) -> None:
    """Stop a timed-out test subprocess cleanly without leaving cwd locks on Windows."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def _run_part_proc(part: mini_ci_parallel.Part, cwd: Path, env: dict[str, str], log_file: Path, deadline: float,
                   chrome_sem: threading.Semaphore, cancel: threading.Event, lock: threading.Lock,
                   active: dict[str, subprocess.Popen[bytes]]) -> int:
    acquired = False
    try:
        while part.chrome and not acquired:
            if cancel.is_set() or time.monotonic() >= deadline:
                return -1
            acquired = chrome_sem.acquire(timeout=0.1)
        if cancel.is_set() or time.monotonic() >= deadline:
            return -1
        with log_file.open("wb") as fh:
            fh.write(f"=== {' '.join(part.command)} ===\n".encode("utf-8"))
            fh.flush()
            try:
                proc = subprocess.Popen(part.command, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, env=env)
            except OSError as exc:
                fh.write(f"cannot run suite: {exc}\n".encode("utf-8"))
                return 127
            with lock:
                cancelled = cancel.is_set()
                if not cancelled:
                    active[part.name] = proc
            if cancelled:
                _terminate_proc(proc)
                return -1
            try:
                rc = proc.wait(timeout=max(0.1, deadline - time.monotonic()))
                return 0 if rc == _NO_TESTS_RAN else rc
            except subprocess.TimeoutExpired:
                _terminate_proc(proc)
                return -1
            finally:
                with lock:
                    active.pop(part.name, None)
    finally:
        if acquired:
            chrome_sem.release()


def _run_parts_parallel(cwd: Path, parts: list[mini_ci_parallel.Part], deadline: float, env: dict[str, str],
                        part_dir: Path) -> tuple[int, bool, list[str], list[Path]]:
    jobs = mini_ci_parallel.default_jobs()
    chrome_sem = threading.Semaphore(mini_ci_parallel.MAX_CHROME_PARTS)
    lock, cancel = threading.Lock(), threading.Event()
    active: dict[str, subprocess.Popen[bytes]] = {}
    ordered_logs = [(p.name, part_dir / f"{p.name.replace('/', '__')}.log") for p in parts]
    code, timed_out, last_running = 0, False, []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures: dict[Future[int], str] = {
            pool.submit(_run_part_proc, p, cwd, env, log, deadline, chrome_sem, cancel, lock, active): p.name
            for p, (_, log) in zip(parts, ordered_logs)
        }
        pending, expired = set(futures), set()
        while pending and not timed_out:
            done, pending = wait(pending, timeout=max(0.0, deadline - time.monotonic()), return_when=FIRST_COMPLETED)
            timed_out = not done
            for fut in done:
                rc = fut.result()
                if rc == -1 and time.monotonic() >= deadline:  # the part saw the deadline before this loop did
                    timed_out = True
                    expired.add(futures[fut])
                code = rc if code == 0 and rc != 0 else code
        if timed_out:
            cancel.set()
            with lock:
                procs = list(active.values())
                last_running = sorted({*expired, *(futures[f] for f in pending), *active.keys()})
            for proc in procs:
                _terminate_proc(proc)
    return code, timed_out, last_running, [log for _, log in ordered_logs if log.is_file()]


def _run_serial_steps(cwd: Path, steps: list[list[str]], deadline: float, env: dict[str, str],
                      fh: Any) -> tuple[int, bool, list[str]]:
    code = 0
    for step in steps:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return -1, True, [" ".join(step)]
        fh.write(f"=== {' '.join(step)} ===\n".encode("utf-8"))
        fh.flush()
        try:
            rc = subprocess.run(step, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, timeout=remaining, env=env).returncode
        except subprocess.TimeoutExpired:
            return -1, True, [" ".join(step)]
        except OSError as exc:
            fh.write(f"cannot run suite: {exc}\n".encode("utf-8"))
            rc = 127
        code = rc if code == 0 and rc != 0 else code
    return code, False, []


def _run_suites(cwd: Path, suites: list[list[str]], log_path: Path, timeout: int, env: dict[str, str]) -> dict[str, Any]:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    parts, rest = mini_ci_parallel.split_suites(suites, cwd)
    code, timed_out, last_running, part_logs = 0, False, [], []
    part_dir = Path(tempfile.mkdtemp(prefix="ra-parts-", dir=log_path.parent))
    try:
        if parts:
            code, timed_out, last_running, part_logs = _run_parts_parallel(cwd, parts, deadline, env, part_dir)
        with log_path.open("wb") as fh:
            for plog in part_logs:
                fh.write(plog.read_bytes())
            if rest and not timed_out:
                rc, timed_out, last_running = _run_serial_steps(cwd, rest, deadline, env, fh)
                code = rc if timed_out or (code == 0 and rc != 0) else code
    finally:
        shutil.rmtree(part_dir, ignore_errors=True)
    status = "timeout" if timed_out else ("pass" if code == 0 else "fail")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    result: dict[str, Any] = {"status": status, "exit": -1 if timed_out else code, "counts": wt.parse_counts(text), "failed_tests": wt.failed_tests(text), "log": str(log_path)}
    if timed_out and last_running:
        result["last_running"] = last_running
    return result


def _run_both(root: Path, resolved: dict[str, Any], command: list[str] | None, timeout: int) -> dict[str, Any]:
    """Run the test command on base and head worktrees; return runs + delta, always cleaning up."""
    runs: dict[str, dict[str, Any]] = {}
    tests: dict[str, set[str]] = {}
    scratch = Path(tempfile.mkdtemp(prefix="regress-", dir=_scratch_parent(root))).resolve()
    try:
        for label, sha in (("base", resolved["base_sha"]), ("head", resolved["head_sha"])):
            with wt.worktree(root, sha, scratch, label) as tree:
                tests[label] = wt.collect_tests(tree)
                runs[label] = _run_tree_tests(tree, command, scratch / f"{label}.log", timeout)
                runs[label]["log"] = None if runs[label]["log"] is None else f"{label}.log (removed with scratch)"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return {"base": runs["base"], "head": runs["head"], **wt.compute_delta(tests["base"], tests["head"], runs["base"], runs["head"])}


def _scratch_parent(root: Path) -> str:
    parent = root / ".frontier" / "scratch"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def _name_failures(item: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Add the failing tests to the detail, after the id is made: the id must not change with the list."""
    before = set(result["base"].get("failed_tests", []))
    names = [n for n in result["head"].get("failed_tests", []) if item["kind"] == "still-failing" or n not in before]
    if names:
        more = f" and {len(names) - MAX_NAMED} more" if len(names) > MAX_NAMED else ""
        item["detail"] += f": {', '.join(names[:MAX_NAMED])}{more}"
    return item


def _timeout_detail(item: dict[str, Any], result: dict[str, Any], timed_out_refs: list[str]) -> dict[str, Any]:
    """Attach last-running suite/test and partial skip delta after the finding id is hashed."""
    running = [f"{name}: {', '.join(result[name]['last_running'])}" for name in timed_out_refs if result.get(name, {}).get("last_running")]
    if running:
        item["detail"] += f"; last running: {'; '.join(running)}"
    if result.get("skip_delta"):
        b_skip = result.get("base", {}).get("counts", {}).get("skipped", 0)
        h_skip = result.get("head", {}).get("counts", {}).get("skipped", 0)
        item["detail"] += f"; partial skip delta: {b_skip} -> {h_skip}"
    return item


def _test_findings(result: dict[str, Any], head: str) -> list[dict[str, Any]]:
    out = []
    if result["delta"] == "timeout":
        timed_out_refs = [name for name in ("base", "head") if result.get(name, {}).get("status") == "timeout"]
        item = checks.finding("tests", "(repo)", "test-timeout", "high", "(test command)", 0, head, f"test run timed out at {', '.join(timed_out_refs) or 'unknown'}")
        out.append(_timeout_detail(item, result, timed_out_refs))
    elif result["delta"] == "new failure":
        why = "tests pass at base but fail at head" if result.get("base", {}).get("status", "pass") == "pass" else "new test failure(s) at head"
        item = checks.finding("tests", "(repo)", "new-failure", "high", "(test command)", 0, head, why)
        out.append(_name_failures(item, result))
    elif result["delta"] == "still failing":
        item = checks.finding("tests", "(repo)", "still-failing", "medium", "(test command)", 0, head, "tests fail at both refs")
        out.append(_name_failures(item, result))
    if result["weakened"]:
        why = f"{len(result['tests_removed'])} test(s) removed" + ("; more skips at head" if result["more_skips"] else "")
        out.append(checks.finding("tests", "(repo)", "weakened-tests", "high", "(test files)", 0, head, why))
    return out


def _test_section(root: Path, resolved: dict[str, Any], args: argparse.Namespace) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """``(test_command, tests, findings)``: discovery (D6), then runs on both refs unless skipped."""
    discovered = profile_mod.discover_test_command(root)
    if args.test_cmd:
        discovered = {"command": profile_mod.split_command(args.test_cmd), "source": "--test-cmd", "status": "detected"}
    tests: dict[str, Any] = {"status": "UNVERIFIED", "reason": "skipped (--no-tests)" if args.no_tests else "no test command discovered"}
    if not discovered["command"] or args.no_tests:
        return discovered, tests, []
    both = _run_both(root, resolved, discovered["command"], args.timeout)
    status = "timeout" if both["delta"] == "timeout" else "ran"
    tests = {"status": status, **both}
    return discovered, tests, _test_findings(tests, resolved["head_sha"])


def build_report(root: Path, resolved: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    base, head = resolved["base_sha"], resolved["head_sha"]
    base_files, head_files = profile_mod.list_files(root, base), profile_mod.list_files(root, head)
    prof = profile_mod.detect_profile(base_files, head_files)
    units = profile_mod.changed_units(root, base, head, prof["skills"])
    changed = [f for u in units.values() for kind in u.values() for f in kind]
    modes = checks.new_cli_modes(root, base, head, prof["skills"]) if prof["profile"] == "skills" else {}
    skill_checks = checks.eval_parity(root, base, head, prof["skills"], prof["profile"], modes)
    skill_checks += checks.contract_diff(root, base, head, prof["skills"], prof["profile"], head_files)
    budget_rows, budget_found = checks.budget_delta(root, base, head, changed)
    command, tests, test_found = _test_section(root, resolved, args)
    findings = test_found + [f for f in skill_checks if f.get("status") != "N/A"] + budget_found
    findings += commit_message_guard.wrapper_findings(root, base, head)
    origin.add_origins(root, resolved, findings)
    return {
        "refs": resolved, "profile": prof, "changed_units": units, "dirty_tree": wt.is_dirty(root),
        "test_command": command, "tests": tests, "budget": budget_rows,
        "not_applicable": [f for f in skill_checks if f.get("status") == "N/A"],
        "findings": findings,
    }


def render_markdown(report: dict[str, Any]) -> str:
    refs_, prof, tests = report["refs"], report["profile"], report["tests"]
    lines = [
        f"## regress-audit: {refs_['head_name']} ({refs_['head_sha'][:10]}) vs {refs_['base_source']} ({refs_['base_sha'][:10]})",
        f"Profile: **{prof['profile']}** | skills: {', '.join(prof['skills']) or 'none'} | dirty tree: {report['dirty_tree']}",
        f"Tests: **{tests.get('delta', tests['status'])}** (command: {report['test_command']['source'] or 'none'})",
    ]
    for item in report["not_applicable"]:
        lines.append(f"- N/A (not a pass): {item['check']}: {item['reason']}")
    lines += ["", "| Severity | Id | Check | Skill | Evidence | Detail | Introduced by |", "| :-- | :-- | :-- | :-- | :-- | :-- | :-- |"]
    order = {"high": 0, "medium": 1, "low": 2, "info": 3}
    for f in sorted(report["findings"], key=lambda f: (order.get(f["severity"], 9), f["id"])):
        ev = f["evidence"]
        lines.append(f"| {f['severity']} | {f['id']} | {f['check']} | {f['skill']} | {ev['file']}:{ev['line']} @{ev['ref'][:10]} | {f['detail']} | {origin.label(f)} |")
    if not report["findings"]:
        lines.append("| - | none | - | - | - | no findings | - |")
    return "\n".join(lines)


def _ref_error(resolved: dict[str, Any], as_json: bool) -> int:
    print(json.dumps(resolved) if as_json else f"[regress-audit] {resolved['message']}", file=sys.stderr if not as_json else sys.stdout)
    return 2


def cmd_regress_audit(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if getattr(args, "due", False):
        given = args.branch or args.base
        verdict = {"error": "due-takes-no-ref", "message": f"--due reads the checked-out branch; remove '{given}'"} if given else regress_record.due(root)
        if "error" in verdict:
            return _ref_error(verdict, args.json)
        print(json.dumps(verdict) if args.json else regress_record.render(verdict))
        return 0
    resolved = refs.resolve_refs(root, args.branch, args.base, getattr(args, "uncommitted", False))
    if "error" in resolved:
        return _ref_error(resolved, args.json)
    report = build_report(root, resolved, args)
    print(json.dumps(report, indent=2) if args.json else render_markdown(report))
    if regress_record.is_full(root, args, report["tests"]):
        try:
            regress_record.record(root, resolved["head_sha"])
        except OSError as exc:
            print(f"[regress-audit] WARNING: this audit was not recorded, so --due will not know about it: {exc}", file=sys.stderr)
    return 1 if any(f["severity"] != "info" for f in report["findings"]) else 0


main = cmd_regress_audit
