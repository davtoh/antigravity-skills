"""Tests for the Rule 12 PreToolUse hook (.claude/hooks/block_piped_verifiers.py)."""

import importlib.util
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / ".claude" / "hooks" / "block_piped_verifiers.py"


def _load():
    spec = importlib.util.spec_from_file_location("block_piped_verifiers", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(HOOK.exists(), "hook not present in this checkout")
class TestBlockPipedVerifiers(unittest.TestCase):
    def setUp(self) -> None:
        self.v = _load().violates

    def test_denies_piped_verifiers(self) -> None:
        self.assertTrue(self.v('sh x/py.sh -m unittest discover -s t -p "test_*.py" | tail -5'))
        self.assertTrue(self.v("sh d/py.sh diagnose.py audit --path a.py | head -20"))
        self.assertTrue(self.v("plan_engine.py verify foo | tail -n 3"))

    def test_allows_plain_reads_and_safe_forms(self) -> None:
        self.assertFalse(self.v("ls -la frontier-architect | head"))
        self.assertFalse(self.v("git log --oneline | head -5"))
        self.assertFalse(self.v("set -o pipefail; python -m unittest | tail -5"))
        self.assertFalse(self.v("python -m unittest > out.txt 2>&1; echo $?"))
        self.assertFalse(self.v(""))


if __name__ == "__main__":
    unittest.main()
