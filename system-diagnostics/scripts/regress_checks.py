#!/usr/bin/env python3
"""Evidence checks for ``regress-audit``: eval parity, SKILL.md contract diff and budget delta.

Every finding is ``{id, check, skill, kind, severity, evidence: {file, line, ref}, detail}``. Skill-only checks on the
``generic`` profile return one ``status: "N/A"`` record, which the report must never count as a pass (D5).
"""

import ast
import hashlib
import json
import posixpath
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from function_length import code_lines
from regress_blobs import prefetch, show
from regress_refs import git

SOFT, HARD, FN_MAX = 350, 500, 40
_HEADING = re.compile(r"^#{1,4}\s+(.+?)\s*$")
_LINK = re.compile(r"\]\((?!https?:|mailto:|#)([^)#\s]+)")
_DOC_CMD = re.compile(r"`[^`\n]*?([\w.-]+\.py)\s+([a-z][a-z-]+)[^`\n]*`")
_PARSER = re.compile(r"""add_parser\(\s*["']([\w-]+)["']""")
_COUNTS = re.compile(r"\d+ -> \d+|\bis \d+ lines|^\d+ test")


def finding(check: str, skill: str, kind: str, severity: str, file: str, line: int, ref: str, detail: str) -> dict[str, Any]:
    """The id leaves out commits and counts, so it stays the same after a rebase or while a file keeps growing."""
    digest = hashlib.sha1(f"{check}|{skill}|{kind}|{file}|{_COUNTS.sub('', detail)}".encode()).hexdigest()[:6]
    return {
        "id": f"RA-{kind.upper()}-{digest}", "check": check, "skill": skill, "kind": kind, "severity": severity,
        "evidence": {"file": file, "line": line, "ref": ref}, "detail": detail,
    }


def not_applicable(check: str, reason: str) -> dict[str, Any]:
    return {"check": check, "status": "N/A", "reason": reason}


def _json(root: Path, sha: str, path: str) -> Any:
    raw = show(root, sha, path)
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


_ACTION_CHOICES = re.compile(r"""add_argument\(\s*["'](?:action|subcommand|cmd)["'][^)]*choices\s*=\s*[\[(]([^)\]]+)[\])]""", re.S)
_MODE_NAME = re.compile(r"^[a-z][\w-]*$")


def _loop_calls_add_parser(node: ast.For) -> bool:
    return any(isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and sub.func.attr == "add_parser" for sub in ast.walk(node))


def _loop_parser_names(text: str) -> list[tuple[str, int]]:
    """Extract literal first-element command names only from ``for`` loops whose body calls ``.add_parser()``."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    hits: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.For) and isinstance(node.iter, (ast.Tuple, ast.List)) and _loop_calls_add_parser(node)):
            continue
        for elt in node.iter.elts:
            first = elt.elts[0] if isinstance(elt, (ast.Tuple, ast.List)) and elt.elts else elt
            if isinstance(first, ast.Constant) and isinstance(first.value, str) and _MODE_NAME.match(first.value):
                hits.append((first.value, node.lineno))
    return hits


@lru_cache(maxsize=None)  # most files are the same in every commit that is searched
def _names_in(text: str) -> list[tuple[str, int]]:
    """Subcommand/action names: ``add_parser("x")``, ``for`` loops calling ``.add_parser()``, and positional action choices."""
    hits = [(m.group(1), text.count("\n", 0, m.start()) + 1) for m in _PARSER.finditer(text)]
    hits += _loop_parser_names(text)
    for m in _ACTION_CHOICES.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        hits += [(n, line) for n in re.findall(r"""["']([a-z][\w-]*)["']""", m.group(1))]
    return hits


@lru_cache(maxsize=None)  # a commit id never changes content
def parser_names(root: Path, sha: str) -> dict[str, tuple[str, int]]:
    """Every subcommand registered at ``sha`` -> ``(file, line)``; scans non-test files that call ``add_parser``."""
    rc, out = git(root, "grep", "-l", "-F", "add_parser(", sha, "--", "*.py")
    names: dict[str, tuple[str, int]] = {}
    files = [row.partition(":")[2] for row in out.splitlines()] if rc == 0 else []
    files = [f for f in files if "/tests/" not in f"/{f}" and not Path(f).name.startswith("test_")]
    prefetch(root, ((sha, f) for f in files))
    for file_ in files:
        for name, line in _names_in(show(root, sha, file_) or ""):
            names.setdefault(name, (file_, line))
    return names


def _eval_removed(skill: str, b: Any, h: Any, base: str, head: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    path = f"{skill}/evals/evals.json"
    head_by_id = {e.get("id"): e for e in (h or {}).get("evals", [])}
    for case in (b or {}).get("evals", []):
        now = head_by_id.get(case.get("id"))
        if now is None:
            out.append(finding("eval-parity", skill, "removed-eval", "high", path, 0, base, f"eval id {case.get('id')} removed"))
        elif len(now.get("expectations", [])) < len(case.get("expectations", [])):
            detail = f"eval id {case.get('id')} expectations {len(case['expectations'])} -> {len(now.get('expectations', []))}"
            out.append(finding("eval-parity", skill, "loosened-eval", "medium", path, 0, head, detail))
    return out


def _mode_mentioned(mode: str, corpus: str) -> bool:
    """Word-boundary match so short modes like ``run`` or ``ci`` do not falsely match ``running`` or ``specific``."""
    return bool(re.search(rf"(?<![a-z0-9_-]){re.escape(mode.lower())}(?![a-z0-9_-])", corpus))


def eval_parity(root: Path, base: str, head: str, skills: list[str], profile: str, new_modes: dict[str, list[str]]) -> list[dict[str, Any]]:
    """Per-skill eval findings: removed/loosened evals, shrunken trigger set, CLI modes with no eval coverage."""
    if profile != "skills":
        return [not_applicable("eval-parity", "generic profile: no SKILL.md/evals to compare")]
    out: list[dict[str, Any]] = []
    for skill in skills:
        evals_h = _json(root, head, f"{skill}/evals/evals.json")
        out += _eval_removed(skill, _json(root, base, f"{skill}/evals/evals.json"), evals_h, base, head)
        trig_b, trig_h = _json(root, base, f"{skill}/evals/trigger_eval.json"), _json(root, head, f"{skill}/evals/trigger_eval.json")
        if isinstance(trig_b, list) and isinstance(trig_h, list) and len(trig_h) < len(trig_b):
            detail = f"trigger_eval {len(trig_b)} -> {len(trig_h)} queries"
            out.append(finding("eval-parity", skill, "trigger-shrank", "medium", f"{skill}/evals/trigger_eval.json", 0, head, detail))
        corpus = json.dumps(evals_h or {}).lower()
        for mode in new_modes.get(skill, []):
            if not _mode_mentioned(mode, corpus):
                out.append(finding("eval-parity", skill, "uncovered-mode", "medium", f"{skill}/SKILL.md", 0, head, f"new CLI mode '{mode}' has no evals.json mention"))
    return out


def new_cli_modes(root: Path, base: str, head: str, skills: list[str]) -> dict[str, list[str]]:
    """Parser names present at ``head`` but not ``base``, attributed to the skill owning the defining file."""
    before, after = parser_names(root, base), parser_names(root, head)
    modes: dict[str, list[str]] = {}
    for name, (file_, _) in after.items():
        if name in before:
            continue
        owner = max((s for s in skills if file_.startswith(s + "/")), key=len, default=None)
        if owner:
            modes.setdefault(owner, []).append(name)
    return modes


def _headings(text: str) -> dict[str, int]:
    """Extract Markdown headings outside fenced code blocks (`` ``` `` / `` ~~~ ``)."""
    found: dict[str, int] = {}
    fence: tuple[str, int] | None = None
    for no, line in enumerate(text.splitlines(), 1):
        fm = re.match(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$", line)
        if fence is not None:
            if fm and fm.group(1)[0] == fence[0] and len(fm.group(1)) >= fence[1] and not fm.group(2).strip():
                fence = None
            continue
        if fm and (fm.group(1)[0] == "~" or "`" not in fm.group(2)):
            fence = (fm.group(1)[0], len(fm.group(1)))
            continue
        m = _HEADING.match(line)
        if m:
            found.setdefault(re.sub(r"\s+", " ", m.group(1)).lower(), no)
    return found


def _description(text: str) -> str:
    m = re.search(r"^description:\s*(.*?)(?=^\w[\w-]*:|^---)", text, re.M | re.S)
    return re.sub(r"\s+", " ", m.group(1)).strip().strip("\"'") if m else ""


def _contract_findings(skill: str, b_txt: str, h_txt: str, files_h: set[str], parsers_h: dict, parsers_b: dict, base: str, head: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    path, hh = f"{skill}/SKILL.md", _headings(h_txt)
    for title, line in _headings(b_txt).items():
        if title not in hh:
            out.append(finding("contract-diff", skill, "removed-gate", "high", path, line, base, f"heading '{title}' removed"))
    for no, text in enumerate(h_txt.splitlines(), 1):
        for target in _LINK.findall(text):
            if posixpath.normpath(posixpath.join(skill, target)) not in files_h:
                out.append(finding("contract-diff", skill, "dead-link", "medium", path, no, head, f"link '{target}' does not resolve"))
        for script, sub in _DOC_CMD.findall(text):
            if sub not in parsers_h and any(f.endswith("/" + script) or f == script for f in files_h):
                sev = "high" if sub in parsers_b else "medium"
                out.append(finding("contract-diff", skill, "missing-subcommand", sev, path, no, head, f"documented `{script} {sub}` has no parser"))
    if _description(b_txt) != _description(h_txt):
        out.append(finding("contract-diff", skill, "description-drift", "info", path, 1, head, "frontmatter description changed"))
    return out


def contract_diff(root: Path, base: str, head: str, skills: list[str], profile: str, head_files: list[str]) -> list[dict[str, Any]]:
    """SKILL.md contract findings for skills present at both refs (gate removed, dead link, missing subcommand, drift)."""
    if profile != "skills":
        return [not_applicable("contract-diff", "generic profile: no SKILL.md contract to diff")]
    files_h, parsers_h, parsers_b = set(head_files), parser_names(root, head), parser_names(root, base)
    out: list[dict[str, Any]] = []
    for skill in skills:
        b_txt, h_txt = show(root, base, f"{skill}/SKILL.md"), show(root, head, f"{skill}/SKILL.md")
        if b_txt is not None and h_txt is not None:
            out += _contract_findings(skill, b_txt, h_txt, files_h, parsers_h, parsers_b, base, head)
    return out


@lru_cache(maxsize=None)  # the base file is compared again with every commit that is searched
def _fn_lengths(src: str) -> dict[str, int]:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    return {n.name: code_lines(src, n) for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def budget_delta(root: Path, base: str, head: str, changed: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(rows, findings)``: signed line delta per changed ``.py`` file; threshold crossings and new long functions flagged."""
    rows: list[dict[str, Any]] = []
    found: list[dict[str, Any]] = []
    paths = sorted(p for p in changed if p.endswith(".py"))
    prefetch(root, ((sha, p) for p in paths for sha in (base, head)))
    for path in paths:
        b_src, h_src = show(root, base, path), show(root, head, path)
        if h_src is None:
            continue
        b_n, h_n = len((b_src or "").splitlines()), len(h_src.splitlines())
        rows.append({"file": path, "base": b_n, "head": h_n, "delta": h_n - b_n})
        for limit, sev in ((HARD, "high"), (SOFT, "medium")):
            if h_n > limit >= b_n or (b_src is None and h_n > limit):
                found.append(finding("budget-delta", "(repo)", f"crossed-{limit}", sev, path, h_n, head, f"{b_n} -> {h_n} lines (limit {limit})"))
                break
        before = _fn_lengths(b_src or "")
        for name, size in _fn_lengths(h_src).items():
            if size > FN_MAX and before.get(name, 0) <= FN_MAX:
                found.append(finding("budget-delta", "(repo)", "new-long-function", "medium", path, 0, head, f"{name}() is {size} lines (max {FN_MAX})"))
    rows.sort(key=lambda r: (-int(r["head"] > SOFT >= r["base"]), r["file"]))
    return rows, found
