"""SKILL.md frontmatter parsing and field validation helpers."""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # degrade gracefully: flat-key fallback parser (see _load_frontmatter)
    yaml = None

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
}


def _load_frontmatter(text: str) -> dict:
    """Parse frontmatter with PyYAML, or a flat top-level ``key: value`` fallback when it is not installed."""
    if yaml is not None:
        return yaml.safe_load(text)
    if not getattr(_load_frontmatter, "_warned", False):
        _load_frontmatter._warned = True  # type: ignore[attr-defined]
        print("[validate_skills] WARNING: PyYAML missing; using flat-key frontmatter fallback (pip install pyyaml)", file=sys.stderr)
    result: dict = {}
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not m:
            continue
        value = m.group(2).strip()
        if re.fullmatch(r"[>|][+-]?", value):  # block scalar: join the indented continuation lines
            body = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith((" ", "\t")):
                    break
                body.append(nxt.strip())
            value = " ".join(part for part in body if part)
        result[m.group(1)] = value.strip("\"'")
    return result


def _validate_frontmatter_fields(frontmatter: dict) -> str | None:
    """Check name, description, and compatibility constraints; return error or None."""
    name = frontmatter.get("name", "")
    if not isinstance(name, str):
        return f"Name must be a string, got {type(name).__name__}"
    name = name.strip()
    if name:
        if not re.match(r"^[a-z0-9-]+$", name):
            return f"Name '{name}' should be kebab-case"
        if name.startswith("-") or name.endswith("-") or "--" in name:
            return f"Name '{name}' cannot start/end with hyphen or contain '--'"
        if len(name) > 64:
            return f"Name is too long ({len(name)} > 64)"

    desc = frontmatter.get("description", "")
    if not isinstance(desc, str):
        return f"Description must be a string, got {type(desc).__name__}"
    desc = desc.strip()
    if "<" in desc or ">" in desc:
        return "Description cannot contain angle brackets (< or >)"
    if len(desc) > 1024:
        return f"Description is too long ({len(desc)} > 1024)"

    compat = frontmatter.get("compatibility", "")
    if compat:
        if not isinstance(compat, str):
            return f"Compatibility must be a string, got {type(compat).__name__}"
        if len(compat) > 500:
            return f"Compatibility is too long ({len(compat)} > 500)"
    return None


def validate_skill(skill_path: Path) -> tuple[bool, str]:
    """Validate SKILL.md frontmatter (name, description, allowed keys, length limits)."""
    skill_md = skill_path / "SKILL.md"
    if not skill_md.exists():
        return False, "SKILL.md not found"

    content = skill_md.read_text(encoding="utf-8").replace("\r\n", "\n")
    if not content.startswith("---"):
        return False, "No YAML frontmatter found"

    match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not match:
        return False, "Invalid frontmatter format"

    try:
        frontmatter = _load_frontmatter(match.group(1))
        if not isinstance(frontmatter, dict):
            return False, "Frontmatter must be a YAML dictionary"
    except Exception as exc:  # yaml.YAMLError when PyYAML is installed
        return False, f"Invalid YAML in frontmatter: {exc}"

    unexpected = set(frontmatter.keys()) - ALLOWED_FRONTMATTER_KEYS
    if unexpected:
        return False, f"Unexpected key(s) in SKILL.md frontmatter: {', '.join(sorted(unexpected))}"

    for req in ("name", "description"):
        if req not in frontmatter:
            return False, f"Missing '{req}' in frontmatter"

    err = _validate_frontmatter_fields(frontmatter)
    return (False, err) if err else (True, "Skill is valid!")
