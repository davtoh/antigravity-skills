"""Adapter gating + regression guards: one merged skill, two runtimes (Claude Code and Antigravity/Gemini).

Gemini vocabulary stays in the skill; Claude gets a mapping it only reads on demand, so Gemini runs
pay no extra tokens. These guards fail when a Gemini term is left unmapped, the adapter is not
linked, a script stops searching the Claude install paths, or the router grows past its ratchet.
"""

import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REFS = SKILL_DIR / "references"
ADAPTER = REFS / "claude-adapter.md"
SKILL_MD = SKILL_DIR / "SKILL.md"

# Antigravity-only vocabulary that must never be left unexplained for a Claude run.
GEMINI_TOKENS = [
    "ask_question", "RequestFeedback", "appDataDir", "run_command", "view_file", "read_file",
    "edit_file", "WaitMsBeforeAsync", "manage_task", "manage_subagents", "invoke_subagent",
    "enter_plan_mode", "exit_plan_mode", "search_marketplace", "useG1Credits", "python skills/",
]
_TOKEN_RE = re.compile("|".join(re.escape(t) for t in GEMINI_TOKENS))
# Router size ratchet (bytes) and description cap: may only go DOWN. Playbook target: 12000 / 700.
ROUTER_MAX_BYTES = 17000
DESCRIPTION_MAX_CHARS = 1000
SCRIPT_PATH_FILES = ['scripts/css_inspector.py', 'scripts/surface_scanners.py', 'scripts/auxiliary_tool_bridge.py']


def _banner() -> str:
    return "\n".join(SKILL_MD.read_text(encoding="utf-8").splitlines()[:16])


def _description() -> str:
    m = re.search(r"^description:\s*>-?\n((?:[ ]{2}.*\n?)+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
    return " ".join(line.strip() for line in m.group(1).splitlines()) if m else ""


class TestAdapterGating(unittest.TestCase):
    def test_adapter_exists_and_router_points_to_it_first(self):
        self.assertTrue(ADAPTER.is_file())
        self.assertIn("claude-adapter.md", _banner())

    def test_every_gemini_term_in_router_is_mapped_in_the_head_banner(self):
        """Terms used in SKILL.md need their Claude equivalent in the banner (one line, not per use)."""
        text = SKILL_MD.read_text(encoding="utf-8")
        body = "\n".join(text.splitlines()[16:])
        unmapped = sorted(t for t in set(_TOKEN_RE.findall(body)) if t not in _banner())
        self.assertEqual(unmapped, [], f"Gemini terms in SKILL.md without a banner mapping: {unmapped}")

    def test_references_with_gemini_terms_carry_adapter_banner(self):
        missing = []
        for ref in sorted(REFS.glob("*.md")):
            if ref == ADAPTER:
                continue
            text = ref.read_text(encoding="utf-8")
            if _TOKEN_RE.search(text) and "claude-adapter" not in "\n".join(text.splitlines()[:15]):
                missing.append(ref.name)
        self.assertEqual(missing, [], f"References missing the adapter banner: {missing}")

    def test_every_gemini_term_in_use_is_mapped_in_the_adapter(self):
        adapter = ADAPTER.read_text(encoding="utf-8")
        used = set()
        for path in [SKILL_MD, *REFS.glob("*.md")]:
            if path != ADAPTER:
                used |= set(_TOKEN_RE.findall(path.read_text(encoding="utf-8")))
        unmapped = sorted(t for t in used if t not in adapter)
        self.assertEqual(unmapped, [], f"Gemini terms used but not mapped in claude-adapter.md: {unmapped}")

    def test_adapter_names_the_claude_tools_it_maps_to(self):
        adapter = ADAPTER.read_text(encoding="utf-8")
        for tool in ("Bash", "Read", "Edit", "py.sh", "py.cmd", "<skill_dir>"):
            self.assertIn(tool, adapter)

    def test_scripts_search_the_claude_install_paths(self):
        for rel in SCRIPT_PATH_FILES:
            text = (SKILL_DIR / rel).read_text(encoding="utf-8")
            self.assertIn(".claude", text, f"{rel} does not search Claude install paths")
            self.assertIn(".gemini", text, f"{rel} dropped the legacy Gemini path (regression)")


class TestRegressionGuards(unittest.TestCase):
    def test_launchers_ship_and_py_sh_is_lf_only(self):
        sh, cmd = SKILL_DIR / "scripts" / "py.sh", SKILL_DIR / "scripts" / "py.cmd"
        self.assertTrue(sh.is_file() and cmd.is_file())
        raw = sh.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        self.assertTrue(raw.startswith(b"#!/bin/sh\n"))

    def test_router_does_not_grow_past_ratchet(self):
        size = len(SKILL_MD.read_bytes().replace(b"\r\n", b"\n"))  # LF-normalized: Windows checkouts use CRLF
        self.assertLessEqual(size, ROUTER_MAX_BYTES, f"SKILL.md is {size} B (ratchet {ROUTER_MAX_BYTES}); move detail to references/")

    def test_description_stays_a_trigger_with_exclusions(self):
        desc = _description()
        self.assertTrue(desc, "description not parsed")
        self.assertLessEqual(len(desc), DESCRIPTION_MAX_CHARS)
        self.assertRegex(desc, r"(?i)\b(do not use|don't use|not for)\b", "description lost its explicit exclusions")

    def test_frontmatter_name_matches_folder(self):
        m = re.search(r"^name:\s*(\S+)", SKILL_MD.read_text(encoding="utf-8"), re.M)
        self.assertEqual(m.group(1), SKILL_DIR.name)

    def test_phase_and_gate_headings_are_kept(self):
        text = SKILL_MD.read_text(encoding="utf-8")
        for needle in ['Turn Ceiling Gate', 'Reactive Turn-Yield', 'Refactoring Invariant', '.refactor/']:
            self.assertIn(needle, text, f"router lost required marker: {needle}")

    def test_no_secrets_or_machine_paths_in_docs(self):
        for path in [SKILL_MD, *REFS.glob("*.md")]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"/Users/[A-Za-z0-9._-]+/|C:\\Users\\", path.name)


if __name__ == "__main__":
    unittest.main()
