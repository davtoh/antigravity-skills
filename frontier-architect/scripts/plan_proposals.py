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


_DISTINCT_ID_RE = re.compile(r"\b(?:\d{8}-\d{6}-[0-9a-f]{4,}|(?:OBS|TRC|DEFECT)-\d+)\b", re.IGNORECASE)
_CODE_ID_RE = re.compile(r"\b[a-z]+_[a-z0-9_]{2,}\b", re.IGNORECASE)


def _distinct_ids(raw: str) -> frozenset[str]:
    return frozenset(m.group(0).lower() for m in _DISTINCT_ID_RE.finditer(raw))


def _norm_words(raw: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9_]+", raw.lower()) if w not in _STOP_WORDS]


def _shares_code_phrase(words_a: list[str], words_b: list[str], width: int = 4) -> bool:
    if len(words_a) < width or len(words_b) < width:
        return False
    shingles_a = {tuple(words_a[i:i + width]) for i in range(len(words_a) - width + 1)}
    shingles_b = {tuple(words_b[i:i + width]) for i in range(len(words_b) - width + 1)}
    return any(any(_CODE_ID_RE.search(w) for w in sh) for sh in (shingles_a & shingles_b))


def _is_near_duplicate(
    raw_a: str,
    toks: set[str],
    words: list[str],
    ids: frozenset[str],
    prev: tuple[set[str], list[str], frozenset[str]],
    threshold: float,
    containment: float,
) -> bool:
    p_toks, p_words, p_ids = prev
    if ids and p_ids and ids != p_ids:
        return False
    if not p_toks:
        return False
    overlap = len(toks & p_toks)
    if overlap == 0:
        return False
    if overlap / len(toks | p_toks) >= threshold:
        return True
    min_len = min(len(toks), len(p_toks))
    if min_len >= 5 and (overlap / min_len) >= containment:
        return True
    return _shares_code_phrase(words, p_words)


def dedupe_near_identical(items: list[str], threshold: float = 0.75, containment: float = 0.75) -> list[str]:
    """Deduplicate exact-normalized and high-overlap bullets (Jaccard, containment, or shared code phrase), keeping first."""
    seen_norm: set[str] = set()
    seen: list[tuple[set[str], list[str], frozenset[str]]] = []
    kept: list[str] = []
    for raw in items:
        norm = re.sub(r"[^a-z0-9]+", " ", raw.lower()).strip()
        if not norm or norm in seen_norm:
            continue
        toks = _sig_tokens(raw)
        words = _norm_words(raw)
        ids = _distinct_ids(raw)
        if len(toks) >= 3 and any(_is_near_duplicate(raw, toks, words, ids, p, threshold, containment) for p in seen):
            continue
        seen_norm.add(norm)
        seen.append((toks, words, ids))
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
