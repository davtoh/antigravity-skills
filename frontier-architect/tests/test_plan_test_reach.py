#!/usr/bin/env python3
"""`advance` names the tests, in any skill, that a changed module can break and the verifier did not run."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import plan_test_reach as reach  # noqa: E402

CHANGED = ["one/scripts/leak_identity.py"]


class TestReach(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.write("one/tests/test_identity.py", "import leak_identity\n")
        self.write("two/tests/_fixture.py", "from leak_identity import x\n")
        self.write("two/tests/test_user.py", "from _fixture import y\n")
        self.write("two/tests/test_prose.py", "# leak_identity is mentioned here only\n")

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def note(self, command: str, exit_code: int = 0, changed: list[str] | None = None) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            reach.print_uncovered(self.root, CHANGED if changed is None else changed, {"command": command, "exit_code": exit_code})
        return out.getvalue()

    def test_another_skills_fixture_leads_to_its_tests(self) -> None:
        self.assertEqual(reach.tests_naming(self.root, CHANGED), ["one/tests/test_identity.py", "two/tests/test_user.py"])

    def test_file_name_and_quoted_name_count(self) -> None:
        self.write("two/tests/test_path.py", "RUN = 'scripts/leak_identity.py'\n")
        self.write("two/tests/test_name.py", "importlib.import_module(\"leak_identity\")\n")
        found = reach.tests_naming(self.root, CHANGED)
        self.assertIn("two/tests/test_path.py", found)
        self.assertIn("two/tests/test_name.py", found)

    def test_only_tests_outside_the_verifier_are_listed(self) -> None:
        out = self.note('sh py.sh -m unittest discover -s one/tests -p "test_iden*.py"')
        self.assertIn("NOTE: 1 test file(s)", out)
        self.assertIn("two/tests/test_user.py", out)
        self.assertNotIn("one/tests/test_identity.py", out)

    def test_nothing_to_say(self) -> None:
        self.assertEqual(self.note("sh py.sh diagnose.py ci --root . --fast"), "")
        self.assertEqual(self.note("", changed=[]), "")
        self.assertEqual(self.note("", changed=["one/SKILL.md", "one/tests/test_identity.py"]), "")

    def test_a_failed_verifier_covers_nothing(self) -> None:
        self.assertIn("2 test file(s)", self.note("diagnose.py ci --fast", exit_code=1))

    def test_command_shapes(self) -> None:
        test = "one/tests/test_identity.py"
        for command in ("diagnose.py tests one/tests/test_identity.py", "pytest one/tests", "a.py; pytest ./one/tests/",
                        "x && python -m unittest discover -s one/tests"):
            self.assertTrue(reach.covered(command, test), command)
        for command in ("", "diagnose.py ci --root . --checks", "pytest two/tests", "python -m unittest discover -s one/tests -p 'test_x*.py'"):
            self.assertFalse(reach.covered(command, test), command)


if __name__ == "__main__":
    unittest.main()
