#!/usr/bin/env python3
"""Leak guard rules: generic patterns, private terms from env and file, allow entries, and no echo of a private term.

Every fixture is a made-up word. Home paths are assembled at run time so this file never trips the scan itself.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import leak_guard  # noqa: E402

TERM, OTHER = "zorblax", "quuxcorp"
MAC_HOME = "/".join(["", "Users", "zed", "repo", "a.py"])
LINUX_HOME = "/".join(["", "home", "zed", "repo"])
WIN_HOME = "\\".join(["C:", "Users", "zed", "repo"])
WORKSPACE = "/".join(["~", "work", "zedtool", "notes.md"])


def rules(env: dict[str, str] | None = None, file_text: str | None = None) -> leak_guard.RuleSet:
    root = Path(tempfile.mkdtemp()).resolve()
    if file_text is not None:
        (root / ".diagnostics").mkdir()
        (root / leak_guard.TERMS_FILE).write_text(file_text, encoding="utf-8")
    try:
        return leak_guard.load_rules(root, env or {})
    finally:
        shutil.rmtree(root, ignore_errors=True)


def ids(line: str, ruleset: leak_guard.RuleSet) -> list[str]:
    return [r.rid for r in leak_guard.scan_line(line, ruleset)]


class GenericRules(unittest.TestCase):
    def setUp(self) -> None:
        self.rules = rules()

    def test_home_paths_on_each_os_are_hits(self) -> None:
        self.assertEqual(ids(f"see {MAC_HOME}", self.rules), ["G1"])
        self.assertEqual(ids(f"cd {LINUX_HOME}", self.rules), ["G2"])
        self.assertEqual(ids(f'path = "{WIN_HOME}"', self.rules), ["G3"])
        self.assertEqual(ids(f"file:///{WIN_HOME.replace(chr(92), '/')}", self.rules), ["G3"])
        self.assertEqual(ids("file://" + MAC_HOME, self.rules), ["G1"])

    def test_placeholder_users_and_routes_are_not_hits(self) -> None:
        for line in ("/Users/me/repo", "/home/runner/work", "C:\\Users\\User\\x", "/Users/<name>/repo",
                     "https://example.test/home/page", "/app/Users/list", "/mnt/c/Users/zed/x"):
            self.assertEqual(ids(line, self.rules), [], line)

    def test_personal_workspace_path(self) -> None:
        self.assertEqual(ids(f"store in {WORKSPACE}", self.rules), ["G4"])
        self.assertEqual(ids("transcripts in ~/.claude/projects/x", self.rules), [])
        self.assertEqual(ids("clone to ~/work/<repo>", self.rules), [])

    def test_internal_hostnames(self) -> None:
        self.assertEqual(ids("https://" + ".".join(["api", "int", "zedcloud", "io"]) + "/v1", self.rules), ["G5"])
        self.assertEqual(ids(".".join(["db", "prod", "internal"]) + ":5432", self.rules), ["G6"])
        self.assertEqual(ids(".".join(["build", "zed", "corp"]), self.rules), ["G6"])

    def test_known_public_and_example_hosts_are_allowed(self) -> None:
        for line in ("http://host.docker.internal:8000", "svc.example.internal", "api.int.example.test"):
            self.assertEqual(ids(line, self.rules), [], line)

    def test_summary_says_when_only_generic_patterns_apply(self) -> None:
        self.assertIn("generic patterns only", self.rules.summary())


class PrivateTerms(unittest.TestCase):
    def test_env_and_file_entries_are_loaded_with_their_location_as_id(self) -> None:
        ruleset = rules({leak_guard.ENV_VAR: f" {TERM} , ,{OTHER}"}, "# comment\n\nzed-app\n")
        private = [r.rid for r in ruleset.rules if r.private]
        self.assertEqual(private, [f"{leak_guard.ENV_VAR}#1", f"{leak_guard.ENV_VAR}#3", "private_terms.txt:3"])
        self.assertEqual(ids("Ship the Zed-App page", ruleset), ["private_terms.txt:3"])

    def test_plain_term_is_a_case_insensitive_whole_word(self) -> None:
        ruleset = rules({leak_guard.ENV_VAR: TERM})
        self.assertEqual(len(ids(f"the {TERM.upper()} host", ruleset)), 1)
        for line in (f"{TERM}_page", f"learn-{TERM}", f"{TERM}.test"):
            self.assertEqual(len(ids(line, ruleset)), 1, line)
        self.assertEqual(ids(f"{TERM}ology", ruleset), [])

    def test_regex_entry(self) -> None:
        ruleset = rules(file_text=r"/zed/[a-z]+/page" + "\n")
        self.assertEqual(ids("route /zed/admin/page", ruleset), ["private_terms.txt:1"])

    def test_allow_entry_keeps_a_fixed_phrase_and_blocks_the_bare_term(self) -> None:
        ruleset = rules({leak_guard.ENV_VAR: TERM}, f"!{TERM}/heavy\n")
        self.assertEqual(ids(f"Strategist ({TERM}/heavy)", ruleset), [])
        self.assertEqual(len(ids(f"the {TERM} page and {TERM}/heavy", ruleset)), 1)
        self.assertEqual(len(ids(f"the {TERM} page", ruleset)), 1)

    def test_bad_regex_names_the_entry_not_its_text(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            rules(file_text=f"{TERM}(\n")
        self.assertIn("private_terms.txt:1", str(ctx.exception))
        self.assertNotIn(TERM, str(ctx.exception))

    def test_hits_render_the_rule_id_never_the_term(self) -> None:
        ruleset = rules({leak_guard.ENV_VAR: TERM})
        hits = leak_guard.scan_text(f"line one\nuses {TERM} here\n", "notes.md", ruleset)
        self.assertEqual([h.where for h in hits], ["notes.md:2"])
        self.assertNotIn(TERM, hits[0].render() + str(hits[0].as_dict()))

    def test_path_names_are_checked_for_private_terms_only(self) -> None:
        ruleset = rules({leak_guard.ENV_VAR: TERM})
        self.assertEqual(len(leak_guard.scan_path_name(f"docs/{TERM}_notes.md", ruleset)), 1)
        self.assertEqual(leak_guard.scan_path_name("docs/notes.md", ruleset), [])


if __name__ == "__main__":
    unittest.main()
