#!/usr/bin/env python3
"""CI validation script for Antigravity skills: integrity, syntax, evals, and CLI smoke checks."""

from __future__ import annotations

import json
import py_compile
import re
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from validate_frontmatter import ALLOWED_FRONTMATTER_KEYS, _load_frontmatter, _validate_frontmatter_fields, validate_skill  # noqa: E402,F401

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED_EVAL_SKILLS = {
    "system-diagnostics",
    "app-debugger",
    "frontier-architect",
    "refactor-monolith",
}

CLI_SMOKE_ENTRYPOINTS = [
    "system-diagnostics/scripts/diagnose.py",
    "app-debugger/scripts/run_diagnose.py",
    "frontier-architect/scripts/plan_engine.py",
    "refactor-monolith/scripts/contract_snapshot.py",
]


def _is_git_ignored(root: Path, entry: Path) -> bool:
    """Return True when `entry` is ignored by git in `root` (false outside git checkouts)."""
    try:
        rel = entry.relative_to(root).as_posix()
        res = subprocess.run(
            ["git", "check-ignore", "-q", rel],
            cwd=str(root),
            capture_output=True,
            check=False,
            timeout=5,
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    return res.returncode == 0


def discover_skills(root: Path) -> list[Path]:
    """Return sorted list of skill directories containing SKILL.md."""
    skills = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".") or entry.name.endswith("-workspace"):
            continue
        if _is_git_ignored(root, entry):
            continue
        if (entry / "SKILL.md").is_file():
            skills.append(entry)
    return skills


def check_frontmatter(skills: list[Path]) -> list[str]:
    """Validate SKILL.md frontmatter for every discovered skill."""
    errors = []
    for skill in skills:
        ok, msg = validate_skill(skill)
        if not ok:
            errors.append(f"[frontmatter] {skill.name}: {msg}")
    return errors


def check_python_syntax(skills: list[Path]) -> list[str]:
    """Compile all .py files across all skills to catch syntax errors."""
    errors = []
    for skill in skills:
        for py_file in sorted(skill.rglob("*.py")):
            if "__pycache__" in py_file.parts:
                continue
            try:
                py_compile.compile(str(py_file), doraise=True)
            except py_compile.PyCompileError as exc:
                rel = py_file.relative_to(REPO_ROOT)
                errors.append(f"[syntax] {rel}: {exc.msg}")
    return errors


def _validate_evals_json(skill_name: str, path: Path) -> list[str]:
    """Validate structure and uniqueness of evals/evals.json."""
    errors = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"[evals] {skill_name}/evals/evals.json: invalid JSON ({exc})"]

    if not isinstance(data, dict):
        return [f"[evals] {skill_name}/evals/evals.json: root must be a JSON object"]

    declared_name = data.get("skill_name")
    if declared_name and declared_name != skill_name:
        errors.append(
            f"[evals] {skill_name}/evals/evals.json: skill_name '{declared_name}' != '{skill_name}'"
        )

    entries = data.get("evals")
    if not isinstance(entries, list) or not entries:
        return errors + [f"[evals] {skill_name}/evals/evals.json: 'evals' must be a non-empty list"]

    seen_ids: set[object] = set()
    for idx, item in enumerate(entries):
        if not isinstance(item, dict):
            errors.append(f"[evals] {skill_name}/evals/evals.json[{idx}]: entry must be an object")
            continue
        if "id" not in item:
            errors.append(f"[evals] {skill_name}/evals/evals.json[{idx}]: missing 'id'")
        else:
            item_id = item["id"]
            if item_id in seen_ids:
                errors.append(f"[evals] {skill_name}/evals/evals.json: duplicate id {item_id!r}")
            seen_ids.add(item_id)
        if not isinstance(item.get("prompt"), str) or not item["prompt"].strip():
            errors.append(f"[evals] {skill_name}/evals/evals.json[{idx}]: missing non-empty 'prompt'")
        has_expected = bool(item.get("expected_output")) or bool(item.get("expectations"))
        if not has_expected:
            errors.append(
                f"[evals] {skill_name}/evals/evals.json[{idx}]: needs 'expected_output' or 'expectations'"
            )
    return errors


def _validate_trigger_eval(skill_name: str, path: Path) -> list[str]:
    """Validate structure and polarity balance of evals/trigger_eval.json."""
    errors = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"[trigger_eval] {skill_name}/evals/trigger_eval.json: invalid JSON ({exc})"]

    if not isinstance(data, list) or not data:
        return [f"[trigger_eval] {skill_name}/evals/trigger_eval.json: must be a non-empty list"]

    pos = 0
    neg = 0
    for idx, item in enumerate(data):
        if not isinstance(item, dict):
            errors.append(f"[trigger_eval] {skill_name}[{idx}]: entry must be an object")
            continue
        if not isinstance(item.get("query"), str) or not item["query"].strip():
            errors.append(f"[trigger_eval] {skill_name}[{idx}]: missing non-empty 'query'")
        trigger = item.get("should_trigger")
        if not isinstance(trigger, bool):
            errors.append(f"[trigger_eval] {skill_name}[{idx}]: 'should_trigger' must be boolean")
        elif trigger:
            pos += 1
        else:
            neg += 1

    if pos == 0 or neg == 0:
        errors.append(
            f"[trigger_eval] {skill_name}: must include both true ({pos}) and false ({neg}) cases"
        )
    return errors


def check_evals(skills: list[Path]) -> list[str]:
    """Validate evals.json and trigger_eval.json across all skills."""
    errors = []
    for skill in skills:
        evals_dir = skill / "evals"
        evals_file = evals_dir / "evals.json"
        trigger_file = evals_dir / "trigger_eval.json"

        if skill.name in REQUIRED_EVAL_SKILLS:
            if not evals_file.is_file():
                errors.append(f"[evals] {skill.name}: missing required evals/evals.json")
            if not trigger_file.is_file():
                errors.append(f"[evals] {skill.name}: missing required evals/trigger_eval.json")

        if evals_file.is_file():
            errors.extend(_validate_evals_json(skill.name, evals_file))
        if trigger_file.is_file():
            errors.extend(_validate_trigger_eval(skill.name, trigger_file))
    return errors


_MD_LINK_RE = re.compile(r"\]\((?!https?://|mailto:|#)([^)#\s]+)")
_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)


def check_reference_links(skills: list[Path]) -> list[str]:
    """Verify relative Markdown links in SKILL.md and references/*.md resolve."""
    errors = []
    for skill in skills:
        md_files = [skill / "SKILL.md"]
        refs_dir = skill / "references"
        if refs_dir.is_dir():
            md_files.extend(sorted(refs_dir.glob("*.md")))
        for md in md_files:
            if not md.is_file():
                continue
            body = _FENCE_RE.sub("", md.read_text(encoding="utf-8", errors="replace"))
            for target in _MD_LINK_RE.findall(body):
                if "<" in target or ">" in target:
                    continue
                if not (md.parent / target).resolve().exists():
                    rel = md.relative_to(REPO_ROOT).as_posix()
                    errors.append(f"[links] {rel}: broken relative link '{target}'")
    return errors


def check_cli_smoke() -> list[str]:
    """Verify key CLI entrypoints start cleanly with --help."""
    errors = []
    for rel_path in CLI_SMOKE_ENTRYPOINTS:
        script = REPO_ROOT / rel_path
        if not script.is_file():
            errors.append(f"[cli-smoke] missing entrypoint: {rel_path}")
            continue
        res = subprocess.run(
            [sys.executable, str(script), "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        if res.returncode != 0:
            errors.append(f"[cli-smoke] {rel_path} --help exited {res.returncode}: {res.stderr.strip()}")
    return errors


def main() -> int:
    """Run all integrity, syntax, eval, and CLI smoke checks."""
    skills = discover_skills(REPO_ROOT)
    print(f"Discovered {len(skills)} skills: {', '.join(s.name for s in skills)}")

    errors: list[str] = []
    errors.extend(check_frontmatter(skills))
    errors.extend(check_python_syntax(skills))
    errors.extend(check_evals(skills))
    errors.extend(check_reference_links(skills))
    errors.extend(check_cli_smoke())

    if errors:
        print("\nValidation FAILED:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("All skill integrity, syntax, eval, and CLI smoke checks PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
