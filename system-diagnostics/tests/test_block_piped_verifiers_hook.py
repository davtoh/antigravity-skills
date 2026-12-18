"""Tests for the Rule 12 PreToolUse hook (.claude/hooks/block_piped_verifiers.py)."""

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "block_piped_verifiers.py"
SETTINGS = ROOT / ".claude" / "settings.json"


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

    def test_denies_pytest_and_diagnose_tests(self) -> None:
        self.assertTrue(self.v("pytest -q | tail -3"))
        self.assertTrue(self.v("python -m pytest tests | head"))
        self.assertTrue(self.v("sh d/py.sh diagnose.py tests --root . | tail"))

    def test_denies_quoted_script_paths(self) -> None:
        self.assertTrue(self.v('sh "$D/py.sh" "$D/scripts/diagnose.py" audit --path a | tail -5'))
        self.assertTrue(self.v("sh py.sh 'plan_engine.py' verify x | head"))

    def test_denies_chained_and_multiline_bypasses(self) -> None:
        self.assertTrue(self.v("python -m unittest | tail -5; echo done"))
        self.assertTrue(self.v("python -m unittest | tail -5 && echo ok"))
        self.assertTrue(self.v("cd x || true\npython -m unittest | tail -5\necho done"))
        self.assertTrue(self.v("echo hi; python -m unittest | head"))

    def test_pipefail_must_be_explicit_and_precede(self) -> None:
        self.assertTrue(self.v("echo pipefail; python -m unittest | tail -5"))
        self.assertTrue(self.v("python -m unittest | tail -5; set -o pipefail"))
        self.assertFalse(self.v("set -euo pipefail; python -m unittest | tail -5"))
        self.assertFalse(self.v("set -eo pipefail\npython -m unittest | tail -5"))

    def test_allows_plain_reads_and_safe_forms(self) -> None:
        self.assertFalse(self.v("ls -la frontier-architect | head"))
        self.assertFalse(self.v("git log --oneline | head -5"))
        self.assertFalse(self.v("set -o pipefail; python -m unittest | tail -5"))
        self.assertFalse(self.v("python -m unittest > out.txt 2>&1; echo $?"))
        self.assertFalse(self.v(""))


@unittest.skipUnless(HOOK.exists(), "hook not present in this checkout")
class TestQuotingAndHeredocs(unittest.TestCase):
    def setUp(self) -> None:
        self.v = _load().violates

    def test_heredoc_bodies_are_data_not_commands(self) -> None:
        body = "import unittest\ncmd = 'python -m unittest x | tail -3'\n"
        self.assertFalse(self.v(f"cat > t.py <<'EOF'\n{body}EOF"))
        self.assertFalse(self.v(f'cat > t.py <<"EOF"\n{body}EOF'))
        self.assertFalse(self.v(f"cat > t.py <<-EOF\n{body}EOF"))
        # a real violation after the heredoc, or on the opener line, is still denied
        self.assertTrue(self.v(f"cat > t.py <<'EOF'\n{body}EOF\npython -m unittest | tail -5"))
        self.assertTrue(self.v(f"python -m unittest | tail -5 <<'EOF'\nx\nEOF"))

    def test_quoted_heredoc_operator_does_not_swallow_next_line(self) -> None:
        self.assertTrue(self.v('echo "a << EOF"\npython -m unittest | tail -5'))
        self.assertTrue(self.v("echo 'x <<EOF'\npytest | head -5"))

    def test_set_plus_o_pipefail_reenables_guard(self) -> None:
        self.assertTrue(self.v("set -o pipefail; set +o pipefail; pytest | head -5"))
        self.assertFalse(self.v("set -o pipefail; pytest | head -5"))

    def test_hyphenated_heredoc_delimiter(self) -> None:
        body = "cmd = 'pytest | head -5'\n"
        self.assertFalse(self.v(f"cat > t.py <<'END-MSG'\n{body}END-MSG"))
        self.assertTrue(self.v(f"cat > t.py <<'END-MSG'\n{body}END-MSG\npytest | head -5"))

    def test_no_false_positives_on_search_and_multiline(self) -> None:
        self.assertFalse(self.v("git grep -n unittest | head"))
        self.assertFalse(self.v("grep -rn pytest . | head -5"))
        self.assertFalse(self.v("python -m unittest > o.txt 2>&1\nls | head"))
        self.assertFalse(self.v('echo "run unittest; then pytest" | head'))


    def test_ansi_c_quoted_strings_with_escaped_quotes_are_data(self) -> None:
        self.assertFalse(self.v("printf %s $'it\\'s python -m unittest x | tail -3'"))
        self.assertTrue(self.v("printf %s $'a'; python -m unittest x | tail -3"))


@unittest.skipUnless(HOOK.exists(), "hook not present in this checkout")
class TestBlockCommandInVariable(unittest.TestCase):
    def setUp(self) -> None:
        self.v = _load().var_command

    def test_denies_multi_word_command_run_from_a_variable(self) -> None:
        for command in ('P="sh fa/py.sh plan_engine.py"; $P status', "P='git -C x'\n${P} log", 'cd x && PE="sh a.sh" && $PE next',
                        'P="sh \\"$D/py.sh\\" x.py"; $P status', 'P=".venv/bin/python -m unittest"; $P',
                        'A=1 P="sh x"; ls | $P', 'P="sh x"; out=$($P y)', 'P="sh x"; if $P; then ls; fi'):
            self.assertTrue(self.v(command), command)

    def test_allows_paths_arguments_and_functions(self) -> None:
        for command in ('VAR=path; sh "$VAR"', 'P=/usr/bin/git; $P status', 'M="a b"; echo $M', 'M="fix the bug"; git commit -m "$M"',
                        'A="/Applications/My App/bin"; "$A"', 'p() { sh x.sh "$@"; }; p status', 'P="sh x"; P=ls; $P',
                        'setopt shwordsplit; P="sh x"; $P', "echo 'P=\"sh x\"; $P'", "cat > f <<'EOF'\nP=\"sh x\"; $P\nEOF"):
            self.assertFalse(self.v(command), command)


@unittest.skipUnless(HOOK.exists() and SETTINGS.exists(), "hook or settings not present")
class TestHookWiring(unittest.TestCase):
    def _run(self, command: str) -> int:
        payload = json.dumps({"tool_input": {"command": command}})
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True)
        return proc.returncode

    def test_settings_registers_hook_on_bash(self) -> None:
        cfg = json.loads(SETTINGS.read_text(encoding="utf-8"))
        entries = cfg["hooks"]["PreToolUse"]
        cmds = [h["command"] for e in entries if e["matcher"] == "Bash" for h in e["hooks"]]
        self.assertTrue(any("block_piped_verifiers.py" in c for c in cmds))

    def test_exit_codes_via_stdin(self) -> None:
        self.assertEqual(self._run("python -m unittest | tail -5"), 2)
        self.assertEqual(self._run("ls | head"), 0)
        self.assertEqual(self._run('P="sh x.sh"; $P status'), 2)
        self.assertEqual(self._run('VAR=path; sh "$VAR"'), 0)

    def test_variable_message_shows_the_function_form(self) -> None:
        payload = json.dumps({"tool_input": {"command": 'PE="sh x.sh"; $PE status'}})
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True)
        self.assertIn('pe() { sh', proc.stderr)

    def test_malformed_stdin_allows(self) -> None:
        proc = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
