"""`advance` refuses to print a Suggested Commit when the message or the pending changes hold client data.

The repo's own `system-diagnostics/scripts/leak_scan.py` is copied into a temp repo; fixtures are made-up words.
"""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_cli_helpers  # noqa: E402
import plan_commit_hint  # noqa: E402

DIAG = SCRIPTS_DIR.parents[1] / "system-diagnostics" / "scripts"
TERM = "zorblax"
BLOCK = "git commit -F - <<'EOF'\nfeat(x): [M1/2] add {word} page\n\nVerification: ok\nEOF"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


@unittest.skipUnless(shutil.which("git") and (DIAG / "leak_scan.py").is_file(), "needs git and system-diagnostics")
class LeakRefusal(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        _git(self.root, "init", "-q")
        scripts = self.root / "system-diagnostics" / "scripts"
        scripts.mkdir(parents=True)
        for path in DIAG.glob("leak_*.py"):
            shutil.copy(path, scripts / path.name)
        (self.root / ".gitignore").write_text("system-diagnostics/\n", encoding="utf-8")
        self.ctx = {"root": self.root}
        patcher = mock.patch.dict(os.environ, {"FRONTIER_PRIVATE_TERMS": TERM})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_term_in_message_refuses_without_echoing_it(self) -> None:
        refusal = plan_commit_hint.leak_refusal(BLOCK.format(word=TERM), self.ctx)
        self.assertTrue(refusal.startswith("REFUSED"))
        self.assertIn("commit message:1", refusal)
        self.assertNotIn(TERM, refusal)

    def test_term_in_pending_file_refuses(self) -> None:
        (self.root / "page.md").write_text(f"the {TERM} page\n", encoding="utf-8")
        self.assertIn("page.md:1", plan_commit_hint.leak_refusal(BLOCK.format(word="neutral"), self.ctx))

    def test_clean_block_non_commit_hint_and_repo_without_the_tool_pass(self) -> None:
        self.assertEqual(plan_commit_hint.leak_refusal(BLOCK.format(word="neutral"), self.ctx), "")
        self.assertEqual(plan_commit_hint.leak_refusal(f"already committed {TERM}", self.ctx), "")
        self.assertEqual(plan_commit_hint.leak_refusal(BLOCK.format(word=TERM), {}), "")

    def test_advance_summary_prints_the_refusal_instead_of_the_block(self) -> None:
        ps = {"slug": "demo", "status": "in_progress", "active_milestone_index": 2, "total_milestones": 2,
              "milestones": [{"index": 1, "title": f"Add {TERM} page", "total_tasks": 1}]}
        hint = plan_commit_hint.build_commit_suggestion(ps, 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            plan_cli_helpers.print_advance_summary(ps, 1, None, hint, True, 1, commit_ctx={**self.ctx, "verify": "ok"})
        self.assertIn("REFUSED", out.getvalue())
        self.assertNotIn("PASTE VERBATIM", out.getvalue())
        self.assertNotIn(TERM, out.getvalue())

    def test_scanner_crash_reports_tool_error_not_client_data_hit(self) -> None:
        (self.root / "system-diagnostics" / "scripts" / "leak_identity.py").unlink()
        refusal = plan_commit_hint.leak_refusal(BLOCK.format(word="neutral"), self.ctx)
        self.assertIn("tool error", refusal)
        self.assertNotIn("client data must not reach a commit", refusal)


if __name__ == "__main__":
    unittest.main()
