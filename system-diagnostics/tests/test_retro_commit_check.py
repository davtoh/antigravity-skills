"""Tests for retro_commit_check: commits from audited sessions whose messages or records are wrong."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import retro_commit_check as rc  # noqa: E402
import transcript_list as tl  # noqa: E402
from _claude_fixtures import rec, session, text, use  # noqa: E402
from test_transcript_router import _Base  # noqa: E402

REPO = HERE.parents[1]
PARSER = REPO / "frontier-architect" / "scripts" / "plan_parser.py"
SID = "aaaaaaaa-1111-2222-3333-444444444444"
SID_B = "bbbbbbbb-1111-2222-3333-444444444444"
OPEN_PLAN = "# P\n\n## Milestone 1: One\n\n- [ ] **a.py**: do it\n"
EMPTY_LEDGER = json.dumps({"schema": 1, "slug": "x", "retrospectives": {}, "learn": {"project": [], "skill": []}})

# Exact messages of two real commits (file lists shortened to the files each test creates).
MSG_9AE2708 = """feat(TODO): [obs_hud_capture_hardening_backlog] update _global, obs_hud_capture_followups_backlog

- .TODO/learning_proposal_ledger_overwrite.md (D)
- .TODO/ledger/obs_hud_capture_hardening_backlog.json (??)
- .TODO/obs_hud_capture_hardening_backlog.md (??)

Plan: .TODO/learning_proposal_ledger_overwrite.md
Milestone Status: see plan_engine.py status
Verification: python -m unittest (218 OK)
"""
MSG_8EF2D1D = """feat(TODO): [plan_layout_and_marking_plan] register plan layout and marking plan

- .TODO/ledger/plan_layout_and_marking_plan.json (??)
- .TODO/plan_layout_and_marking_plan.md (??)

Plan: plan_layout_and_marking_plan
Milestone Status: see plan_engine.py status
Plan-Milestone: plan_layout_and_marking_plan#1
"""


class _Repo:
    """Throwaway git repository with fixed identity and author dates."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q")

    def git(self, *args: str, when: str = "2026-11-20T10:05:00+00:00") -> str:
        env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        cfg = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        return subprocess.run(["git", *cfg, *args], cwd=self.root, env=env, check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def commit(self, message: str, files: dict[str, str | None], when: str = "2026-11-20T10:05:00+00:00") -> str:
        for rel, content in files.items():
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink() if content is None else path.write_text(content, encoding="utf-8")
        self.git("add", "-A", when=when)
        self.git("commit", "-q", "-m", message, when=when)
        return self.git("rev-parse", "--short", "HEAD").strip()


class _RulesBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = _Repo(Path(tmp.name).resolve() / "repo")

    def _rules(self, message: str, files: dict[str, str | None]) -> list[str]:
        sha = self.repo.commit(message, files)
        return sorted(f["rule"] for f in rc.check_commit(self.repo.root, sha, message))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestRules(_RulesBase):
    def test_9ae2708_deleted_proposal_named_as_plan(self) -> None:
        self.repo.commit("chore: base", {".TODO/learning_proposal_ledger_overwrite.md": "# L\n"})
        rules = self._rules(MSG_9AE2708, {
            ".TODO/learning_proposal_ledger_overwrite.md": None,
            ".TODO/ledger/obs_hud_capture_hardening_backlog.json": EMPTY_LEDGER,
            ".TODO/obs_hud_capture_hardening_backlog.md": OPEN_PLAN})
        self.assertEqual(rules, ["file-list-body", "ledger-redundant", "plan-missing", "todo-deleted"])

    @unittest.skipUnless(PARSER.is_file(), "frontier-architect not installed next to this skill")
    def test_8ef2d1d_registration_claims_a_milestone(self) -> None:
        rules = self._rules(MSG_8EF2D1D, {
            ".TODO/ledger/plan_layout_and_marking_plan.json": EMPTY_LEDGER, ".TODO/plan_layout_and_marking_plan.md": OPEN_PLAN})
        self.assertEqual(rules, ["file-list-body", "ledger-redundant", "milestone-unfinished"])

    def test_finished_milestone_with_useful_ledger_is_clean(self) -> None:
        ledger = json.dumps({"schema": 2, "slug": "p", "retrospectives": {"p#1": {"went_well": ["x"]}}})
        message = "feat(p): [M1/1] one\n\nWhy it matters\n\n- a.py: explains the reason\n\nPlan-Milestone: p#1"
        self.assertEqual(self._rules(message, {".TODO/p.md": OPEN_PLAN.replace("[ ]", "[x]"), ".TODO/ledger/p.json": ledger, "a.py": "1\n"}), [])

    def test_archived_proposal_is_not_a_deletion(self) -> None:
        self.repo.commit("chore: base", {".TODO/learning_proposal.md": "# L\ntext\n"})
        self.assertEqual(self._rules("docs: archive", {".TODO/learning_proposal.md": None, ".TODO/archive/learning_proposal.md": "# L\nrewritten\n"}), [])

    def test_plan_path_with_milestone_anchor_is_found(self) -> None:
        self.assertEqual(self._rules("feat: x\n\nPlan: .TODO/p.md#milestone-5", {".TODO/p.md": OPEN_PLAN}), [])

    def test_parent_link_alone_is_a_useful_ledger(self) -> None:
        self.assertEqual(self._rules("docs: x", {".TODO/ledger/s.json": json.dumps({"parent": {"slug": "m"}, "retrospectives": {}})}), [])

    def test_file_names_as_subject_are_flagged(self) -> None:
        files = {"a_module.py": "1\n", "b_module.py": "1\n", "c_module.py": "1\n"}
        self.assertEqual(self._rules("feat(x): update a_module, b_module and 1 more", files), ["file-list-subject"])
        self.assertEqual(self._rules("fix(x): [a_module] stop the retry loop", {"a_module.py": "2\n"}), [])
        self.assertEqual(self._rules("fix(x): update a_module and make b_module faster", {"a_module.py": "3\n", "b_module.py": "3\n"}), ["file-list-subject"])

    def test_file_list_subject_and_deleted_proposal_in_temp_repo(self) -> None:
        self.repo.commit("chore: base", {".TODO/learning_proposal_ledger_overwrite.md": "# L\n"})
        msg = (
            "feat(TODO): [obs_hud_capture_hardening_backlog] update _global, obs_hud_capture_followups_backlog\n\n"
            "- .TODO/learning_proposal_ledger_overwrite.md (D)\n"
            "- .TODO/ledger/_global.json (M)\n"
            "- .TODO/ledger/obs_hud_capture_hardening_backlog.json (??)\n"
            "- .TODO/obs_hud_capture_followups_backlog.md (??)\n"
            "- .TODO/obs_hud_capture_hardening_backlog.md (??)\n\n"
            "Plan: .TODO/learning_proposal_ledger_overwrite.md\n"
            "Milestone Status: see plan_engine.py status\n"
            "Verification: python -m unittest (218 OK)\n"
        )
        rules = self._rules(msg, {
            ".TODO/learning_proposal_ledger_overwrite.md": None,
            ".TODO/ledger/_global.json": "{}\n",
            ".TODO/ledger/obs_hud_capture_hardening_backlog.json": EMPTY_LEDGER,
            ".TODO/obs_hud_capture_followups_backlog.md": "# Followups\n",
            ".TODO/obs_hud_capture_hardening_backlog.md": OPEN_PLAN,
        })
        self.assertEqual(set(rules), {"file-list-body", "file-list-subject", "ledger-redundant", "plan-missing", "todo-deleted"})

    def test_single_filename_in_subject_is_not_double_counted(self) -> None:
        self.assertEqual(self._rules("fix: handle flag in diagnose.py", {"system-diagnostics/scripts/diagnose.py": "1\n"}), [])
        self.assertEqual(self._rules("fix(dx): [diagnose] update diagnose.py parser", {"diagnose.py": "2\n"}), [])


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestVerificationAndTrailerRules(_RulesBase):
    def test_verification_line_needs_a_recorded_run(self) -> None:
        message = "feat: x\n\nVerification: sh py.sh diagnose.py ci --root . --fast (12 OK)"
        sha = self.repo.commit(message, {"a.py": "1\n"})
        rules = lambda ran: [f["rule"] for f in rc.check_commit(self.repo.root, sha, message, ran)]  # noqa: E731
        self.assertEqual(rules("ran: sh py.sh diagnose.py ci --root . --fast"), [])
        self.assertEqual(rules("ran: git status"), ["verification-unrecorded"])
        self.assertEqual(rules(None), [])
        not_run = "feat: y\n\nVerification: not run"
        sha = self.repo.commit(not_run, {"a.py": "2\n"})
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha, not_run, "ran: git status")], [])

    def test_failed_verification_trailer_is_flagged_with_or_without_log(self) -> None:
        message = "feat: x\n\nVerification: FAILED (exit 1): sh py.sh diagnose.py ci --root . --fast"
        sha = self.repo.commit(message, {"a.py": "3\n"})
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha, message, None)], ["verification-failed"])
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha, message, message)], ["verification-failed"])

    def test_windows_backslash_and_plan_engine_verify_satisfy_verification(self) -> None:
        msg_win = r"feat: x" + "\n\n" + r"Verification: skills\frontier-architect\scripts\py.cmd skills\system-diagnostics\scripts\diagnose.py tests"
        sha_win = self.repo.commit(msg_win, {"a.py": "4\n"})
        log_win = "ran: skills/frontier-architect/scripts/py.cmd skills/system-diagnostics/scripts/diagnose.py tests"
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha_win, msg_win, log_win)], [])

        msg_pe = "feat(demo): [M1/2] one\n\nPlan-Milestone: demo#1\nVerification: make check"
        sha_pe = self.repo.commit(msg_pe, {"a.py": "5\n"})
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha_pe, msg_pe, "ran: sh py.sh plan_engine.py verify demo")], [])
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha_pe, msg_pe, "ran: sh py.sh plan_engine.py verify other")], ["verification-unrecorded"])

    def test_conventional_prefix_collapsed_trailer_and_skills_path_norm(self) -> None:
        self.assertEqual(self._rules("eat(demo): mangled feat prefix", {"a.py": "1\n"}), ["conventional-prefix"])
        self.assertEqual(self._rules("ocs(demo): mangled docs prefix", {"a.py": "2\n"}), ["conventional-prefix"])
        self.assertEqual(self._rules("doc: singular docs prefix", {"a.py": "3\n"}), ["conventional-prefix"])
        self.assertEqual(self._rules("Initial commit without prefix", {"a.py": "4\n"}), [])

        collapsed = "feat(demo): one line trailers\n\nVerification: sh py.sh diagnose.py tests (exit 0) Plan-Milestone: demo#1"
        sha_c = self.repo.commit(collapsed, {"a.py": "5\n"})
        self.assertEqual(
            [f["rule"] for f in rc.check_commit(self.repo.root, sha_c, collapsed, "ran: sh py.sh diagnose.py tests")],
            ["collapsed-trailer"],
        )

        msg_skills = "feat(demo): norm\n\nVerification: sh skills/frontier-architect/scripts/py.sh skills/system-diagnostics/scripts/diagnose.py tests (exit 0)"
        sha_s = self.repo.commit(msg_skills, {"a.py": "6\n"})
        log_inner = "ran: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests"
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha_s, msg_skills, log_inner)], [])
        msg_inner = "feat(demo): norm\n\nVerification: sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests (exit 0)"
        sha_i = self.repo.commit(msg_inner, {"a.py": "7\n"})
        log_skills = "ran: sh skills/frontier-architect/scripts/py.sh skills/system-diagnostics/scripts/diagnose.py tests"
        self.assertEqual([f["rule"] for f in rc.check_commit(self.repo.root, sha_i, msg_inner, log_skills)], [])


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestSessionWiring(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.repo = _Repo(self.brain.parent / "repo")
        self.sha = self.repo.commit("feat: x\n\n- a.py (M)", {"a.py": "1\n"})

    def _session(self, sid: str, ts: str, cwd: Path | None = None) -> None:
        first = rec("user", text("go"), ts=ts)
        first["cwd"] = str(cwd or self.repo.root)
        session(self.claude, sid, [first, rec("assistant", use("t1", "Bash", command="ls"), ts=ts)])

    def _audit(self, *sids: str, **kw: object) -> tuple[int, str]:
        import argparse
        import contextlib
        import io
        ns = dict(brain_dir=str(self.brain), claude_dir=str(self.claude), cids=list(sids), latest=None, json=True, vendor="claude", workspace=None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tl.run_cli(argparse.Namespace(**{**ns, **kw}), self.brain, self.repo.root)
        return code, out.getvalue()

    def test_commit_after_last_step_is_reported_in_table_and_json(self) -> None:
        self._session(SID, "2026-11-20T10:00:00Z")
        row = json.loads(self._audit(SID)[1])[0]
        self.assertEqual((row["commit_check"]["checked"], row["commit_check"]["findings"][0]["sha"]), (1, self.sha))
        code, table = self._audit(SID, json=False)
        self.assertEqual(code, 0)
        self.assertIn(f"- COMMITS aaaaaaaa: 1 checked, 1 record problem(s)\n  - {self.sha} file-list-body", table)

    def test_commit_goes_to_the_session_active_closest_before_it(self) -> None:
        self._session(SID, "2026-11-20T09:50:00Z")
        self._session(SID_B, "2026-11-20T10:04:00Z")
        rows = json.loads(self._audit(SID, SID_B)[1])
        self.assertEqual(["commit_check" in r for r in rows], [False, True])

    def test_late_commit_belongs_to_the_session_that_advanced_its_milestone(self) -> None:
        message = "feat(p): [M2/3] two\n\nVerification: make check\nPlan-Milestone: p#2"
        self.repo.commit(message, {"b.py": "1\n"}, when="2026-11-20T12:00:00+00:00")
        first = rec("user", text("go"), ts="2026-11-20T09:00:00Z")
        first["cwd"] = str(self.repo.root)
        advance = use("t1", "Bash", command="sh py.sh plan_engine.py advance p --milestone 2 --note x")
        session(self.claude, SID, [first, rec("assistant", advance, ts="2026-11-20T09:00:00Z")])
        self._session(SID_B, "2026-11-20T10:00:00Z")
        rows = {r["cid"][:8]: r for r in json.loads(self._audit(SID, SID_B)[1])}
        findings = rows["aaaaaaaa"]["commit_check"]["findings"]
        self.assertEqual([f["rule"] for f in findings if f["sha"] != self.sha], ["verification-unrecorded"])
        self.assertEqual(rows["bbbbbbbb"]["commit_check"]["checked"], 1)

    def test_prior_session_commit_not_attributed_to_later_session(self) -> None:
        message = "feat(demo): [M1/2] earlier\n\nVerification: make check\nPlan-Milestone: demo#1"
        self.repo.commit(message, {"early.py": "1\n"}, when="2026-11-20T09:30:00+00:00")
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(self.repo.root)
        advance = use("t1", "Bash", command="sh py.sh plan_engine.py advance demo --milestone 1 --note retry")
        session(self.claude, SID, [first, rec("assistant", advance, ts="2026-11-20T10:02:00Z")])
        rows = json.loads(self._audit(SID)[1])
        checked_shas = [f["sha"] for f in (rows[0].get("commit_check") or {}).get("findings", [])]
        self.assertEqual(rows[0]["commit_check"]["checked"], 1)
        self.assertEqual(rows[0]["commit_check"]["findings"][0]["sha"], self.sha)
        self.assertNotIn("earlier", json.dumps(checked_shas))

    def test_late_commit_and_other_repository_are_ignored(self) -> None:
        self._session(SID, "2026-11-20T09:00:00Z")
        self._session(SID_B, "2026-11-20T10:00:00Z", cwd=self.brain.parent / "elsewhere")
        self.assertNotIn("commit_check", self._audit(SID, SID_B)[1])

    def test_external_repo_invoking_shared_skill_scripts_does_not_steal_commit(self) -> None:
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(self.brain.parent / "external_app")
        invoke = f"sh {self.repo.root.as_posix()}/frontier-architect/scripts/py.sh {self.repo.root.as_posix()}/frontier-architect/scripts/plan_engine.py status"
        session(self.claude, SID, [first, rec("assistant", use("t1", "Bash", command=invoke), ts="2026-11-20T10:00:00Z")])
        self.assertNotIn("commit_check", self._audit(SID)[1])

        # Also verify blob fallback (no cwd) strips shared <root>/<skill>/scripts/... invocations.
        self.assertFalse(rc._belongs_to_repo([], self.repo.root, invoke))
        self.assertTrue(rc._belongs_to_repo([], self.repo.root, f"editing {self.repo.root.as_posix()}/README.md"))

    def test_non_git_parent_with_single_skills_repo_warns_and_checks_commits(self) -> None:
        import argparse
        import contextlib
        import io
        parent = self.brain.parent / "cfg_parent"
        skills_repo = _Repo(parent / "skills")
        sha = skills_repo.commit("feat: child\n\n- c.py (M)", {"c.py": "1\n"})
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(skills_repo.root)
        session(self.claude, SID, [first, rec("assistant", use("t1", "Bash", command="ls"), ts="2026-11-20T10:00:00Z")])
        ns = argparse.Namespace(brain_dir=str(self.brain), claude_dir=str(self.claude), cids=[SID], latest=None, json=True, vendor="claude", workspace=None)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tl.run_cli(ns, self.brain, parent)
        self.assertEqual(code, 0)
        self.assertIn("not a git repo", err.getvalue())
        row = json.loads(out.getvalue())[0]
        self.assertEqual((row["commit_check"]["checked"], row["commit_check"]["findings"][0]["sha"]), (1, sha))

        # Sibling git repo alongside skills/ still prefers skills/ with warning.
        _Repo(parent / "rules")
        err2 = io.StringIO()
        with contextlib.redirect_stderr(err2):
            self.assertEqual(tl._resolve_git_root(parent), skills_repo.root)
        self.assertIn("not a git repo", err2.getvalue())

    def test_antigravity_skill_ref_does_not_claim_repo_commit(self) -> None:
        ext_root = (self.brain.parent / "external_repo").resolve()
        ag_cid = "cccc1111-2222-3333-4444-555555555555"
        ag_log = self.brain / ag_cid / ".system_generated" / "logs" / "transcript.jsonl"
        ag_log.parent.mkdir(parents=True, exist_ok=True)
        skill_ref = f"{self.repo.root.as_posix()}/frontier-architect/SKILL.md"
        ext_edit = f"{ext_root.as_posix()}/service.py"
        ag_steps = [{"type": "PLANNER_RESPONSE", "timestamp": "2026-11-20T10:00:00Z", "tool_calls": [
            {"name": "read_file", "args": {"Path": skill_ref}}, {"name": "edit_file", "args": {"Path": ext_edit}},
        ]}]
        ag_log.write_text("\n".join(json.dumps(s) for s in ag_steps) + "\n", encoding="utf-8")
        self.assertNotIn("commit_check", self._audit(ag_cid, vendor="gemini")[1])
        self.assertFalse(rc._belongs_to_repo([], self.repo.root, f"read {skill_ref}"))

    def test_touched_file_intersection_guards_timestamp_window(self) -> None:
        ext_root = (self.brain.parent / "external_repo").resolve()
        sha_b = self.repo.commit("feat(demo): [M1/1] b only\n\nVerification: make test\n", {"b.py": "1\n"}, when="2026-11-20T10:06:00+00:00")
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(ext_root)
        session(self.claude, SID, [first, rec("assistant", use("t1", "Edit", file_path=str(self.repo.root / "b.py")), ts="2026-11-20T10:00:00Z")])
        row = json.loads(self._audit(SID)[1])[0]
        self.assertEqual((row["commit_check"]["checked"], row["commit_check"]["findings"][0]["sha"]), (1, sha_b))
        ag_hit = "dddd1111-2222-3333-4444-555555555555"
        hit_log = self.brain / ag_hit / ".system_generated" / "logs" / "transcript.jsonl"
        hit_log.parent.mkdir(parents=True, exist_ok=True)
        hit_log.write_text(json.dumps({"type": "PLANNER_RESPONSE", "timestamp": "2026-11-20T10:00:00Z", "tool_calls": [{"name": "edit_file", "args": {"Path": str(self.repo.root / "a.py")}}]}) + "\n", encoding="utf-8")
        row_hit = json.loads(self._audit(ag_hit, vendor="gemini")[1])[0]
        self.assertEqual((row_hit["commit_check"]["checked"], row_hit["commit_check"]["findings"][0]["sha"]), (1, self.sha))


if __name__ == "__main__":
    unittest.main()
