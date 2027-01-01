#!/usr/bin/env python3
"""Extract, deduplicate, and cross-check candidate agent proposals from session transcripts.

Scans assistant response text for bullets under ``### Continuous Learning & Introspective Options``
plus explicit proposal/suggestion/follow-up/flag lines, deduplicates near-identical items, and
cross-checks ``.TODO/*.md`` plans and ``.frontier/LEARN_QUEUE.md`` to tag each item as
``unadopted``, ``in_plan``, or ``in_queue``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from transcript_io import _LOG_REL, _iter_steps

MAX_PROPOSALS_PER_SESSION = 15
MAX_PROPOSAL_LEN = 220

_INTROSPECTIVE_HEAD_RE = re.compile(r"^\s*#{2,3}\s+Continuous Learning\s*&\s*Introspective Options\b", re.I)
_NEXT_MILESTONE_HEAD_RE = re.compile(r"^\s*(?:#{1,4}\s+)?(?:\*\*)?next\s+milestones?\b", re.I)
_ANY_HEAD_RE = re.compile(r"^\s*#{1,3}\s+\S")
_FENCE_RE = re.compile(r"^\s*```")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.+)$")

_EXPLICIT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("proposal", re.compile(r"^(?:\*\*)?(?:proposal|proposed(?:\s+fix|\s+follow-?up|\s+improvement)?|candidate\s+proposal)(?:\*\*)?\s*[:\-—]\s*(.+)", re.I)),
    ("suggestion", re.compile(r"^(?:\*\*)?(?:suggestion|suggested(?:\s+follow-?up|\s+fix|\s+next\s+step)?|recommendation|recommended|consider|optional\s+next\s+step)(?:\*\*)?\s*[:\-—]\s*(.+)", re.I)),
    ("followup", re.compile(r"^(?:\*\*)?(?:follow-?ups?|deferred(?:\s+item|\s+to)?|backlog(?:\s+item)?|future\s+work|next\s+backlog|to\s+fix\s+later)(?:\*\*)?\s*[:\-—]\s*(.+)", re.I)),
    ("flag", re.compile(r"^(?:\*\*)?(?:flag|tooling\s+gap|tool\s+gap|latent\s+defect|gap\s+found|/learn`?\s+candidate[^:]*)(?:\*\*)?\s*[:\-—]\s*(.+)", re.I)),
)
_INLINE_SKIP_RE = re.compile(
    r"^(?:none|n/a|null|commit\s+reminder|introspective\s+options|suggested\s+commit|ready\s+prompt|"
    r"retrospective\s+logged|next\s+(?:steps?|milestones?)|"
    r"(?:(?:a\s+)?better(?:\s+approach)?|options|transcript\s+audit|retrospective|root\s+cause\s+logged|tool\s+gap\s+logged)(?=\s*[:\u2014-])|"
    r"review\s+`?\.frontier/|verified|not\s+verified|(?:what\s+)?went\s+(?:well|wrong)|token\s+(?:efficiency\s+)?grade|tri)\b",
    re.I,
)
_SELF_ECHO_RE = re.compile(r"^(?:transcript\s+audit|retrospective|root\s+cause\s+logged|tool\s+gap\s+logged)\s*[:\u2014-]", re.I)
_MD_LABEL_PREFIX_RE = re.compile(r"^(?:[a-z0-9 /_-]{1,35})\s*[:\u2014-]\s*", re.I)
_REGISTERED_RE = re.compile(r"^backlog(?:\s+item)?\s*[:\u2014-]\s*\S+\s+(?:is|was)\s+(?:now\s+|already\s+)?registered\b")  # "<slug> is registered": a status
_BOILERPLATE_PHRASES = (
    "commit reminder", "paste the `suggested commit`", "never run `git commit`",
    "review `.frontier/plans/", "continuous learning & introspective options",
)
_CLOSING_HYGIENE_RE = re.compile(r"\bnew\s+conversation\s*\(\+\)|(?:^|[\s(*])/compact\b", re.I)
_STOP_WORDS = frozenset(
    "the and for with from that this when into only must never always before after instead rather than also "
    "keep stay under files file will should could would have has are was were not but can may your our all any "
    "one use add run via per each more some such been being".split()
)
_ID_RE = re.compile(r"`([A-Za-z0-9_./-]{4,})`|\b([A-Za-z][a-z]+[A-Z][A-Za-z0-9]*|[a-z]+_[a-z0-9_]{3,}|[a-z0-9_-]+\.(?:py|md|ts|js|json|yaml|yml))\b")
_WORD_RE = re.compile(r"[a-z0-9_]{3,}")


def _strip_md_lead(text: str) -> str:
    """Clean markdown wrappers, extra spaces, and trailing punctuation noise."""
    cleaned = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", text.strip())
    cleaned = " ".join(cleaned.split())
    return cleaned[:MAX_PROPOSAL_LEN].rstrip()


def _strip_label(text: str) -> str:
    stripped = text.strip()
    for _, pattern in _EXPLICIT_PATTERNS:
        if m := pattern.match(stripped):
            return m.group(1).strip()
    return stripped


def _normalize_fp(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _strip_label(text).lower()).strip()


def _sig_tokens(text: str) -> set[str]:
    return {t for t in _WORD_RE.findall(_strip_label(text).lower()) if t not in _STOP_WORDS}


def _extract_ids(text: str) -> set[str]:
    return {tok for g1, g2 in _ID_RE.findall(text) if len(tok := (g1 or g2).lower().strip("./")) >= 4}


def _is_boilerplate(cleaned: str) -> bool:
    low = re.sub(r"[*_`]+", "", cleaned).strip().lower()
    unlabeled = re.sub(r"[*_`]+", "", _strip_label(cleaned)).strip().lower()
    stripped_prefix = _MD_LABEL_PREFIX_RE.sub("", low).strip()
    if (
        len(low) < 12 or _INLINE_SKIP_RE.match(low)
        or _SELF_ECHO_RE.match(low) or _SELF_ECHO_RE.match(unlabeled) or _SELF_ECHO_RE.match(stripped_prefix)
        or _REGISTERED_RE.match(low) or _CLOSING_HYGIENE_RE.search(low)
    ):
        return True
    raw_low = cleaned.lower()
    return any(p in raw_low for p in _BOILERPLATE_PHRASES)


def _match_explicit(line: str) -> tuple[str, str] | None:
    stripped = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", line).strip()
    if not stripped or stripped.startswith("|") or stripped.startswith(">"):
        return None
    for kind, pattern in _EXPLICIT_PATTERNS:
        m = pattern.match(stripped)
        if m and m.group(1).strip():
            return kind, _strip_md_lead(stripped)
    return None


def extract_proposals_from_text(text: str, step_idx: int = 0) -> list[dict[str, Any]]:
    """Extract candidate proposal items from a single assistant markdown message."""
    if not text:
        return []
    items: list[dict[str, Any]] = []
    in_fence = in_introspective = False
    for raw_line in text.splitlines():
        if _FENCE_RE.match(raw_line):
            in_fence = not in_fence; continue
        if in_fence:
            continue
        if _INTROSPECTIVE_HEAD_RE.match(raw_line):
            in_introspective = True; continue
        if in_introspective and (_ANY_HEAD_RE.match(raw_line) or _NEXT_MILESTONE_HEAD_RE.match(raw_line)):
            in_introspective = False
        bullet_m = _BULLET_RE.match(raw_line)
        if in_introspective and bullet_m:
            cleaned = _strip_md_lead(bullet_m.group(1))
            if not _is_boilerplate(cleaned):
                explicit = _match_explicit(cleaned)
                items.append({"text": cleaned, "kind": explicit[0] if explicit else "introspective", "step": step_idx, "status": "unadopted"})
        elif (hit := _match_explicit(raw_line)) and not _is_boilerplate(hit[1]):
            items.append({"text": hit[1], "kind": hit[0], "step": step_idx, "status": "unadopted"})
    return dedupe_proposals(items)


def dedupe_proposals(items: list[dict[str, Any]], threshold: float = 0.72) -> list[dict[str, Any]]:
    """Deduplicate exact-normalized and high-overlap proposals, preserving first occurrence."""
    seen_fp: set[str] = set()
    seen_toks: list[set[str]] = []
    kept: list[dict[str, Any]] = []
    for item in items:
        text = str(item.get("text") or "").strip()
        fp = _normalize_fp(text)
        if not fp or fp in seen_fp:
            continue
        toks = _sig_tokens(text)
        if len(toks) >= 3 and any(len(toks & prev) / len(toks | prev) >= threshold for prev in seen_toks if prev):
            continue
        seen_fp.add(fp)
        seen_toks.append(toks)
        kept.append({
            "text": text[:MAX_PROPOSAL_LEN],
            "kind": str(item.get("kind") or "proposal"),
            "step": int(item.get("step") or 0),
            "status": str(item.get("status") or "unadopted"),
        })
        if len(kept) >= MAX_PROPOSALS_PER_SESSION:
            break
    return kept


def _load_corpus_lines(paths: list[Path]) -> list[tuple[str, set[str], set[str]]]:
    entries: list[tuple[str, set[str], set[str]]] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        except OSError:
            continue
        entries += [(_normalize_fp(s), _extract_ids(s), _sig_tokens(s)) for ln in text.splitlines() if len(s := ln.strip()) >= 6]
    return entries


def collect_plan_and_queue_corpus(root: Path | None) -> tuple[list[tuple[str, set[str], set[str]]], list[tuple[str, set[str], set[str]]]]:
    """Load normalized lines from ``.TODO/*.md`` plans and ``.frontier/LEARN_QUEUE.md``."""
    if not root or not root.is_dir():
        return [], []
    todo = root / ".TODO"
    plan_paths = [p for f in (todo, todo / "archive") if f.is_dir() for p in sorted(f.glob("*.md")) if not p.stem.startswith("learning_proposal")]
    return _load_corpus_lines(plan_paths), _load_corpus_lines([root / ".frontier" / "LEARN_QUEUE.md"])


def _matches_corpus(text: str, corpus: list[tuple[str, set[str], set[str]]]) -> bool:
    if not corpus:
        return False
    fp = _normalize_fp(text)
    ids = _extract_ids(text)
    toks = _sig_tokens(text)
    for line_fp, line_ids, line_toks in corpus:
        if len(fp) >= 18 and fp in line_fp:
            return True
        if len(ids) >= 2 and len(ids & line_ids) >= 2:
            return True
        if toks:
            shared = len(toks & line_toks)
            if (len(toks) >= 3 and shared >= 3 and shared * 5 >= len(toks) * 3) or (len(toks) <= 2 and shared == len(toks)):
                return True
            if len(line_toks) >= 5 and shared >= 4 and shared * 4 >= len(line_toks) * 3:
                return True
    return False


def _status_for(text: str, plan_corpus: list[tuple[str, set[str], set[str]]], queue_corpus: list[tuple[str, set[str], set[str]]]) -> str:
    return "in_plan" if _matches_corpus(text, plan_corpus) else ("in_queue" if _matches_corpus(text, queue_corpus) else "unadopted")


def tag_proposals(items: list[dict[str, Any]], root: Path | None) -> list[dict[str, Any]]:
    """Deduplicate and tag each proposal as ``in_plan``, ``in_queue``, or ``unadopted``."""
    deduped = dedupe_proposals(items)
    if not deduped or root is None:
        return deduped
    plan_corpus, queue_corpus = collect_plan_and_queue_corpus(root)
    for item in deduped:
        item["status"] = _status_for(item["text"], plan_corpus, queue_corpus)
    return deduped


def _extract_from_antigravity(log_path: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for idx, step in enumerate(_iter_steps(log_path)):
        if step.get("type") == "PLANNER_RESPONSE" and (content := step.get("content") or ""):
            found.extend(extract_proposals_from_text(str(content), idx))
    return dedupe_proposals(found)


def _extract_from_claude(log_path: Path) -> list[dict[str, Any]]:
    from transcript_claude import iter_records  # lazy: avoids import cycle
    found: list[dict[str, Any]] = []
    idx = 0
    for rec in iter_records(log_path):
        if rec.get("type") != "assistant":
            continue
        msg = rec.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content if isinstance(content, list) else [])
        for blk in blocks:
            if isinstance(blk, dict) and blk.get("type") == "text" and blk.get("text"):
                found.extend(extract_proposals_from_text(str(blk["text"]), idx))
                idx += 1
            elif isinstance(blk, dict) and blk.get("type") == "tool_use":
                idx += 1
    return dedupe_proposals(found)


def attach(rows: list[dict[str, Any]], root: Path | None, brain: Path, claude_dir: Path | None = None) -> None:
    """Populate and cross-check ``row['proposals']`` for each readable session row."""
    import transcript_sources as src
    plan_corpus, queue_corpus = collect_plan_and_queue_corpus(root)
    cdir = claude_dir or src.default_claude_dir()
    for row in rows:
        if row.get("missing"):
            continue
        items = list(row.get("proposals") or [])
        if not items:
            if row.get("vendor") == "claude":
                found = src.find_claude_sessions(str(row.get("session_id") or row["cid"]), cdir)
                items = _extract_from_claude(found[0]) if len(found) == 1 else []
            else:
                log_p = brain / str(row["cid"]) / _LOG_REL
                items = _extract_from_antigravity(log_p) if log_p.is_file() else []
        deduped = dedupe_proposals(items)
        if not deduped:
            continue
        for item in deduped:
            item["status"] = _status_for(item["text"], plan_corpus, queue_corpus)
        row["proposals"] = deduped


def append_proposal_notes(row: dict[str, Any], cid8: str, notes: list[str]) -> None:
    """Append concise ``PROPOSALS`` lines when a row has unadopted proposals."""
    props = row.get("proposals") or []
    unadopted = [p for p in props if p.get("status", "unadopted") == "unadopted"]
    if not unadopted:
        return
    notes.append(f"- PROPOSALS {cid8}: {len(unadopted)} unadopted ({len(props)} total)")
    for p in unadopted[:5]:
        notes.append(f"  - [{p.get('kind', 'proposal')}] step {p.get('step', 0)}: {p.get('text', '')[:160]}")
