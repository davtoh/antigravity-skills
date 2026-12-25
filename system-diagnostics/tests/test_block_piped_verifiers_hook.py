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

    def test_help_calls_are_plain_reads(self) -> None:
        for command in ("sh d/py.sh diagnose.py ci --help | head -40", "diagnose.py audit -h 2>&1 | tail", "python -m pytest --help | head"):
            self.assertFalse(self.v(command), command)
        for command in ("pytest -k '--help' | tail", "diagnose.py ci --fast | grep x --help | tail", "pytest --helpful | tail"):
            self.assertTrue(self.v(command), command)

    def test_verifier_named_only_inside_a_quoted_argument_is_data(self) -> None:
        for command in ("plan_engine.py init p.md --verify 'python -m unittest discover -s t' | tail -5",
                        'plan_engine.py init p.md --verify "pytest" | tail -5', 'plan_engine.py init p.md --verify="pytest -q | tail" | tail',
                        'git commit -m "run pytest in ci" | tail -2', "diagnose.py commit-hint --verify 'diagnose.py ci --fast' | head"):
            self.assertFalse(self.v(command), command)

    def test_quoted_code_that_runs_is_still_denied(self) -> None:
        for command in ('bash -c "python -m unittest | tail -5"', "bash -lc 'pytest -q' | tail", 'eval "pytest -q" | tail',
                        'out="$(python -m unittest | tail -5)"', 'python -m "unittest" | tail', '"/my dir/plan_engine.py" verify x | tail',
                        '".venv/bin/pytest" -q | tail', "pytest -k 'a b' | tail"):
            self.assertTrue(self.v(command), command)


@unittest.skipUnless(HOOK.exists(), "hook not present in this checkout")
class TestBackgroundExitCode(unittest.TestCase):
    def setUp(self) -> None:
        self.v = _load().hides_background_exit

    def test_denies_echo_of_the_exit_code_as_the_last_command(self) -> None:
        for command in ('pytest -q > o.txt 2>&1; echo "exit $?"', "diagnose.py ci --fast > o.txt\necho exit=$?", 'pytest || echo "exit $?"',
                        '(pytest; echo "exit $?") > o.txt', '{ pytest; echo "exit $?"; } > o.txt'):
            self.assertTrue(self.v(command), command)

    def test_denies_any_later_command_that_replaces_the_code(self) -> None:
        for command in ("pytest > o.txt 2>&1; echo exit $?; tail -5 o.txt", "pytest > o.txt; echo done; grep FAILED o.txt", "pytest > o.txt\ntail o.txt",
                        "pytest > o.txt; echo 'exit $?'", "pytest > o.txt || true", "pytest && echo ok; tail o.txt", "pytest && echo ok || echo bad",
                        "pytest a > a.txt; pytest b > b.txt", "pytest > o.txt; rc=$?; echo $rc", "pytest > o.txt; tail o.txt; exit $?",
                        "pytest > o.txt; tail o.txt; exit", "pytest > o.txt; exit 0", "if pytest; then echo ok; else echo bad; fi",
                        't() { pytest -q; }; t > o.txt; tail o.txt', "pytest || exit 1; pytest b; tail o.txt"):
            self.assertTrue(self.v(command), command)

    def test_allows_later_commands_that_keep_the_code(self) -> None:
        for command in ("pytest > o.txt; rc=$?; tail -5 o.txt; exit $rc", 'pytest > o.txt; rc=$?; tail o.txt; exit "$rc"', "pytest > o.txt; rc=$?; tail o.txt; (exit $rc)",
                        "pytest a && pytest b && tail o.txt", "pytest > o.txt; exit $?", "pytest > o.txt || exit 1; tail o.txt", "pytest > o.txt || exit; tail o.txt",
                        "pytest > o.txt || { tail o.txt; exit 1; }", "set -e; pytest > o.txt; tail o.txt", "set -euo pipefail\npytest > o.txt\ntail o.txt",
                        "for f in a b; do pytest $f; done", "pytest \\\n  -q > o.txt", "pytest &&\n  tail o.txt", "cd x; ls; pytest > o.txt", "pytest > o.txt;\n# done", "if pytest; then echo ok; else exit 1; fi",
                        't() { pytest -q; }; t > o.txt', "grep -n pytest a.md; tail o.txt", "cat > n.md <<'EOF'\npytest\nEOF\nls"):
            self.assertFalse(self.v(command), command)

    def test_allows_forms_that_keep_the_code_and_other_commands(self) -> None:
        for command in ('pytest > o.txt; rc=$?; echo "exit $rc"; exit $rc', 'pytest > o.txt; echo "exit $?"; exit 1', "pytest > o.txt",
                        'pytest > o.txt && echo "exit $?"', 'npm run build; echo "exit $?"', 'pytest --help; echo "exit $?"',
                        "git grep pytest; echo $?", ""):
            self.assertFalse(self.v(command), command)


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

    def test_exit_code_echo_is_denied_only_in_the_background(self) -> None:
        for background, code in ((True, 2), (False, 0)):
            payload = json.dumps({"tool_input": {"command": 'pytest > o.txt; echo "exit $?"', "run_in_background": background}})
            proc = subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True)
            self.assertEqual(proc.returncode, code)
            self.assertEqual('rc=$?; echo "exit $rc"; exit $rc' in proc.stderr, background)

    def test_hidden_background_failure_names_the_form_that_keeps_the_code(self) -> None:
        payload = json.dumps({"tool_input": {"command": "plan_engine.py verify x > f; echo exit $?; tail f", "run_in_background": True}})
        proc = subprocess.run([sys.executable, str(HOOK)], input=payload, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("exit $rc", proc.stderr)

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
