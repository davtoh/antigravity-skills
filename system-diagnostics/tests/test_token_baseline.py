"""Token-size and trigger-eval baselines: later milestones must not grow the skills.

Regenerate fixtures deliberately with:
    python system-diagnostics/tests/test_token_baseline.py --write
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures"
SKILLS = ("app-debugger", "frontier-architect", "refactor-monolith", "system-diagnostics")
FA = "frontier-architect"
LOAD_SETS = {
    "audit": [f"{FA}/SKILL.md", f"{FA}/references/claude-adapter.md", f"{FA}/references/audit-recipe.md"],  # offline; --pull adds connector-integration + observations
    "retro": [f"{FA}/SKILL.md", f"{FA}/references/claude-adapter.md", f"{FA}/references/retrospective-recipe.md"],
    "continue": [f"{FA}/SKILL.md", f"{FA}/references/claude-adapter.md", f"{FA}/references/phase-protocols.md",
                 f"{FA}/references/cli-cheatsheet.md", f"{FA}/references/plan-contracts.md"],
}


def _size(rel: str) -> int:
    """Byte size with CRLF normalized so Windows checkouts match."""
    return len((ROOT / rel).read_bytes().replace(b"\r\n", b"\n"))


def _description_len(skill: str) -> int:
    text = (ROOT / skill / "SKILL.md").read_text(encoding="utf-8")
    m = re.search(r"^description:\s*(.+?)(?=\n[a-zA-Z_-]+:|\n---)", text, re.S | re.M)
    return len(" ".join(m.group(1).split()).strip("\"'>|- ")) if m else 0


def measure_tokens() -> dict:
    return {
        "skill_md_bytes": {s: _size(f"{s}/SKILL.md") for s in SKILLS},
        "description_chars": {s: _description_len(s) for s in SKILLS},
        "load_sets": {k: {"files": v, "bytes": sum(_size(f) for f in v)} for k, v in LOAD_SETS.items()},
    }


def measure_triggers() -> dict:
    out = {}
    for s in SKILLS:
        cases = json.loads((ROOT / s / "evals" / "trigger_eval.json").read_text(encoding="utf-8"))
        pos = sum(1 for c in cases if c.get("should_trigger"))
        out[s] = {"cases": len(cases), "positive": pos, "negative": len(cases) - pos,
                  "recall": "UNVERIFIED", "precision": "UNVERIFIED"}
    return {
        "protocol": "Recall/precision need a model: for each case, ask the skill router whether the query "
                    "triggers the skill (description only). recall = triggered positives / positives; "
                    "precision = triggered positives / all triggered. Record results here; D4 forbids trims "
                    "that lower recall below this baseline.",
        "skills": out,
    }


def _write() -> None:
    FIX.mkdir(exist_ok=True)
    (FIX / "token_baseline.json").write_text(json.dumps(measure_tokens(), indent=2) + "\n", encoding="utf-8")
    (FIX / "trigger_baseline.json").write_text(json.dumps(measure_triggers(), indent=2) + "\n", encoding="utf-8")


class TokenBaselineTests(unittest.TestCase):
    def setUp(self):
        self.base = json.loads((FIX / "token_baseline.json").read_text(encoding="utf-8"))
        self.now = measure_tokens()

    def _check(self, label: str, base: int, now: int):
        if now < base:
            print(f"[token_baseline] SHRINK {label}: {base} -> {now} (-{base - now}); refresh with --write")
        self.assertLessEqual(now, base, f"{label} grew {base} -> {now}")

    def test_skill_md_and_description_do_not_grow(self):
        for key in ("skill_md_bytes", "description_chars"):
            for s in SKILLS:
                with self.subTest(f"{key}:{s}"):
                    self._check(f"{key}:{s}", self.base[key][s], self.now[key][s])

    def test_load_sets_do_not_grow(self):
        for name, spec in self.base["load_sets"].items():
            with self.subTest(name):  # one run names every oversized set
                self.assertEqual(spec["files"], self.now["load_sets"][name]["files"])
                self._check(f"load_set:{name}", spec["bytes"], self.now["load_sets"][name]["bytes"])


class TriggerEvalIntegrityTests(unittest.TestCase):
    def test_counts_match_baseline_and_no_duplicates(self):
        base = json.loads((FIX / "trigger_baseline.json").read_text(encoding="utf-8"))["skills"]
        for s in SKILLS:
            cases = json.loads((ROOT / s / "evals" / "trigger_eval.json").read_text(encoding="utf-8"))
            queries = [c["query"].strip().lower() for c in cases]
            self.assertEqual(len(queries), len(set(queries)), f"{s}: duplicate trigger queries")
            self.assertGreaterEqual(len(cases), base[s]["cases"], f"{s}: eval cases removed")
            self.assertGreater(sum(1 for c in cases if not c["should_trigger"]), 0, f"{s}: no negatives")


if __name__ == "__main__":
    if "--write" in sys.argv:
        _write()
    else:
        unittest.main()
