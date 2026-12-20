#!/usr/bin/env python3
"""Proposal normalization and candidate deduplication/triage helpers for Frontier Architect."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_IGNORED_ITEMS = frozenset({"", "none", "n/a", "null"})
_STOP_WORDS = frozenset({
    "with", "from", "that", "this", "when", "into", "only", "must", "never", "always",
    "before", "after", "instead", "rather", "than", "also", "keep", "stay", "under", "files",
})


def clean_proposals(raw: Any) -> list[str]:
    """Normalize repeatable ``--proposal`` values, dropping placeholders and exact/near duplicates."""
    if not raw:
        return []
    seq = [raw] if isinstance(raw, str) else list(raw)
    cleaned: list[str] = []
    for item in seq:
        text = " ".join(str(item or "").split()).strip()
        if text and text.lower() not in _IGNORED_ITEMS:
            cleaned.append(text)
    return dedupe_near_identical(cleaned)


def collect_retro_proposals(entries: list[dict[str, Any]]) -> list[str]:
    """Collect deduplicated ``proposals`` across retrospective entries."""
    raw: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        vals = entry.get("proposals")
        if isinstance(vals, list):
            raw.extend(str(v) for v in vals)
        elif isinstance(vals, str):
            raw.append(vals)
    return clean_proposals(raw)


def _sig_tokens(raw: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9_]{3,}", raw.lower()) if t not in _STOP_WORDS}


def dedupe_near_identical(items: list[str], threshold: float = 0.75) -> list[str]:
    """Deduplicate exact-normalized and high-overlap bullets (Jaccard >= threshold), keeping first."""
    seen_norm: set[str] = set()
    seen_toks: list[set[str]] = []
    kept: list[str] = []
    for raw in items:
        norm = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
        if not norm or norm in seen_norm:
            continue
        toks = _sig_tokens(raw)
        if len(toks) >= 3 and any(len(toks & p) / len(toks | p) >= threshold for p in seen_toks if p):
            continue
        seen_norm.add(norm)
        seen_toks.append(toks)
        kept.append(raw)
    return kept


def _is_already_codified(raw: str, doc_lines: list[set[str]]) -> bool:
    """Return True if a candidate's identifiers or signal words already appear in a doc line."""
    ids = {t.lower() for t in re.findall(r"`([A-Za-z_][A-Za-z0-9_]{3,})(?:\(\))?`", raw)}
    ids |= {t.lower() for t in re.findall(r"\b([A-Za-z][a-z]+[A-Z][A-Za-z0-9]*|[a-z]+_[a-z0-9_]{3,})\b", raw)}
    sig = {t for t in re.findall(r"[a-z_][a-z0-9_]{3,}", raw.lower()) if t not in _STOP_WORDS}
    return (len(ids) >= 2 and any(len(ids & lt) >= 2 for lt in doc_lines)) or (
        len(sig) >= 4 and any(len(sig & lt) * 5 >= len(sig) * 3 for lt in doc_lines)
    )


def _triage_candidates(items: list[str], doc_paths: list[Path]) -> list[str]:
    """Deduplicate near-identical /learn candidates and filter out items already codified in AGENTS.md/SKILL.md."""
    doc_lines = [
        set(re.findall(r"[a-z_][a-z0-9_]{3,}", ln.lower()))
        for p in doc_paths if p.is_file()
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()
    ]
    return [raw for raw in dedupe_near_identical(items) if not _is_already_codified(raw, doc_lines)]


def triage_plan_candidates(root: Path, learns: list[str], skill_learns: list[str]) -> tuple[list[str], list[str]]:
    """Filter per-plan /learn candidates against AGENTS.md/.agents/rules/SKILL.md and drop noisy repeated-read warnings."""
    skill_md = Path(__file__).resolve().parents[1] / "SKILL.md"
    rules_dir = root / ".agents" / "rules"
    proj_docs = [root / "AGENTS.md", *(sorted(rules_dir.glob("*.md")) if rules_dir.is_dir() else ())]
    cleaned_skill = [x for x in skill_learns if not x.startswith("Transcript audit: repeated file reads")]
    return _triage_candidates(learns, proj_docs), _triage_candidates(cleaned_skill, [skill_md])
