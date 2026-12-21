#!/usr/bin/env python3
"""Leak guard core: find client data (home paths, internal hosts, private terms) in text, never echoing a private term.

Two rule lists:

* Generic rules (``G1``..): absolute home-directory paths (macOS, Linux, Windows), paths under a personal workspace
  folder in the home directory (``~/work/<repo>`` with a real name) and internal hostnames (``*.int.*``, ``*.internal``, ``*.corp``).
  They ship with the tool, so a GitHub run with no private list still applies them.
* Private rules: env ``FRONTIER_PRIVATE_TERMS`` (comma-separated) and the git-ignored ``.diagnostics/private_terms.txt``
  (one per line, ``#`` comments). A plain word matches case-insensitively as a whole word; a line holding a regex
  metacharacter is compiled as a regex. A line starting with ``!`` is an allow entry: a hit that lies inside an allow
  match is dropped (``!<term>/heavy`` keeps a fixed phrase while the bare term stays blocked).

A private rule is reported by where it is defined (``FRONTIER_PRIVATE_TERMS#2``, ``private_terms.txt:4``), never by
its text. Git plumbing and the CLI live in ``leak_scan.py``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator

ENV_VAR = "FRONTIER_PRIVATE_TERMS"
TERMS_FILE = Path(".diagnostics") / "private_terms.txt"
_META = set("\\^$*+?{}[]|()")
_PLACEHOLDER_USERS = (r"(?i:me|you|user|username|name|someone|example|runner|runneradmin|alice|bob|jane|john|demo|foo|bar|dev|test"
                      r"|shared|public|default)(?![\w.-])")
_START = r"(?:(?<![\w.:/\\-])|(?<=file://))"
_GENERIC = (
    ("home path (macOS)", _START + r"/Users/(?!" + _PLACEHOLDER_USERS + r")[A-Za-z0-9._-]+"),
    ("home path (Linux)", _START + r"/home/(?!" + _PLACEHOLDER_USERS + r")[A-Za-z0-9._-]+"),
    ("home path (Windows)", r"\b[A-Za-z]:(?:\\\\|\\|/)Users(?:\\\\|\\|/)(?!" + _PLACEHOLDER_USERS + r")[A-Za-z0-9._-]+"),
    ("personal workspace path", r"(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%)[/\\](?:work|workspace|projects|src|code|dev|repos|git)[/\\][\w.-]+"),
    ("internal hostname (*.int.*)", r"(?<![\w.])(?:[a-z0-9-]+\.)+int\.(?:[a-z0-9-]+\.)+[a-z]{2,}\b"),
    ("internal hostname (*.internal, *.corp)", r"(?<![\w.])(?:[a-z0-9-]+\.){2,}(?:internal|corp)\b"),
)
_GENERIC_ALLOW = (r"\b(?:host|gateway)\.docker\.internal\b", r"(?<![\w.])(?:[a-z0-9-]+\.)*example(?:\.[a-z0-9-]+)+")


@dataclass(frozen=True)
class Rule:
    rid: str
    label: str
    pattern: re.Pattern[str]
    private: bool = False


@dataclass(frozen=True)
class Hit:
    where: str
    rule: str
    label: str

    def render(self) -> str:
        return f"{self.where}  rule {self.rule} ({self.label})"

    def as_dict(self) -> dict[str, str]:
        return {"where": self.where, "rule": self.rule, "label": self.label}


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...]
    allows: tuple[re.Pattern[str], ...]
    private_count: int = 0

    def summary(self) -> str:
        generic = len(self.rules) - self.private_count
        if not self.private_count:
            return f"{generic} generic rules, no private terms loaded (generic patterns only)"
        return f"{generic} generic rules, {self.private_count} private terms, {len(self.allows) - len(_GENERIC_ALLOW)} allow entries"


def compile_term(text: str) -> re.Pattern[str]:
    """A plain word becomes a case-insensitive whole-word literal; text with a regex metacharacter is a regex."""
    if any(ch in _META for ch in text):
        return re.compile(text, re.IGNORECASE)
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(text) + r"(?![A-Za-z0-9])", re.IGNORECASE)


def _entries(root: Path, env: dict[str, str] | None) -> Iterator[tuple[str, str]]:
    """``(rule id, raw text)`` for every private entry: env items first, then file lines (ids are where they live)."""
    environ = os.environ if env is None else env
    for idx, item in enumerate(environ.get(ENV_VAR, "").split(","), 1):
        if item.strip():
            yield f"{ENV_VAR}#{idx}", item.strip()
    path = root / TERMS_FILE
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    for num, line in enumerate(lines, 1):
        text = line.strip()
        if text and not text.startswith("#"):
            yield f"{TERMS_FILE.name}:{num}", text


def load_rules(root: Path, env: dict[str, str] | None = None) -> RuleSet:
    """Generic rules plus the private list of ``root``. Raises ``ValueError`` naming the bad entry's id, not its text."""
    rules = [Rule(f"G{i}", label, re.compile(rx)) for i, (label, rx) in enumerate(_GENERIC, 1)]
    allows = [re.compile(rx, re.IGNORECASE) for rx in _GENERIC_ALLOW]
    private = 0
    for rid, text in _entries(root, env):
        is_allow = text.startswith("!")
        try:
            pattern = compile_term(text[1:].strip() if is_allow else text)
        except re.error:
            raise ValueError(f"private entry {rid} is not a valid regex") from None
        if is_allow:
            allows.append(pattern)
        else:
            rules.append(Rule(rid, "private term", pattern, private=True))
            private += 1
    return RuleSet(tuple(rules), tuple(allows), private)


def _allowed(span: tuple[int, int], line: str, allows: Iterable[re.Pattern[str]]) -> bool:
    return any(m.start() <= span[0] and span[1] <= m.end() for rx in allows for m in rx.finditer(line))


def scan_line(line: str, ruleset: RuleSet) -> list[Rule]:
    """Rules with at least one hit on ``line`` that no allow entry covers (one entry per rule)."""
    found = []
    for rule in ruleset.rules:
        if any(not _allowed(m.span(), line, ruleset.allows) for m in rule.pattern.finditer(line)):
            found.append(rule)
    return found


def find_matches(line: str, ruleset: RuleSet) -> list[tuple[Rule, str]]:
    """``(rule, matched text)`` for each hit on ``line`` that no allow entry covers (for building a scrub list)."""
    return [(rule, m.group(0)) for rule in ruleset.rules for m in rule.pattern.finditer(line)
            if m.group(0) and not _allowed(m.span(), line, ruleset.allows)]


def mask(text: str, ruleset: RuleSet) -> str:
    """``text`` with every private-term match replaced by ``***`` (a location such as a file path must not echo one)."""
    for rule in ruleset.rules:
        if rule.private:
            text = rule.pattern.sub("***", text)
    return text


def scan_lines(lines: Iterable[tuple[str, str]], ruleset: RuleSet) -> list[Hit]:
    """Hits for ``(where, line text)`` pairs, in input order; private terms in ``where`` are masked."""
    return [Hit(mask(where, ruleset), rule.rid, rule.label) for where, line in lines for rule in scan_line(line, ruleset)]


def scan_text(text: str, label: str, ruleset: RuleSet) -> list[Hit]:
    """Hits in a block of text, reported as ``<label>:<line>``."""
    return scan_lines(((f"{label}:{n}", ln) for n, ln in enumerate(text.splitlines(), 1)), ruleset)


def scan_path_name(path: str, ruleset: RuleSet) -> list[Hit]:
    """Private terms in a file's own path (a client name in a file name leaks as much as one in its text)."""
    private = RuleSet(tuple(r for r in ruleset.rules if r.private), ruleset.allows, ruleset.private_count)
    return scan_lines([(f"{path} (path)", path)], private)
