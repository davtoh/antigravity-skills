#!/usr/bin/env python3
"""``diagnose.py regress-audit [<branch>] [<base>]``: gather branch-vs-base evidence as JSON (+ short markdown table).

The engine only collects evidence (decision D2); the recipe judges it. Exit codes: 0 clean, 1 findings, 2 usage/ref error.
Never edits skills, never commits, never touches the user's working tree (worktrees under ``.frontier/scratch/``).
"""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import regress_checks as checks
import regress_origin as origin
import regress_profile as profile_mod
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
    p.add_argument("--json", action="store_true", help="Output the full JSON document")


def _run_both(root: Path, resolved: dict[str, Any], command: list[str] | None, timeout: int) -> dict[str, Any]:
    """Run the test command on base and head worktrees; return runs + delta, always cleaning up."""
    runs: dict[str, dict[str, Any]] = {}
    tests: dict[str, set[str]] = {}
    scratch = Path(tempfile.mkdtemp(prefix="regress-", dir=_scratch_parent(root))).resolve()
    try:
        for label, sha in (("base", resolved["base_sha"]), ("head", resolved["head_sha"])):
            with wt.worktree(root, sha, scratch, label) as tree:
                tests[label] = wt.collect_tests(tree)
                runs[label] = wt.run_tests(tree, command, scratch / f"{label}.log", timeout)
                runs[label]["log"] = None if runs[label]["log"] is None else f"{label}.log (removed with scratch)"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return {"base": runs["base"], "head": runs["head"], **wt.compute_delta(tests["base"], tests["head"], runs["base"], runs["head"])}


def _scratch_parent(root: Path) -> str:
    parent = root / ".frontier" / "scratch"
    parent.mkdir(parents=True, exist_ok=True)
    return str(parent)


def _test_findings(result: dict[str, Any], head: str) -> list[dict[str, Any]]:
    out = []
    if result["delta"] == "new failure":
        out.append(checks.finding("tests", "(repo)", "new-failure", "high", "(test command)", 0, head, "tests pass at base but fail at head"))
    elif result["delta"] == "still failing":
        out.append(checks.finding("tests", "(repo)", "still-failing", "medium", "(test command)", 0, head, "tests fail at both refs"))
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
    tests = {"status": "ran", **_run_both(root, resolved, discovered["command"], args.timeout)}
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


def cmd_regress_audit(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    resolved = refs.resolve_refs(root, args.branch, args.base, getattr(args, "uncommitted", False))
    if "error" in resolved:
        print(json.dumps(resolved) if args.json else f"[regress-audit] {resolved['message']}", file=sys.stderr if not args.json else sys.stdout)
        return 2
    report = build_report(root, resolved, args)
    print(json.dumps(report, indent=2) if args.json else render_markdown(report))
    return 1 if any(f["severity"] != "info" for f in report["findings"]) else 0


main = cmd_regress_audit
