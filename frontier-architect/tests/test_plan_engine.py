#!/usr/bin/env python3
"""Comprehensive branch-complete unit tests for Frontier Architect plan engine.

Tests markdown parser, checklist in-place patcher, state ledger transitions,
cross-platform path resolution, and CLI subcommands with zero external dependencies.
"""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

_REAL_POPEN = subprocess.Popen
SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine
import plan_telemetry as pt
from plan_retro_integrity import _grade_cap
from plan_parser import (
    _extract_verifiers, _is_section_boundary, discover_plans,
    parse_plan_markdown, patch_milestone_checkboxes, slugify,
)
from plan_state import (
    _calc_active_milestone, bootstrap_plan, get_frontier_dir, get_git_sha,
    get_repo_root, load_json, record_milestone_advance, resolve_plan_path, save_json,
)


class TestPlanParser(unittest.TestCase):
    """Unit tests for plan_parser.py markdown parsing and discovery."""

    def test_slugify(self):
        self.assertEqual(slugify("Milestone 1: Plan Engine"), "milestone_1_plan_engine")
        self.assertEqual(slugify("  ***Special   Chars---!!!  "), "special_chars")
        self.assertEqual(slugify(""), "unnamed_plan")

    def test_discover_plans(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for d in (".plans", ".TODO", "node_modules"):
                (root / d).mkdir()
            p1, p2 = root / ".plans" / "plan_a.md", root / ".TODO" / "plan_b.md"
            ign = root / "node_modules" / "plan_c.md"
            lp = root / ".TODO" / "learning_proposal_x.md"
            for p in (p1, p2, ign, lp):
                p.write_text("# Plan", encoding="utf-8")
            found = [p.name for p in discover_plans(root)]
            self.assertNotIn("learning_proposal_x.md", found)
            self.assertIn("plan_a.md", found)
            self.assertIn("plan_b.md", found)
            self.assertNotIn("plan_c.md", found)

    def test_parse_plan_markdown_full_and_variations(self):
        md = (
            "# Main Architecture Plan\n\nTests: `pytest tests/`\n\n### Milestone 1: Core Setup\n"
            "- [x] 1.1 First task\n- [ ] 1.2 Second task\n\n"
            "### **Milestone 2**: Advanced Features\n* [ ] 2.1 Third task\n"
            "  - [ ] Nested subtask\n\n## Scenario Matrix\n| Col 1 | Col 2 |\n\n"
            "### 4.1 Non-Milestone Section\n- Non-task bullet\n\n"
            "```bash\npython -m unittest discover tests\n# comment\npytest tests/\n```\n"
        )
        parsed = parse_plan_markdown(md)
        self.assertEqual(parsed["title"], "Main Architecture Plan")
        self.assertEqual(len(parsed["milestones"]), 2)
        m1, m2 = parsed["milestones"][0], parsed["milestones"][1]
        self.assertEqual(m1["index"], 1)
        self.assertFalse(m1["is_complete"])
        self.assertEqual(m2["index"], 2)
        self.assertEqual(len(m2["tasks"]), 2)
        self.assertIn("python -m unittest discover tests", parsed["verification_commands"])
        self.assertIn("pytest tests/", parsed["verification_commands"])

    def test_parse_plan_markdown_plain_bullets(self):
        md = (
            "# Plain Bullets Plan\n\nTests: `pytest tests/`\n\n### Phase 1: Core Worker\n"
            "- **`intelligent_tracker/batch.py`**: Add progress callback\n"
            "- **`video_transcoder.py`**: Add async transcode\n\n"
            "### Milestone 2: Service Layer\n"
            "- **`video_jobs.py`**: Add job manager\n"
        )
        parsed = parse_plan_markdown(md)
        self.assertEqual(len(parsed["milestones"]), 2)
        m1 = parsed["milestones"][0]
        self.assertEqual(m1["index"], 1)
        self.assertEqual(len(m1["tasks"]), 2)
        self.assertFalse(m1["tasks"][0]["checked"])
        self.assertIn("batch.py", m1["tasks"][0]["text"])

    def test_section_boundary_and_verifiers(self):
        self.assertTrue(_is_section_boundary("## 2. Requirements"))
        self.assertTrue(_is_section_boundary("### 4.1 Sign-Off"))
        self.assertFalse(_is_section_boundary("### Milestone 1: Init"))
        self.assertFalse(_is_section_boundary("## Scenario Matrix"))
        self.assertFalse(_is_section_boundary("- [ ] Task item"))
        self.assertEqual(_extract_verifiers("No code blocks"), [])
        self.assertEqual(_extract_verifiers("```python\n# only comments\n```"), [])
        table_md = (
            "| Scenario | Verification Check |\n| :--- | :--- |\n"
            "| SC-01 | `python -m unittest tests/test_video_jobs.py` |\n"
            "| SC-02 | `python` prose and `python scripts/plan_engine.py init <plan>` |\n"
        )
        self.assertEqual(_extract_verifiers(table_md), ["python -m unittest tests/test_video_jobs.py"])


class TestChecklistPatching(unittest.TestCase):
    """Unit tests for in-place markdown checkbox modification."""

    def test_patch_milestone_checkboxes(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.md"
            p.write_text(
                "Tests: `pytest tests/`\n\n### Milestone 1: First\n- [ ] Task 1.1\n- [ ] Task 1.2\n\n"
                "### Milestone 2: Second\n- [ ] Task 2.1\n",
                encoding="utf-8",
            )
            count = patch_milestone_checkboxes(p, 1)
            self.assertEqual(count, 2)
            content = p.read_text(encoding="utf-8")
            self.assertIn("- [x] Task 1.1", content)
            self.assertIn("- [x] Task 1.2", content)
            self.assertIn("- [ ] Task 2.1", content)

    def test_patch_plain_bullet_tasks(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.md"
            p.write_text(
                "Tests: `pytest tests/`\n\n### Phase 1: First\n- Bullet task 1\n- Bullet task 2\n\n"
                "### Phase 2: Second\n- Bullet task 3\n",
                encoding="utf-8",
            )
            count = patch_milestone_checkboxes(p, 1)
            self.assertEqual(count, 2)
            content = p.read_text(encoding="utf-8")
            self.assertIn("- [x] Bullet task 1", content)
            self.assertIn("- [x] Bullet task 2", content)
            self.assertIn("- Bullet task 3", content)

    def test_patch_preserves_crlf_and_non_targets(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "plan.md"
            p.write_bytes(b"Tests: `pytest tests/`\n\n### Milestone 1: A\r\n- [ ] Task\r\n### Notes\r\n- [ ] Note\r\n")
            count = patch_milestone_checkboxes(p, 1)
            self.assertEqual(count, 1)
            raw = p.read_bytes()
            self.assertIn(b"\r\n", raw)
            self.assertIn(b"- [x] Task\r\n", raw)
            self.assertIn(b"- [ ] Note\r\n", raw)
            self.assertEqual(patch_milestone_checkboxes(p, 99), 0)


class TestPlanState(unittest.TestCase):
    """Unit tests for plan_state.py state ledgers and workspace persistence."""

    def test_repo_root_and_frontier_dir(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            (root / ".git").mkdir()
            sub = root / "src" / "deep"
            sub.mkdir(parents=True)
            self.assertEqual(get_repo_root(sub), root)
            fdir = get_frontier_dir(root)
            self.assertTrue((fdir / ".gitignore").exists())
            self.assertIn("*", (fdir / ".gitignore").read_text(encoding="utf-8"))

    def test_repo_root_prefers_skills_child_with_sibling_rules_repo(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td).resolve()
            skills = parent / "skills"
            rules = parent / "rules"
            (skills / ".git").mkdir(parents=True)
            (rules / ".git").mkdir(parents=True)
            (parent / ".frontier").mkdir()
            with patch("sys.stderr", io.StringIO()):
                self.assertEqual(get_repo_root(parent), skills)
            self.assertEqual(get_repo_root(rules), rules)

    def test_launchers_check_venv_between_dot_venv_and_virtual_env(self):
        repo_root = SKILL_DIR.parent
        for skill in ("frontier-architect", "system-diagnostics"):
            sh_text = (repo_root / skill / "scripts" / "py.sh").read_text(encoding="utf-8")
            sh_tokens = (
                '"$PWD/.venv/bin/python"',
                '"$PWD/.venv/Scripts/python.exe"',
                '"$PWD/venv/bin/python"',
                '"$PWD/venv/Scripts/python.exe"',
                '"$VIRTUAL_ENV/bin/python"',
                '"$VIRTUAL_ENV/Scripts/python.exe"',
            )
            sh_pos = [sh_text.index(tok) for tok in sh_tokens]
            self.assertEqual(sh_pos, sorted(sh_pos), f"{skill}/scripts/py.sh venv order mismatch")

            cmd_text = (repo_root / skill / "scripts" / "py.cmd").read_text(encoding="utf-8")
            self.assertIn(r"%CD%\venv\Scripts\python.exe", cmd_text)
            self.assertLess(cmd_text.index(r"%CD%\.venv\Scripts\python.exe"), cmd_text.index(r"%CD%\venv\Scripts\python.exe"))
            self.assertLess(cmd_text.index(r"%CD%\venv\Scripts\python.exe"), cmd_text.index("%VIRTUAL_ENV%"))

        if os.name == "nt":
            import venv
            with tempfile.TemporaryDirectory() as td:
                root = Path(td).resolve()
                ws = root / "ws"
                ws.mkdir()
                ws_venv = ws / "venv"
                other_venv = root / "other_venv"
                venv.EnvBuilder(with_pip=False).create(ws_venv)
                venv.EnvBuilder(with_pip=False).create(other_venv)
                probe = ws / "which_py.py"
                probe.write_text("import sys; print(sys.executable)\n", encoding="utf-8")
                env = {k: v for k, v in os.environ.items() if k.upper() != "VIRTUAL_ENV"}
                env["VIRTUAL_ENV"] = str(other_venv)
                cmd_launcher = repo_root / "frontier-architect" / "scripts" / "py.cmd"
                proc = subprocess.run(
                    ["cmd.exe", "/c", str(cmd_launcher), str(probe)],
                    cwd=ws, env=env, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(Path(proc.stdout.strip()).resolve(), (ws_venv / "Scripts" / "python.exe").resolve())

    def test_load_and_atomic_save_json(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sub" / "data.json"
            self.assertEqual(load_json(p, {"default": 1}), {"default": 1})
            save_json(p, {"saved": True})
            self.assertEqual(load_json(p), {"saved": True})
            p.write_text("{bad json", encoding="utf-8")
            self.assertEqual(load_json(p, "fallback"), "fallback")

    def test_resolve_plan_path(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            (root / ".plans").mkdir()
            p = root / ".plans" / "my_cool_feature_plan.md"
            p.write_text("# Feature Plan\nTests: `pytest tests/`\n\n### Milestone 1: Go\n- [ ] Task", encoding="utf-8")
            self.assertEqual(resolve_plan_path(root, str(p)), p)
            self.assertEqual(resolve_plan_path(root, "my_cool_feature_plan"), p)
            self.assertEqual(resolve_plan_path(root, "cool_feature"), p)
            self.assertIsNone(resolve_plan_path(root, "nonexistent_slug"))
            self.assertEqual(resolve_plan_path(root, None), p)

    def test_bootstrap_and_record_advance(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "feature_plan.md"
            p.write_text(
                "# Feature\nTests: `pytest tests/`\n\n### Milestone 1: Init\n- [x] T1\n### Milestone 2: Finish\n- [ ] T2\n",
                encoding="utf-8",
            )
            _ws, ps = bootstrap_plan(root, p)
            self.assertEqual(ps["active_milestone_index"], 2)
            self.assertEqual(ps["status"], "in_progress")
            fdir = get_frontier_dir(root)
            ps = record_milestone_advance(fdir, ps, 2, "abc1234", "2026-11-08T00:00:00Z")
            self.assertEqual(ps["status"], "completed")
            self.assertEqual(ps["milestones"][1]["commit_sha"], "abc1234")
            ws_reloaded = load_json(fdir / "state.json")
            self.assertEqual(ws_reloaded["active_plan"]["status"], "completed")

    def test_calc_active_milestone_and_git_sha(self):
        ms = [{"index": 1, "is_complete": True}, {"index": 2, "is_complete": False}]
        self.assertEqual(_calc_active_milestone(ms), 2)
        self.assertEqual(_calc_active_milestone([{"index": 1, "is_complete": True}]), 1)
        self.assertEqual(_calc_active_milestone([]), 1)
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(get_git_sha(Path(td)), "")


class TestPlanEngineCLI(unittest.TestCase):
    """Unit tests for plan_engine.py CLI commands and subparser orchestration."""

    def setUp(self):
        session = patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": ""})
        session.start()  # else a retrospective is graded on the transcript of whoever runs the tests
        self.addCleanup(session.stop)
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.plan_path = self.root / ".TODO" / "sample_plan.md"
        self.plan_path.parent.mkdir(parents=True)
        self.plan_path.write_text(
            "# Sample Plan\n\nTests: `pytest tests/`\n\n### Milestone 1: Initial Slice\n- [ ] Task 1.1\n\n"
            "### Milestone 2: Second Slice\n- [ ] Task 2.1\n\n"
            "```bash\n.venv/bin/python -m unittest discover tests\n```\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.td.cleanup()

    def _init_unmocked(self) -> None:
        """init reads git status for its commit block, so the Popen mock starts after it."""
        with patch("subprocess.Popen", _REAL_POPEN):
            self._run_cli(["init", "sample_plan"])

    def _run_cli(self, args_list: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with patch("sys.stdout", buf):
            code = plan_engine.main(args_list, root=self.root)
        return code, buf.getvalue()

    def test_parse_tri_helper(self):
        self.assertEqual(plan_engine._parse_tri(None), {})
        self.assertEqual(plan_engine._parse_tri("5"), {"overall": 5})
        self.assertEqual(plan_engine._parse_tri("cdp=5, plan=4, bad=xyz"), {"cdp": 5, "plan": 4})
        self.assertEqual(plan_engine._parse_tri("plan_engine:5, diagnose:4"), {"plan_engine": 5, "diagnose": 4})
        self.assertEqual(
            plan_engine._parse_tri("9,9,9,9"),
            {
                "token_efficiency": 5,
                "hypothesis_accuracy": 5,
                "tool_reliability": 5,
                "architectural_defense": 5,
                "overall": 5,
            },
        )
        self.assertEqual(plan_engine._parse_tri("cdp=9, plan=0"), {"cdp": 5, "plan": 1})

    def test_cli_discover_and_init(self):
        code, out = self._run_cli(["discover"])
        self.assertEqual(code, 0)
        self.assertIn("sample_plan.md", out)

        code, out = self._run_cli(["init", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertIn("Initialized plan: Sample Plan", out)

        code, _ = self._run_cli(["init", "nonexistent_target_xyz"])
        self.assertEqual(code, 1)

    def test_cli_discover_empty(self):
        with tempfile.TemporaryDirectory() as td:
            buf = io.StringIO()
            with patch("sys.stdout", buf):
                code = plan_engine.main(["discover"], root=Path(td))
            self.assertEqual(code, 0)
            self.assertIn("No architectural plans found", buf.getvalue())

    def test_cli_unresolvable_plan_errors(self):
        for cmd in ["status", "next", "advance", "retrospective"]:
            code, _ = self._run_cli([cmd, "nonexistent_slug_999"])
            self.assertEqual(code, 1)

    def test_cli_status_and_next(self):
        self._run_cli(["init", "sample_plan"])
        code, out = self._run_cli(["status", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertIn("Milestone 1 of 2", out)

        code, out_json = self._run_cli(["status", "sample_plan", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out_json)["plan"]["slug"], "sample_plan")

        code, out = self._run_cli(["next", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertIn("Task 1.1", out)
        self.assertIn("python -m unittest discover tests", out)

        code, out_cont = self._run_cli(["continue", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertEqual(out, out_cont)

        code, out_json = self._run_cli(["next", "sample_plan", "--json"])
        self.assertEqual(code, 0)
        self.assertIn("verifiers", json.loads(out_json))

    def test_cli_advance_and_completion(self):
        self._run_cli(["init", "sample_plan"])
        code, out = self._run_cli(["advance", "sample_plan", "--commit", "feedbeef"])
        self.assertEqual(code, 0)
        self.assertIn("checked 1 tasks", out)
        self.assertIn("Suggested Commit: (printed last: the message, its files and the commit line)", out)
        tail = out[out.rfind("[plan_engine] Suggested Commit ("):]
        self.assertIn("\nfeat(sample): [M1/2] initial Slice\n", tail)
        self.assertIn("\nPlan-Milestone: sample_plan#1\n", tail)
        self.assertIn("No commit id", tail)  # the temp dir is not a git repository
        for gone in ("PASTE VERBATIM", "<<'EOF'", "git commit -F", "\nPlan: ", "<exact command run>"):
            self.assertNotIn(gone, out)
        self.assertGreater(out.rfind("[plan_engine] Suggested Commit ("), out.rfind("=" * 72))

        code, out = self._run_cli(["advance", "sample_plan", "--milestone", "2"])
        self.assertEqual(code, 0)
        self.assertIn("All milestones COMPLETED", out)

        code, out = self._run_cli(["next", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertIn("All milestones in 'Sample Plan' are completed", out)

        code, out_json = self._run_cli(["next", "sample_plan", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out_json)["status"], "completed")

    @patch("subprocess.run")
    def test_cli_advance_git_aware_commit_hint(self, mock_subproc):
        self._run_cli(["init", "sample_plan"])

        # Case 1: Clean tree or only ledger files modified -> commit hint suppressed
        mock_subproc.return_value = MagicMock(
            returncode=0, stdout=" M .TODO/sample_plan.md\n?? .frontier/state.json\n", stderr=""
        )
        code, out = self._run_cli(["advance", "sample_plan", "--milestone", "1"])
        self.assertEqual(code, 0)
        self.assertIn("Suggested Commit: (None - Milestone was verification/audit only", out)
        self.assertIn("skip git commit", out)

        # Case 2: Application code files modified -> commit hint generated
        mock_subproc.return_value = MagicMock(
            returncode=0, stdout=" M src/services/auth.py\n", stderr=""
        )
        code, out = self._run_cli(["advance", "sample_plan", "--milestone", "2"])
        self.assertEqual(code, 0)
        self.assertIn("line only on yes):\nfeat(sample): [M2/2] second Slice\n", out)
        self.assertNotIn("<<'EOF'", out)

    def test_cli_retrospective_and_lookup(self):
        self._run_cli(["init", "sample_plan"])
        code, out = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--tri", "cdp=5,plan=4",
            "--hypotheses", "2", "--learn", "Use zero-dependency parsers",
            "--escalate", "Uncaught DOM overflow",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Token Grade: A", out)

        code, out = self._run_cli(["lookup", "sample"])
        self.assertEqual(code, 0)
        self.assertIn("[PLAN]", out)

        code, out = self._run_cli(["lookup", "zero-dependency"])
        self.assertEqual(code, 0)
        self.assertIn("[RETRO]", out)

        code, out = self._run_cli(["lookup", "unmatched_term_xyz"])
        self.assertEqual(code, 0)
        self.assertIn("No historical decisions", out)

    @staticmethod
    def _make_popen_mock(returncode: int, stdout_text: str) -> MagicMock:
        proc = MagicMock()
        proc.stdout = io.StringIO(stdout_text)
        proc.wait.return_value = returncode
        return proc

    @patch("subprocess.Popen")
    def test_cli_verify(self, mock_popen):
        self._init_unmocked()
        mock_popen.return_value = self._make_popen_mock(0, "Ran 8 tests in 0.05s\n\nOK\n")

        code, out = self._run_cli(["verify", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Running verifier: \S*python\S* -m unittest")  # bare python resolves to the running interpreter without a venv

        ws = load_json(get_frontier_dir(self.root) / "state.json")
        self.assertEqual(ws["verification_baseline"]["passed_tests"], 8)
        self.assertEqual(ws["verification_baseline"]["failed_tests"], 0)

        # Test failure parsing
        mock_popen.return_value = self._make_popen_mock(1, "FAILED (failures=2, errors=1)\n")
        code, _ = self._run_cli(["verify", "sample_plan"])
        self.assertEqual(code, 1)
        ws = load_json(get_frontier_dir(self.root) / "state.json")
        self.assertEqual(ws["verification_baseline"]["failed_tests"], 3)

        # Test --cmd alias and baseline fallback on a plan without explicit verifiers
        no_ver_plan = self.root / ".TODO" / "no_ver_plan.md"
        no_ver_plan.write_text("# Bare Plan\n### Milestone 1: Do\n- [ ] Task\n", encoding="utf-8")
        mock_popen.return_value = self._make_popen_mock(0, "Ran 3 tests\n\nOK\n")
        code, out = self._run_cli(["verify", "no_ver_plan", "--cmd", "pytest tests/custom.py"])
        self.assertEqual(code, 0)
        self.assertIn("Running verifier: pytest tests/custom.py", out)
        # Subsequent verify without --cmd should reuse stored baseline command
        mock_popen.return_value = self._make_popen_mock(0, "Ran 3 tests\n\nOK\n")
        code, out = self._run_cli(["verify", "no_ver_plan"])
        self.assertEqual(code, 0)
        self.assertIn("Running verifier: pytest tests/custom.py", out)

    @patch("subprocess.Popen")
    def test_cli_verify_pytest_counts_and_windows_norm(self, mock_popen):
        self._init_unmocked()
        mock_popen.return_value = self._make_popen_mock(
            1, "=== 12 passed, 2 failed, 1 error in 0.42s ===\n"
        )
        code, _ = self._run_cli(["verify", "sample_plan", "--command", ".venv/Scripts/python.exe -m pytest tests/unit"])
        self.assertEqual(code, 1)
        ws = load_json(get_frontier_dir(self.root) / "state.json")
        self.assertEqual(ws["verification_baseline"]["passed_tests"], 12)
        self.assertEqual(ws["verification_baseline"]["failed_tests"], 3)
        called_cmd = mock_popen.call_args[0][0]
        if os.name == "nt":
            self.assertTrue(called_cmd.startswith(r".venv\Scripts\python.exe -m pytest tests/unit"))

    @patch("subprocess.Popen")
    def test_cli_verify_resolves_bare_python_and_leading_env(self, mock_popen):
        self._init_unmocked()
        venv_py = self.root / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        venv_py.parent.mkdir(parents=True, exist_ok=True)
        venv_py.write_text("", encoding="utf-8")
        mock_popen.return_value = self._make_popen_mock(0, "Ran 2 tests\n\nOK\n")

        code, _ = self._run_cli(["verify", "sample_plan", "--command", "MPLBACKEND=Agg python -m unittest tests/t.py"])
        self.assertEqual(code, 0)
        called_cmd = mock_popen.call_args[0][0]
        called_env = mock_popen.call_args[1]["env"]
        expected_prefix = r".venv\Scripts\python.exe" if os.name == "nt" else ".venv/bin/python"
        self.assertTrue(called_cmd.startswith(f"{expected_prefix} -m unittest tests/t.py"))
        self.assertEqual(called_env["MPLBACKEND"], "Agg")
        self.assertEqual(called_env["PYTHONUNBUFFERED"], "1")

    def test_cross_platform_path_handling(self):
        rel_posix = self.plan_path.relative_to(self.root).as_posix()
        self.assertNotIn("\\", rel_posix)
        self.assertTrue(rel_posix.startswith(".TODO/"))

    def test_master_plan_step_zero_and_child_plan_linking(self):
        master_path = self.root / ".TODO" / "master_roadmap.md"
        master_path.write_text(
            "# Master Roadmap\n\n"
            "Tests: `pytest tests/`\n\n## Step 0: Tooling *(Completed)*\n"
            "- **Goal**: Build mapper\n\n"
            "Tests: `pytest tests/`\n\n## Step 1: Core Engine\n"
            "- [ ] Unify pipeline\n"
            "- **Child Plan**: `.TODO/sample_plan.md`\n",
            encoding="utf-8",
        )
        parsed = parse_plan_markdown(master_path.read_text(encoding="utf-8"))
        self.assertEqual([m["index"] for m in parsed["milestones"]], [0, 1])
        self.assertTrue(parsed["milestones"][0]["is_complete"])
        self.assertEqual(parsed["milestones"][1]["child_plan"], ".TODO/sample_plan.md")

        code, out = self._run_cli(["init", "master_roadmap"])
        self.assertEqual(code, 0)
        self.assertIn("Active Milestone: 1/2", out)

        code, pre_next_out = self._run_cli(["next", "master_roadmap"])
        self.assertEqual(code, 0)
        self.assertIn("Declared Child Plan: .TODO/sample_plan.md", pre_next_out)
        self.assertIn("MASTER STEP PRE-PLAN GATE (Step 1)", pre_next_out)

        code, out = self._run_cli(["init", "sample_plan", "--parent", "master_roadmap", "--milestone", "1"])
        self.assertEqual(code, 0)
        self.assertIn("Parent Master Plan: master_roadmap (Step/Milestone 1)", out)

        code, status_out = self._run_cli(["status", "master_roadmap"])
        self.assertEqual(code, 0)
        self.assertIn("Child Plan: sample_plan [in_progress", status_out)

        code, next_out = self._run_cli(["next", "master_roadmap"])
        self.assertEqual(code, 0)
        self.assertIn("Linked Child Plan: sample_plan", next_out)

        # Complete all milestones in child plan and verify auto parent sync
        self._run_cli(["advance", "sample_plan", "--milestone", "1"])
        code, adv_out = self._run_cli(["advance", "sample_plan", "--milestone", "2"])
        self.assertEqual(code, 0)
        self.assertIn("Master Sync (Auto): Parent 'master_roadmap' Milestone 1 completed -> Master Roadmap is 100% COMPLETE!", adv_out)

        parent_state = load_json(get_frontier_dir(self.root) / "plans" / "master_roadmap" / "state.json")
        self.assertEqual(parent_state["child_plans"]["1"]["status"], "completed")
        self.assertEqual(parent_state["milestones"][0]["status"], "completed")

    @patch("plan_sessions.current_session", return_value=("", ""))  # never infer retries from the live agent session
    def test_retrospective_after_advance_logs_completed_milestone_and_4d_tri(self, _session):
        self._run_cli(["init", "sample_plan"])
        code, _ = self._run_cli(["advance", "sample_plan", "--commit", "abc1234"])
        self.assertEqual(code, 0)

        code, out = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--tri", "5,4,5,4",
            "--hypotheses", "1", "--learn", "Log completed milestone after advance",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Logged retrospective for Milestone 1:", out)

        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual(retros[-1]["milestone_index"], 1)
        self.assertEqual(
            retros[-1]["tool_reliability_scores"],
            {
                "token_efficiency": 5,
                "hypothesis_accuracy": 4,
                "tool_reliability": 5,
                "architectural_defense": 4,
                "overall": 4.5,
            },
        )

        code, next_out = self._run_cli(["next", "sample_plan"])
        self.assertEqual(code, 0)
        self.assertIn("Prior Milestone /learn Guards", next_out)
        self.assertIn("Log completed milestone after advance", next_out)

    def test_commit_suggestion_strips_status_tags_and_master_preplan_gate(self):
        master_path = self.root / ".TODO" / "world_master_roadmap.md"
        master_path.write_text(
            "# World Master Roadmap\n\n"
            "Tests: `pytest tests/`\n\n## Step 1: Core *(Active Execution Target)*\n"
            "- [ ] Build core\n",
            encoding="utf-8",
        )
        self._run_cli(["init", "world_master_roadmap"])
        code, next_out = self._run_cli(["next", "world_master_roadmap"])
        self.assertEqual(code, 0)
        self.assertIn("MASTER STEP PRE-PLAN GATE (Step 1)", next_out)

        code, adv_out = self._run_cli(["advance", "world_master_roadmap", "--commit", "deadbeef"])
        self.assertEqual(code, 0)
        self.assertNotIn("active execution target", adv_out.lower())

    def test_commit_suggestion_strips_em_dash_execution_tags_only(self):
        plan_path = self.root / ".TODO" / "em_dash_plan.md"
        plan_path.write_text(
            "# Em Dash Plan\n\n"
            "Tests: `pytest tests/`\n\n### Milestone 1: Core — FTS5 Index — *Active Execution Target*\n"
            "- [ ] Task 1\n\n"
            "### Milestone 2: Dashboard API — *Deferred to Next Turn / Milestone*\n"
            "- [ ] Task 2\n",
            encoding="utf-8",
        )
        self._run_cli(["init", "em_dash_plan"])
        code, adv1 = self._run_cli(["advance", "em_dash_plan", "--milestone", "1", "--commit", "abc1111"])
        self.assertEqual(code, 0)
        self.assertIn("em_dash_plan.md", adv1)
        self.assertIn("core fts5 index", adv1.lower())
        self.assertNotIn("active execution target", adv1.lower())

        code, adv2 = self._run_cli(["advance", "em_dash_plan", "--milestone", "2", "--commit", "abc2222"])
        self.assertEqual(code, 0)
        self.assertIn("dashboard api", adv2.lower())
        self.assertNotIn("deferred to next turn", adv2.lower())
        patched_md = plan_path.read_text(encoding="utf-8")
        self.assertNotIn("Active Execution Target", patched_md)
        self.assertNotIn("Deferred to Next Turn", patched_md)
        ps = load_json(get_frontier_dir(self.root) / "plans" / "em_dash_plan" / "state.json")
        self.assertEqual([m["title"] for m in ps["milestones"]], ["Core — FTS5 Index", "Dashboard API"])

    def test_retrospective_retries_caps_inflated_grade(self):
        self._run_cli(["init", "sample_plan"])
        code, out = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--retries", "5", "--tri", "5",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Token Grade: C", out)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual(retros[-1]["token_efficiency_grade"], "C")
        self.assertEqual(retros[-1]["retries"], 5)

    def test_retrospective_steps_rubric_guard(self):
        self._run_cli(["init", "sample_plan"])
        code_b, out_b = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--steps", "65", "--tri", "4,5,5,5",
        ])
        self.assertEqual(code_b, 0)
        self.assertIn("Token Grade: B", out_b)

        code_b2, out_b2 = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--steps", "120", "--retries", "0", "--tri", "4,5,5,5",
        ])
        self.assertEqual(code_b2, 0)
        self.assertIn("Token Grade: B", out_b2)

        code_c1, out_c1 = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--steps", "120", "--retries", "2", "--tri", "3,4,5,5",
        ])
        self.assertEqual(code_c1, 0)
        self.assertIn("Token Grade: C", out_c1)

        code_c2, out_c2 = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--steps", "145", "--retries", "0", "--tri", "3,4,5,5",
        ])
        self.assertEqual(code_c2, 0)
        self.assertIn("Token Grade: C", out_c2)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual(retros[-1]["token_efficiency_grade"], "C")
        self.assertEqual(retros[-1]["steps"], 145)
        self.assertEqual(
            [pt._cap_grade_by_rubric("A", r, s) for s, r in ((65, None), (120, 0), (120, 2), (145, 0))],
            ["B", "B", "C", "C"],
        )
        for s in (None, 10, 60, 61, 100, 101, 140, 141):
            for r in (None, 0, 1, 2, 3, 4):
                self.assertEqual(pt._cap_grade_by_rubric("A", r, s), _grade_cap(s, r))

    def test_retrospective_cid_auto_populates_steps_retries_and_caps_grade(self):
        self._run_cli(["init", "sample_plan"])
        brain = self.root / "brain"
        log_dir = brain / "cid-auto-1" / ".system_generated" / "logs"
        log_dir.mkdir(parents=True)
        rows = [{"type": "GENERIC", "content": "Command exited with code 1\n"} for _ in range(2)] + [
            {"type": "GENERIC", "content": "ok"} for _ in range(62)
        ]
        (log_dir / "transcript.jsonl").write_bytes(("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8"))

        code, out = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--tri", "5,5,5,5",
            "--cid", "cid-auto-1", "--brain-dir", str(brain),
        ])
        self.assertEqual(code, 0)
        self.assertIn("Token Grade: B", out)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual(retros[-1]["cid"], "cid-auto-1")
        self.assertEqual(retros[-1]["steps"], 64)
        self.assertEqual(retros[-1]["retries"], 2)
        self.assertEqual(retros[-1]["token_efficiency_grade"], "B")

    def test_init_scope_recommendation_and_child_guard(self):
        big_plan = self.root / ".TODO" / "big_feature_unification.md"
        big_plan.write_text(
            "# Big Unification\n\n"
            "Tests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **api/a.py**: add\n\n"
            "## Milestone 2: B\n- [ ] **ui/b.js**: add\n\n"
            "## Milestone 3: C\n- [ ] **core/c.py**: add\n\n"
            "## Milestone 4: D\n- [ ] **tests/test_d.py**: add\n",
            encoding="utf-8",
        )
        code, out = self._run_cli(["init", ".TODO/big_feature_unification.md"])
        self.assertEqual(code, 0)
        self.assertIn("SCOPE RECOMMENDATION (MASTER PLAN)", out)

        master = self.root / ".TODO" / "master_roadmap.md"
        master.write_text("# Master Roadmap\n\nTests: `pytest tests/`\n\n## Step 1: First\n- [ ] Go\n", encoding="utf-8")
        self._run_cli(["init", ".TODO/master_roadmap.md"])
        code_child, out_child = self._run_cli(["init", ".TODO/big_feature_unification.md", "--parent", "master_roadmap", "--milestone", "1"])
        self.assertEqual(code_child, 0)
        self.assertNotIn("SCOPE RECOMMENDATION (MASTER PLAN)", out_child)

    def test_slice_tools_auto_pickup_and_retro_reminder(self):
        ui_plan = self.root / ".TODO" / "ui_slice.md"
        ui_plan.write_text(
            "# UI Slice\n\n"
            "Tests: `pytest tests/`\n\n## Milestone 1: Dashboard Panel\n- [ ] **dashboard/static/js/app.js**: Wire modal UI\n\n"
            "## Milestone 2: Backend Router\n- [ ] **dashboard/routers/rec.py**: Add service\n",
            encoding="utf-8",
        )
        self._run_cli(["init", "ui_slice"])
        code_next, out_next = self._run_cli(["next", "ui_slice"])
        self.assertEqual(code_next, 0)
        self.assertIn("Auto-Selected Slice Tools", out_next)
        self.assertIn("diagnose.py surface", out_next)

        self._run_cli(["advance", "ui_slice", "--milestone", "1"])
        code_adv2, out_adv2 = self._run_cli(["advance", "ui_slice", "--milestone", "2"])
        self.assertEqual(code_adv2, 0)
        self.assertIn("RETROSPECTIVE REMINDER: Milestone 1", out_adv2)
        self.assertIn("Introspectives (User Choice):", out_adv2)

    def test_retrospective_skill_learn_and_tool_gap(self):
        self._run_cli(["init", "sample_plan"])
        code, out = self._run_cli([
            "retrospective", "sample_plan", "--grade", "A", "--tri", "5,5,5,5",
            "--learn", "Keep handlers <=25L", "--skill-learn", "Auto-detect >=4 milestones",
            "--tool-gap", "scan --path lacked nargs=+",
        ])
        self.assertEqual(code, 0)
        self.assertIn("/learn candidate (skill): Auto-detect >=4 milestones", out)
        self.assertIn("Tool gap: scan --path lacked nargs=+", out)

    def test_init_scope_recommendation_three_subsystems_ten_tasks(self):
        plan = self.root / ".TODO" / "cross_layer.md"
        plan.write_text(
            "# Cross Layer\n\n"
            "Tests: `pytest tests/`\n\n## Milestone 1: API\n"
            "- [ ] **api/a.py**: t1\n- [ ] **api/b.py**: t2\n- [ ] **api/c.py**: t3\n- [ ] **api/d.py**: t4\n\n"
            "## Milestone 2: UI\n"
            "- [ ] **ui/x.js**: t5\n- [ ] **ui/y.js**: t6\n- [ ] **ui/z.js**: t7\n\n"
            "## Milestone 3: Core\n"
            "- [ ] **core/m.py**: t8\n- [ ] **core/n.py**: t9\n- [ ] **core/o.py**: t10\n",
            encoding="utf-8",
        )
        code, out = self._run_cli(["init", ".TODO/cross_layer.md"])
        self.assertEqual(code, 0)
        self.assertIn("SCOPE RECOMMENDATION (MASTER PLAN)", out)

    def test_slice_tools_matches_punctuated_ui_and_probe_audit_scan(self):
        p = self.root / ".TODO" / "all_tools.md"
        p.write_text(
            "# All Tools\n\n"
            "Tests: `pytest tests/`\n\n## Milestone 1: Mixed\n"
            "- [ ] Fix UI: camera probe bug in router.py\n",
            encoding="utf-8",
        )
        self._run_cli(["init", "all_tools"])
        code, out = self._run_cli(["next", "all_tools"])
        self.assertEqual(code, 0)
        self.assertIn("diagnose.py surface", out)
        self.assertIn("diagnose.py audit", out)
        self.assertIn("diagnose.py probe list", out)
        self.assertIn("diagnose.py scan --path .", out)

    def test_retrospective_went_well_upsert_short_cid_and_auto_scaffold(self):
        self._run_cli(["init", "sample_plan"])
        brain = self.root / "brain"
        log_dir = brain / "conv-abcd1234-full" / ".system_generated" / "logs"
        log_dir.mkdir(parents=True)
        rows = [{"type": "GENERIC", "content": "Command exited with code 1\n"}] + [
            {"type": "GENERIC", "content": "ok"} for _ in range(69)
        ]
        (log_dir / "transcript.jsonl").write_bytes(("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8"))

        code, out = self._run_cli([
            "retrospective", "sample_plan", "--milestone", "1", "--grade", "A",
            "--cid", "conv-abcd1234", "--brain-dir", str(brain),
            "--went-well", "Strict TDD slicing", "--skill-learn", "none",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Token Grade: B", out)
        self.assertIn("Went well: Strict TDD slicing", out)
        self.assertIn("Learning scaffold: .frontier/plans/sample_plan/LEARNING_SCAFFOLD.md", out)

        # Re-running same milestone & canonical/prefix CID updates in-place instead of duplicating
        code2, _ = self._run_cli([
            "retrospective", "sample_plan", "--milestone", "1", "--grade", "A",
            "--cid", "conv-abcd1234-full", "--brain-dir", str(brain),
            "--went-well", "Updated note", "--skill-learn", "N/A",
        ])
        self.assertEqual(code2, 0)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual(len(retros), 1)
        self.assertEqual(retros[0]["cid"], "conv-abcd1234-full")
        self.assertEqual(retros[0]["went_well"], ["Updated note"])
        self.assertEqual(retros[0]["skill_learn_candidates"], [])
        scaffold_text = (get_frontier_dir(self.root) / "plans" / "sample_plan" / "LEARNING_SCAFFOLD.md").read_text(encoding="utf-8")
        self.assertIn("## What Went Well", scaffold_text)
        self.assertIn("Updated note", scaffold_text)

    def test_advance_prompts_slug_and_final_writes_scaffold(self):
        self._run_cli(["init", "sample_plan"])
        code1, out1 = self._run_cli(["advance", "sample_plan", "--milestone", "1"])
        self.assertEqual(code1, 0)
        self.assertIn("/frontier-architect continue sample_plan", out1)

        code2, out2 = self._run_cli(["advance", "sample_plan", "--milestone", "2"])
        self.assertEqual(code2, 0)
        self.assertIn("Learning Scaffold: .frontier/plans/sample_plan/LEARNING_SCAFFOLD.md", out2)
        self.assertTrue((get_frontier_dir(self.root) / "plans" / "sample_plan" / "LEARNING_SCAFFOLD.md").is_file())

    def test_no_sync_parent_next_gate_portability_status_tag_and_pytest_venv(self):
        # 1. Status tag (**ACTIVE EXECUTION TARGET**) stripped in commit suggestion & ledger
        tagged = self.root / ".TODO" / "tagged.md"
        tagged.write_text("# Tagged\nTests: `pytest tests/`\n\n## Step 1: Core (**ACTIVE EXECUTION TARGET**)\n- [ ] Build core\n", encoding="utf-8")
        self._run_cli(["init", ".TODO/tagged.md"])
        c_tag, out_tag = self._run_cli(["advance", "tagged", "--commit", "cafe1234"])
        self.assertEqual(c_tag, 0)
        self.assertNotIn("active execution target", out_tag.lower())
        self.assertIn("feat(tagged): [M1/1] core", out_tag)

        # 2. Portability warning on machine-local paths in init
        local_plan = self.root / ".TODO" / "local_paths.md"
        local_plan.write_text("# Local\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] Check file:///C:/Users/demo/x.py\n", encoding="utf-8")
        c_init, out_init = self._run_cli(["init", ".TODO/local_paths.md"])
        self.assertEqual(c_init, 0)
        self.assertIn("PORTABILITY WARNING", out_init)

        # 3. Bare pytest normalizes to venv python -m pytest
        from plan_verify import _normalize_verify_cmd
        venv_rel = ".venv\\Scripts\\python.exe" if os.name == "nt" else ".venv/bin/python"
        venv_py = self.root / venv_rel.replace("\\", "/")
        venv_py.parent.mkdir(parents=True, exist_ok=True)
        venv_py.write_text("", encoding="utf-8")
        self.assertEqual(_normalize_verify_cmd("pytest tests/ -q", self.root), f"{venv_rel} -m pytest tests/ -q")

        # 4. --no-sync-parent keeps parent milestone active and triggers cmd_next Master Step Sync Gate
        master_p = self.root / ".TODO" / "master_nosync.md"
        master_p.write_text("# Master\nTests: `pytest tests/`\n\n## Step 1: Sub\n- [ ] Complete sub\n## Step 2: Finish\n- [ ] Done\n", encoding="utf-8")
        child_p = self.root / ".TODO" / "child_nosync.md"
        child_p.write_text("# Child\nTests: `pytest tests/`\n\n## Milestone 1: Work\n- [ ] Do work\n", encoding="utf-8")
        self._run_cli(["init", ".TODO/master_nosync.md"])
        self._run_cli(["init", ".TODO/child_nosync.md", "--parent", "master_nosync", "--milestone", "1"])
        c_adv, out_adv = self._run_cli(["advance", "child_nosync", "--milestone", "1", "--no-sync-parent"])
        self.assertEqual(c_adv, 0)
        self.assertIn("Master Sync: Run 'plan_engine.py advance master_nosync --milestone 1'", out_adv)
        c_next, out_next = self._run_cli(["next", "master_nosync"])
        self.assertEqual(c_next, 0)
        self.assertIn("MASTER STEP SYNC GATE", out_next)

        # 5. Child retrospective refreshes parent rollup + scaffold
        c_ret, _ = self._run_cli(["retrospective", "child_nosync", "--milestone", "1", "--steps", "18", "--retries", "0", "--learn", "Child lesson"])
        self.assertEqual(c_ret, 0)
        master_retros = load_json(get_frontier_dir(self.root) / "plans" / "master_nosync" / "retrospectives.json")
        self.assertEqual(master_retros[0]["steps"], 18)
        self.assertEqual(master_retros[0]["learn_candidates"], ["Child lesson"])

        # 6. _normalize_verify_cmd resolves missing workspace skills/ paths to sibling skills dir & --grade PASS is rubric-capped
        norm_diag = _normalize_verify_cmd("python skills/system-diagnostics/scripts/diagnose.py tests", self.root)
        self.assertIn("system-diagnostics", norm_diag)
        self.assertNotIn(" skills/system-diagnostics/", norm_diag)
        pass_plan = self.root / ".TODO" / "pass_grade.md"
        pass_plan.write_text("# Pass\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] Do\n", encoding="utf-8")
        self._run_cli(["init", ".TODO/pass_grade.md"])
        self._run_cli(["advance", "pass_grade", "--milestone", "1"])
        c_p, _ = self._run_cli(["retrospective", "pass_grade", "--milestone", "1", "--grade", "PASS", "--steps", "120", "--retries", "3"])
        self.assertEqual(c_p, 0)
        p_retros = load_json(get_frontier_dir(self.root) / "plans" / "pass_grade" / "retrospectives.json")
        self.assertEqual(p_retros[0]["token_efficiency_grade"], "C")

    def test_cli_path_alias_and_cid_overrides_guessed_steps(self):
        code_st, out_st = self._run_cli(["--path", str(self.root), "discover"])
        self.assertEqual(code_st, 0)
        self.assertIn("sample_plan.md", out_st)

        self._run_cli(["init", "sample_plan"])
        brain = self.root / "brain_cid_override"
        log_dir = brain / "cid-real-120" / ".system_generated" / "logs"
        log_dir.mkdir(parents=True)
        rows = [{"type": "GENERIC", "content": "ok"} for _ in range(120)]
        (log_dir / "transcript.jsonl").write_bytes(("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8"))
        code_r, _ = self._run_cli([
            "retrospective", "sample_plan", "--milestone", "1", "--grade", "A",
            "--steps", "12", "--retries", "0", "--cid", "cid-real-120", "--brain-dir", str(brain),
        ])
        self.assertEqual(code_r, 0)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual((retros[0]["steps"], retros[0]["retries"]), (12, 0))
        code_r2, _ = self._run_cli([
            "retrospective", "sample_plan", "--milestone", "1", "--grade", "A",
            "--cid", "cid-real-120", "--brain-dir", str(brain),
        ])
        self.assertEqual(code_r2, 0)
        retros = load_json(get_frontier_dir(self.root) / "plans" / "sample_plan" / "retrospectives.json")
        self.assertEqual((retros[-1]["steps"], retros[-1]["token_efficiency_grade"]), (120, "B"))


if __name__ == "__main__":
    unittest.main()
