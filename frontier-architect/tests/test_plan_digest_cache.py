"""The learn queue rebuild reuses unchanged plans, and a backfill refreshes the exports (isolated temp workspaces only)."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_digest as pd  # noqa: E402
import plan_ledger_export as le  # noqa: E402
import plan_scaffold  # noqa: E402

SID = "aaaa1111-2222-3333-4444-555566667777"


def git(root: Path, *args: str) -> str:
    cmd = ["git", "-c", "user.name=t", "-c", "user.email=t@example.test", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.claude = self.root / "claude"
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude), "AGY_BRAIN_DIR": str(self.root / "brain")})
        env.start()
        self.addCleanup(env.stop)
        lessons = {"alpha": "retry an upload twice", "beta": "lesson of the beta plan about retries", "gamma": "pin fonts in shots"}
        for slug, lesson in lessons.items():
            self.plan(slug)
            self.retros(slug, [{"milestone_index": 1, "steps": 5, "retries": 0, "learn_candidates": [lesson]}])

    def plan(self, slug: str, mark: str = " ") -> None:
        path = self.root / ".TODO" / f"{slug}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(f"# {slug} Plan\n\n## Milestone 1: Core\n- [{mark}] **a.py**: add\n".encode())

    def pdir(self, slug: str) -> Path:
        return self.root / ".frontier" / "plans" / slug

    def retros(self, slug: str, entries: list) -> None:
        self.pdir(slug).mkdir(parents=True, exist_ok=True)
        (self.pdir(slug) / "retrospectives.json").write_text(json.dumps(entries), encoding="utf-8")

    def rebuild(self) -> tuple[list[str], str]:
        """Slugs that were built again, and the text of the queue."""
        with mock.patch.object(pd, "build_digest", side_effect=pd.build_digest) as spy:
            queue = plan_scaffold.format_workspace_digest(pd.build_workspace_digest(self.root))
        return sorted(Path(c.args[1]).stem for c in spy.call_args_list), queue

    def fresh(self) -> str:
        """The queue as a rebuild without any stored result writes it."""
        (self.root / ".frontier" / "digest_cache.json").unlink(missing_ok=True)
        return self.rebuild()[1]


class TestQueueReuse(_Base):
    def test_an_unchanged_workspace_builds_no_plan_again_and_the_queue_is_the_same(self) -> None:
        built, first = self.rebuild()
        self.assertEqual(built, ["alpha", "beta", "gamma"])
        self.assertIn("lesson of the beta plan", first)
        self.assertEqual(self.rebuild(), ([], first))

    def test_only_the_changed_plan_is_built_again(self) -> None:
        self.rebuild()
        self.retros("beta", [{"milestone_index": 1, "steps": 5, "retries": 0, "learn_candidates": ["a new beta rule"]}])
        built, queue = self.rebuild()
        self.assertEqual(built, ["beta"])
        self.assertIn("a new beta rule", queue)
        self.plan("gamma", "x")
        self.assertEqual(self.rebuild()[0], ["gamma"])
        self.assertEqual(self.rebuild()[1], self.fresh())

    def test_a_child_retro_rebuilds_its_parent_too(self) -> None:
        self.rebuild()
        state = json.loads((self.pdir("alpha") / "state.json").read_text(encoding="utf-8"))
        state["child_plans"] = {"1": {"slug": "beta", "status": "in_progress"}}
        (self.pdir("alpha") / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(self.rebuild()[0], ["alpha"])
        self.retros("beta", [{"milestone_index": 1, "steps": 5, "retries": 0, "tool_gaps": ["the child found a gap"]}])
        self.assertEqual(self.rebuild()[0], ["alpha", "beta"])

    def test_a_shared_input_rebuilds_every_plan(self) -> None:
        self.rebuild()
        (self.root / "AGENTS.md").write_text("- lesson of the beta plan about retries\n", encoding="utf-8")
        built, queue = self.rebuild()
        self.assertEqual(len(built), 3)
        self.assertNotIn("lesson of the beta plan", queue)
        run = self.root / ".diagnostics" / "runs" / "r1"
        run.mkdir(parents=True)
        (run / "state.json").write_text(json.dumps({"id": "r1", "status": "done", "command": "x"}), encoding="utf-8")
        self.assertEqual(self.rebuild()[0], [], "a run that passed changes no digest")
        (run / "state.json").write_text(json.dumps({"id": "r1", "status": "timeout", "command": "x"}), encoding="utf-8")
        built, queue = self.rebuild()
        self.assertEqual(len(built), 3)
        self.assertIn("Tracked run timeout (r1)", queue)

    def test_a_session_log_that_grew_rebuilds_its_plan(self) -> None:
        self.retros("beta", [{"milestone_index": 1, "steps": 5, "retries": 0, "cid": SID}])
        log = self.claude / "projects" / "-proj" / f"{SID}.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("{}\n", encoding="utf-8")
        self.rebuild()
        self.assertEqual(self.rebuild()[0], [])
        log.write_text("{}\n{}\n", encoding="utf-8")
        self.assertEqual(self.rebuild()[0], ["beta"])

    def test_a_damaged_store_is_ignored(self) -> None:
        first = self.rebuild()[1]
        for text in ("{broken", "[]", '{"plans": []}'):
            (self.root / ".frontier" / "digest_cache.json").write_text(text, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.rebuild(), (["alpha", "beta", "gamma"], first))

    def test_a_commit_rebuilds_only_a_plan_whose_commit_it_can_be(self) -> None:
        git(self.root, "init", "-q")
        (self.root / ".gitignore").write_text(".frontier/\nclaude/\n", encoding="utf-8")
        for slug in ("alpha", "beta"):
            self.plan(slug, "x")  # finished, with no commit recorded
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "chore: start")
        self.rebuild()
        self.assertEqual(self.rebuild()[0], [])
        git(self.root, "commit", "-q", "--allow-empty", "-m", "feat(beta): [M1/1] add the core")
        self.assertEqual(self.rebuild()[0], ["beta"])
        state = json.loads((self.pdir("beta") / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["milestones"][0]["commit_sha"], git(self.root, "rev-parse", "--short", "HEAD"))
        self.assertEqual(self.rebuild()[0], [])
        git(self.root, "commit", "-q", "--amend", "--allow-empty", "-m", "feat(beta): [M1/1] add the whole core")
        self.assertIn("beta", self.rebuild()[0], "the recorded commit was replaced")
        state = json.loads((self.pdir("beta") / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["milestones"][0]["commit_sha"], git(self.root, "rev-parse", "--short", "HEAD"))


class TestBackfillExports(_Base):
    def test_a_backfill_refreshes_the_export_of_the_plan_it_changed(self) -> None:
        self.rebuild()
        self.retros("beta", [{"milestone_index": 1, "steps": 1, "retries": 0, "cid": SID, "tool_reliability_scores": {"overall": 5}}])
        le.export_plan(self.root, "beta")
        call = {"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "/p/a.py"}}
        rows = [{"type": "assistant", "timestamp": "", "message": {"content": [{**call, "id": str(i)}]}} for i in range(4)]
        log = self.claude / "projects" / "-proj" / f"{SID}.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        pd.build_workspace_digest(self.root, backfill=True)
        doc = json.loads((self.root / le.LEDGER_DIR / "beta.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["retrospectives"]["beta#1"]["steps"], 4)
        self.assertEqual(le.stale_exports(self.root), [])
        self.assertFalse((self.root / le.LEDGER_DIR / "alpha.json").exists(), "a plan without an export gets none")


if __name__ == "__main__":
    unittest.main()
