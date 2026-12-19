#!/usr/bin/env python3
"""Transcript telemetry access for plan digests/retrospectives, routed by vendor (Antigravity or Claude).

Extracted from ``plan_digest.py`` (which re-exports these names, so existing imports and patches keep
working). Needs the sibling ``system-diagnostics`` scripts; returns ``None``/empty in standalone mode.
Antigravity ids behave exactly as before; Claude session ids (full or 8+ char prefix) are resolved by
``transcript_router`` (decision D2: explicit ``TRANSCRIPT_VENDOR`` > where the id is found > gemini).
"""

from datetime import datetime
from pathlib import Path
from typing import Any
import json
import re
import sys

_SCRIPTS_DIR = Path(__file__).resolve().parent
_LOG_REL = Path(".system_generated") / "logs" / "transcript.jsonl"
_ABS_PATH_RE = re.compile(r"(?:^|[\s\"'])(?:/[a-z0-9_.-]+/|[a-z]:/)")


def _load_auditor(brain_dir: str | None = None) -> tuple[Any, Path] | None:
    """Load transcript_auditor and resolved brain dir, else None in standalone mode."""
    sibling = _SCRIPTS_DIR.parent.parent / "system-diagnostics" / "scripts"
    for candidate in (_SCRIPTS_DIR, sibling):
        if (candidate / "transcript_auditor.py").is_file():
            if str(candidate) not in sys.path:
                sys.path.insert(0, str(candidate))
            import transcript_auditor
            return transcript_auditor, (Path(brain_dir) if brain_dir else transcript_auditor.default_brain_dir())
    return None


def _claude_session_id(cid: str) -> str | None:
    """Full id when ``cid`` names exactly one Claude session (needs the system-diagnostics scripts)."""
    try:
        from transcript_sources import default_claude_dir, find_claude_sessions
    except ImportError:
        return None
    hits = find_claude_sessions(cid, default_claude_dir())
    return hits[0].stem if len(hits) == 1 else None


def _resolve_one_cid(brain: Path, cid: str) -> str:
    """Resolve an exact or unique prefix id: Antigravity (6+ chars) in ``brain``, else Claude (8+ chars)."""
    if (brain / cid / _LOG_REL).is_file():
        return cid
    low = cid.lower()
    hits = [d.name for d in brain.iterdir() if d.is_dir() and d.name.lower().startswith(low) and (d / _LOG_REL).is_file()] if len(cid) >= 6 and brain.is_dir() else []
    return hits[0] if len(hits) == 1 else (_claude_session_id(cid) or cid)


def vendor_audit(ta: Any, brain: Path, cid: str) -> dict[str, Any]:
    """Audit one resolved id for either vendor; an ambiguous vendor yields a labeled missing row."""
    try:
        from transcript_router import audit
        return audit(cid, "auto", brain)
    except ImportError:
        return ta.audit_conversation(brain, cid)
    except ValueError as exc:
        return {"cid": cid, "missing": True, "error": str(exc)}


def audit_single_cid(cid: str, brain_dir: str | None = None) -> dict[str, Any] | None:
    """Audit one session ID (exact or unique prefix), or None if unavailable/missing."""
    loaded = _load_auditor(brain_dir)
    if not loaded:
        return None
    row = vendor_audit(loaded[0], loaded[1], _resolve_one_cid(loaded[1], cid))
    return None if not row or row.get("missing") else row


def _dedupe_cids(cids: list[str], brain: Path | None = None) -> list[str]:
    """Resolve and deduplicate CIDs case-insensitively, dropping >=6-char prefixes of longer CIDs."""
    res = [_resolve_one_cid(brain, str(c).strip()) if brain else str(c).strip() for c in cids if c and str(c).strip()]
    kept = [c for c in res if not any(len(c) >= 6 and o.lower() != c.lower() and o.lower().startswith(c.lower()) for o in res)]
    return list({c.lower(): c for c in reversed(kept)}.values())[::-1]


def _transcript_rows(cids: list[str] | None, brain_dir: str | None) -> list[dict[str, Any]] | None:
    """Optional telemetry; returns None when system-diagnostics is unavailable (standalone mode)."""
    if not cids:
        return []
    loaded = _load_auditor(brain_dir)
    if not loaded:
        return None
    return [vendor_audit(loaded[0], loaded[1], c) for c in _dedupe_cids(cids, loaded[1])]


def norm_transcript_text(text: str) -> str:
    """Lowercase text with escaped backslashes normalized to forward slashes."""
    return text.replace("\\\\", "/").replace("\\", "/").lower()


def text_has_abs_paths(text_low: str) -> bool:
    """True when normalized transcript text contains POSIX or Windows absolute paths."""
    return bool(_ABS_PATH_RE.search(text_low))


def session_ledger_cid(root: Path | None, slug: str, milestone: Any) -> str | None:
    """Return the unique session_id in ``.frontier/sessions.jsonl`` for ``(slug, milestone)``."""
    if not root or not slug:
        return None
    path = root / ".frontier" / "sessions.jsonl"
    if not path.is_file():
        return None
    hits: set[str] = set()
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(raw)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("plan") == slug and row.get("milestone") == milestone:
            if sid := str(row.get("session_id") or "").strip():
                hits.add(sid)
    return next(iter(hits)) if len(hits) == 1 else None


def pick_timestamp_cid(
    dt: datetime, idx_rows: list[dict[str, Any]], slug: str = "", root: Path | None = None,
) -> str | None:
    """Pick closest session within 600s, prioritizing slug match, then workspace root, then pathless."""
    root_low = root.resolve().as_posix().lower() if root else ""
    slug_low = (slug or "").lower()
    tiers: dict[int, list[tuple[float, str]]] = {0: [], 1: [], 2: []}
    for r in idx_rows:
        if not (r.get("first") and r.get("last")):
            continue
        delta = 0.0 if r["first"] <= dt <= r["last"] else min(abs((dt - r["first"]).total_seconds()), abs((dt - r["last"]).total_seconds()))
        if delta > 600.0:
            continue
        text_low = r.get("text_low") or norm_transcript_text(r.get("cmds") or "")
        if slug_low and slug_low in text_low:
            tiers[0].append((delta, r["cid"]))
        elif root_low and root_low in text_low:
            tiers[1].append((delta, r["cid"]))
        elif not root_low or not r.get("has_abs_paths"):
            tiers[2].append((delta, r["cid"]))
    for tier in (0, 1, 2):
        if tiers[tier]:
            return min(tiers[tier])[1]
    return None


def find_foreign_cids(root: Path, slug: str, cids: list[str], brain_dir: str | None = None) -> set[str]:
    """Return lowercase CIDs whose transcript logs contain abs paths matching neither ``root`` nor ``slug``."""
    if not cids or not (loaded := _load_auditor(brain_dir)):
        return set()
    _ta, brain = loaded
    root_low = root.resolve().as_posix().lower()
    slug_low = (slug or "").lower()
    foreign: set[str] = set()
    for cid in cids:
        full = _resolve_one_cid(brain, cid)
        log = brain / full / _LOG_REL
        if not log.is_file():
            continue
        try:
            blob = norm_transcript_text(log.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if text_has_abs_paths(blob) and (not root_low or root_low not in blob) and (not slug_low or slug_low not in blob):
            foreign.add(cid.lower())
            foreign.add(full.lower())
    return foreign
