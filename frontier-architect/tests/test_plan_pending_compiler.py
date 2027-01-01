#!/usr/bin/env python3
"""Unit tests for plan_pending_compiler and `plan_engine.py compile-pending`."""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import plan_engine  # noqa: E402
from plan_parser import parse_plan_markdown  # noqa: E402
from plan_state import save_json  # noqa: E402

_LEAK_RE = re.compile(r"file:///|/Users/|/home/|[A-Za-z]:[/\\]Users[/\\]|\.venv[/\\]Scripts")


def _run_cli(root: Path, *argv: str) -> tuple[int, str]:
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = plan_engine.main(list(argv), root=root)
    return rc, buf.getvalue()


def _seed_queue_and_plan(root: Path, fdir: Path) -> None:
    fdir.mkdir(parents=True, exist_ok=True)
    (fdir / "LEARN_QUEUE.md").write_text(
        "\n".join([
            "# Workspace Learning Queue (1 plan(s))",
            "## Unresolved Project /learn Candidates",
            "- Keep config paths relative inside repo/settings.py",
            "- ... (+2 more; see per-plan LEARNING_SCAFFOLD.md)",
            "## Skill & Tooling /learn Candidates",
            "- none",
            "## Tooling & Script Gaps",
            f"- Check {root.as_posix()}/src/app.py using .venv\\Scripts\\python.exe",
            "## Unadopted Proposals",
            "- Add structured dry-run flag for handoff exporter",
            "## Escalated Root Causes (/app-debugger)",
            "- Flaky timeout in file:///Users/example/work/sample.py",
        ]) + "\n",
        encoding="utf-8",
    )
    plan_state_dir = fdir / "plans" / "demo_plan"
    plan_state_dir.mkdir(parents=True, exist_ok=True)
    save_json(plan_state_dir / "state.json", {
        "slug": "demo_plan", "title": "Demo Plan", "status": "in_progress",
        "plan_path": ".TODO/demo_plan.md",
        "milestones": [{"index": 1, "title": "Init", "status": "completed"}],
    })
    save_json(plan_state_dir / "retrospectives.json", [])


def _seed_pending_repo(root: Path) -> None:
    """Populate neutral synthetic .frontier/ and .diagnostics/ state with machine-local noise."""
    ddir = root / ".diagnostics"
    ddir.mkdir(parents=True, exist_ok=True)
    _seed_queue_and_plan(root, root / ".frontier")
    save_json(ddir / "trace_catalog.json", {"issues": [
        {"id": "TRC-001", "status": "resolved", "exception_type": "TimeoutError", "culprit_file": "src/old.py", "culprit_line": 9, "sample_messages": ["already fixed"]},
        {"id": "TRC-002", "status": "active", "exception_type": "KeyError", "culprit_file": f"{root.as_posix()}/src/worker.py", "culprit_line": 42, "sample_messages": ["Missing key in /home/alice/project/payload.json"]},
    ]})
    save_json(ddir / "defect_catalog.json", {"defects": [
        {"id": "DEFECT-001", "status": "active", "rule_id": "UNSAFE_EVAL", "severity": "HIGH", "file": "vendor/upstream_tool.py", "line": 12, "message": "Upstream false positive"},
        {"id": "DEFECT-002", "status": "active", "rule_id": "BARE_EXCEPT", "severity": "MEDIUM", "file": "src/service.py", "line": 88, "message": "Catch specific exception types"},
        {"id": "DEFECT-003", "status": "resolved", "rule_id": "DEAD_CODE", "severity": "LOW", "file": "src/old.py", "line": 3, "message": "Removed"},
    ]})


class TestPlanPendingCompiler(unittest.TestCase):
    """Tests for `plan_engine.py compile-pending`."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.addCleanup(self._tmp.cleanup)

    def test_clean_repo_is_noop(self) -> None:
        rc, out = _run_cli(self.root, "compile-pending", "--write", "--init")
        self.assertEqual(rc, 0)
        self.assertIn("Clean repo: 0 pending items", out)
        self.assertFalse((self.root / ".TODO").exists())

    def test_init_requires_write(self) -> None:
        rc, out = _run_cli(self.root, "compile-pending", "--init")
        self.assertEqual(rc, 1)
        self.assertIn("--init requires --write", out)

    def test_dry_run_preview_does_not_write_and_sanitizes_paths(self) -> None:
        _seed_pending_repo(self.root)
        rc, out = _run_cli(self.root, "compile-pending", "--slug", "preview_backlog")
        self.assertEqual(rc, 0)
        self.assertIn("Dry-run preview: .TODO/preview_backlog.md", out)
        self.assertFalse((self.root / ".TODO" / "preview_backlog.md").exists())
        self.assertIn("TRC-002", out)
        self.assertNotIn("TRC-001", out)
        self.assertIn("DEFECT-002", out)
        self.assertNotIn("DEFECT-003", out)
        self.assertIn("demo_plan", out)
        self.assertIn("missing retrospective entries", out)
        self.assertIsNone(_LEAK_RE.search(out), f"Found local path leakage in output:\n{out}")

    def test_write_init_creates_portable_registered_plan(self) -> None:
        _seed_pending_repo(self.root)
        rc, out = _run_cli(self.root, "compile-pending", "--write", "--init", "--slug", "handoff_backlog")
        self.assertEqual(rc, 0)
        self.assertIn("Wrote: .TODO/handoff_backlog.md", out)
        self.assertIn("Initialized plan ledger", out)
        plan_file = self.root / ".TODO" / "handoff_backlog.md"
        self.assertTrue(plan_file.is_file())
        content = plan_file.read_text(encoding="utf-8")
        self.assertIsNone(_LEAK_RE.search(content), f"Found local path leakage in plan:\n{content}")
        self.assertNotIn(self.root.as_posix(), content)
        parsed = parse_plan_markdown(content)
        self.assertEqual(len(parsed["milestones"]), 1)
        self.assertGreaterEqual(len(parsed["milestones"][0]["tasks"]), 8)
        self.assertTrue((self.root / ".frontier" / "plans" / "handoff_backlog" / "state.json").is_file())
        rc_st, out_st = _run_cli(self.root, "status", "handoff_backlog")
        self.assertEqual(rc_st, 0)
        self.assertIn("handoff_backlog", out_st)

    def test_exclude_defect_moves_item_out_of_checkboxes(self) -> None:
        _seed_pending_repo(self.root)
        rc, out = _run_cli(
            self.root, "compile-pending", "--write", "--slug", "filtered_backlog",
            "--exclude-defect", "defect-001", "--json",
        )
        self.assertEqual(rc, 0)
        data = json.loads(out)
        self.assertEqual([d["id"] for d in data["active_defects"]], ["DEFECT-002"])
        self.assertEqual([d["id"] for d in data["excluded_defects"]], ["DEFECT-001"])
        content = (self.root / ".TODO" / "filtered_backlog.md").read_text(encoding="utf-8")
        milestone_part, excluded_part = content.split("## Excluded Upstream / External Items")
        self.assertNotIn("DEFECT-001", milestone_part)
        self.assertIn("DEFECT-001", excluded_part)
        self.assertIn("upstream tooling ownership", excluded_part)

    def test_git_repo_without_a_remote_is_unknown_and_never_zero(self) -> None:
        subprocess.run(["git", "init", str(self.root)], check=True, capture_output=True)
        rc, out = _run_cli(self.root, "compile-pending")
        self.assertEqual(rc, 0)
        self.assertIn("unpushed commits: unknown", out)
        _seed_pending_repo(self.root)
        data = json.loads(_run_cli(self.root, "compile-pending", "--json")[1])
        self.assertIsNone(data["unpushed_commits"])
        self.assertEqual(data["git_state"], "no_remote")
        out = _run_cli(self.root, "compile-pending")[1]
        self.assertIn("unpushed: unknown", out)
        self.assertIn("Git state: unpushed commits unknown (no remote)", out)
        out = _run_cli(self.root, "compile-pending", "--repos", str(self.root))[1]
        self.assertIn("0 unpushed commit(s), 1 repo(s) unknown", out)

    def test_branch_without_upstream_counts_commits_on_no_remote_branch(self) -> None:
        work = self.root / "work"
        _make_repo_with_unpushed_commit(self.root / "remote.git", work)
        subprocess.run(["git", "-C", str(work), "checkout", "-q", "-b", "new"], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(work), "commit", "-q", "--allow-empty", "-m", "second"], check=True, capture_output=True)
        data = json.loads(_run_cli(work, "compile-pending", "--json")[1])
        self.assertEqual((data["unpushed_commits"], data["git_state"]), (2, "no_upstream"))
        self.assertIn("2 unpushed commit(s)", _run_cli(self.root, "compile-pending", "--repos", str(work))[1])

    def test_repos_rejects_write_and_init(self) -> None:
        for flag in ("--write", "--init"):
            rc, out = _run_cli(self.root, "compile-pending", "--repos", str(self.root), flag)
            self.assertEqual(rc, 1)
            self.assertIn("--repos is summary-only", out)

    def test_completed_plan_retro_warnings_hidden_unless_include_historical(self) -> None:
        _seed_pending_repo(self.root)
        legacy_dir = self.root / ".frontier" / "plans" / "legacy_done_plan"
        legacy_dir.mkdir(parents=True, exist_ok=True)
        save_json(legacy_dir / "state.json", {
            "slug": "legacy_done_plan", "title": "Legacy Done", "status": "completed",
            "plan_path": ".TODO/archive/legacy_done_plan.md",
            "milestones": [{"index": 1, "title": "Ship", "status": "completed"}],
        })
        save_json(legacy_dir / "retrospectives.json", [])
        rc_def, out_def = _run_cli(self.root, "compile-pending", "--json")
        self.assertEqual(rc_def, 0)
        warns_def = json.loads(out_def)["retro_integrity"]
        self.assertTrue(any("demo_plan" in w for w in warns_def))
        self.assertFalse(any("legacy_done_plan" in w for w in warns_def))
        rc_all, out_all = _run_cli(self.root, "compile-pending", "--include-historical", "--json")
        self.assertEqual(rc_all, 0)
        warns_all = json.loads(out_all)["retro_integrity"]
        self.assertTrue(any("demo_plan" in w for w in warns_all))
        self.assertTrue(any("legacy_done_plan" in w for w in warns_all))

    def test_repos_summary_reports_pending_unpushed_clean_and_missing(self) -> None:
        bare = self.root / "remote.git"
        repo_a = self.root / "repo_a"
        repo_b = self.root / "repo_b"
        missing = self.root / "does_not_exist"
        repo_b.mkdir()
        _make_repo_with_unpushed_commit(bare, repo_a)
        _seed_pending_repo(repo_a)
        rc_j, out_j = _run_cli(
            self.root, "compile-pending", "--repos", str(repo_a), "repo_b", str(missing),
            "--exclude-defect", "defect-001", "--json",
        )
        self.assertEqual(rc_j, 0)
        summary = json.loads(out_j)
        self.assertEqual(summary["mode"], "multi_repo_summary")
        self.assertEqual(summary["repos_needing_compile"], 1)
        self.assertEqual(summary["total_unpushed"], 1)
        row_a, row_b, row_m = summary["repos"]
        self.assertEqual(row_a["unpushed_commits"], 1)
        self.assertEqual(row_a["git_state"], "ok")
        self.assertEqual(row_a["counts"]["excluded_defects"], 1)
        self.assertIn("compile-pending --root ", row_a["compile_command"])
        self.assertIn("--write --init --exclude-defect DEFECT-001", row_a["compile_command"])
        self.assertIsNone(row_b["compile_command"])
        self.assertEqual(row_b["total_pending"], 0)
        self.assertFalse(row_m["exists"])
        self.assertEqual(row_m["git_state"], "missing")
        rc_t, out_t = _run_cli(self.root, "compile-pending", "--repos", str(repo_a), "repo_b", str(missing))
        self.assertEqual(rc_t, 0)
        self.assertIn("Multi-repo handoff summary (3 repo(s)", out_t)
        self.assertIn("1 unpushed commit(s)", out_t)
        self.assertIn("Next: plan_engine.py compile-pending --root ", out_t)
        self.assertIn("does_not_exist", out_t)
        self.assertIn("missing", out_t)


def _make_repo_with_unpushed_commit(bare: Path, work: Path) -> None:
    """Create a local bare remote + cloned repo with exactly one unpushed commit."""
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(work)], check=True, capture_output=True)
    for key, val in (("user.name", "Test User"), ("user.email", "test@example.com")):
        subprocess.run(["git", "-C", str(work), "config", key, val], check=True, capture_output=True)
    (work / "README.md").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "push", "-u", "origin", "HEAD"], check=True, capture_output=True)
    (work / "README.md").write_text("next\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "commit", "-am", "local unpushed"], check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
