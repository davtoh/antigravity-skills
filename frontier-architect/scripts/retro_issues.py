#!/usr/bin/env python3
"""Persistent escalated-issue, metric, and corrective ledger (`.frontier/retro_issues.json`)."""

import json
from pathlib import Path
from typing import Any

ISSUES_REL = Path(".frontier") / "retro_issues.json"
ACTIVE_STATUSES = ("open", "monitoring", "regressed")
DEFAULT_CLOSE_THRESHOLD = 2


def issues_path(root: Path) -> Path:
    """Return path to the workspace retrospective issues ledger."""
    return root / ISSUES_REL


def load_issues(root: Path) -> dict[str, Any]:
    """Load `.frontier/retro_issues.json` or return an empty schema-v1 structure."""
    p = issues_path(root)
    if not p.is_file():
        return {"schema_version": 1, "issues": {}}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("issues"), dict):
            return raw
    except (OSError, ValueError):
        pass
    return {"schema_version": 1, "issues": {}}


def save_issues(root: Path, data: dict[str, Any]) -> Path:
    """Persist the retrospective issues ledger with UTF-8 LF bytes."""
    p = issues_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    p.write_bytes(body.encode("utf-8"))
    return p


def _num(raw: str) -> int | float:
    return int(raw) if raw.isdigit() else float(raw)


def parse_metrics(tokens: list[str] | None) -> dict[str, dict[str, Any]]:
    """Parse ``tag=val`` or ``tag=val/total`` strings into metric dicts."""
    out: dict[str, dict[str, Any]] = {}
    for tok in tokens or []:
        if "=" not in tok:
            continue
        tag, rhs = (part.strip() for part in tok.split("=", 1))
        if not tag or not rhs:
            continue
        try:
            if "/" in rhs:
                v_s, t_s = rhs.split("/", 1)
                out[tag] = {"value": _num(v_s.strip()), "total": _num(t_s.strip())}
            else:
                out[tag] = {"value": _num(rhs)}
        except ValueError:
            continue
    return out


def _ensure_issue(issues: dict[str, Any], tag: str, date: str) -> dict[str, Any]:
    return issues.setdefault(tag, {
        "tag": tag, "status": "open", "first_seen": date, "last_seen": date,
        "occurrences": 0, "clean_streak": 0, "close_threshold": DEFAULT_CLOSE_THRESHOLD,
        "metric_history": [], "correctives": [],
    })


def sync_from_record(
    root: Path, entry: dict[str, Any], metrics: dict[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Update issue occurrences, clean streaks, regressions, and metric history from a retro record."""
    data = load_issues(root)
    issues = data["issues"]
    date = str(entry.get("date") or "")
    scope = str(entry.get("scope") or "")
    seen = {str(t).strip() for t in (entry.get("findings") or []) if str(t).strip()}
    metrics = metrics or {}

    for tag in sorted(seen):
        rec = _ensure_issue(issues, tag, date)
        prev = rec.get("status", "open")
        rec["occurrences"] = int(rec.get("occurrences") or 0) + 1
        rec["last_seen"] = date
        rec["clean_streak"] = 0
        rec["status"] = "regressed" if prev == "closed" else ("monitoring" if rec.get("correctives") else "open")
        pt = {"date": date, "scope": scope, **(metrics[tag] if tag in metrics else {"value": 1, "note": "observed"})}
        rec.setdefault("metric_history", []).append(pt)

    for tag, rec in issues.items():
        if tag in seen or rec.get("status") not in ACTIVE_STATUSES:
            continue
        rec["clean_streak"] = int(rec.get("clean_streak") or 0) + 1
        rec.setdefault("metric_history", []).append({"date": date, "scope": scope, "value": 0, "note": "clean"})
        threshold = int(rec.get("close_threshold") or DEFAULT_CLOSE_THRESHOLD)
        if rec["clean_streak"] >= threshold:
            rec["status"] = "closed"

    save_issues(root, data)
    return data


def record_corrective(
    root: Path, tag: str, action: str, date: str, scope: str = "", commit: str = "", files: list[str] | None = None
) -> dict[str, Any]:
    """Append a corrective action entry for ``tag`` and transition open/regressed issues to monitoring."""
    data = load_issues(root)
    rec = _ensure_issue(data["issues"], tag.strip(), date)
    corr = {"date": date, "scope": scope, "action": action.strip(), "commit": commit.strip(), "files": list(files or [])}
    rec.setdefault("correctives", []).append(corr)
    if rec.get("status") in ("open", "regressed"):
        rec["status"] = "monitoring"
    save_issues(root, data)
    return rec


def close_issue(root: Path, tag: str, note: str = "", force: bool = False) -> tuple[bool, str]:
    """Close an issue once clean_streak meets close_threshold (unless --force is passed)."""
    data = load_issues(root)
    rec = data["issues"].get(tag.strip())
    if not rec:
        return False, f"Tracked issue '{tag}' not found."
    streak = int(rec.get("clean_streak") or 0)
    threshold = int(rec.get("close_threshold") or DEFAULT_CLOSE_THRESHOLD)
    if streak < threshold and not force:
        return False, f"Refusing to close '{tag}': clean_streak={streak} < close_threshold={threshold} (pass --force to override)."
    rec["status"] = "closed"
    if note.strip():
        rec["close_note"] = note.strip()
    save_issues(root, data)
    return True, f"Closed '{tag}' (clean_streak={streak}/{threshold})."


def filter_issues(data: dict[str, Any], status: str = "active") -> list[dict[str, Any]]:
    """Filter tracked issues by status ('active', 'all', or a concrete status name)."""
    items = list((data.get("issues") or {}).values())
    if status == "active":
        items = [i for i in items if i.get("status") in ACTIVE_STATUSES]
    elif status != "all":
        items = [i for i in items if i.get("status") == status]
    return sorted(items, key=lambda x: (0 if x.get("status") == "regressed" else 1, -int(x.get("occurrences") or 0), x.get("tag", "")))


def format_issues_lines(items: list[dict[str, Any]]) -> list[str]:
    """Format compact single-line summaries of tracked issues for terminal output."""
    lines: list[str] = []
    for rec in items:
        streak = int(rec.get("clean_streak") or 0)
        thresh = int(rec.get("close_threshold") or DEFAULT_CLOSE_THRESHOLD)
        mh = rec.get("metric_history") or []
        last_m = mh[-1] if mh else {}
        val = f"{last_m['value']}/{last_m['total']}" if "total" in last_m else str(last_m.get("value", "-"))
        corrs = rec.get("correctives") or []
        last_c = f" | last_fix={corrs[-1]['action'][:50]}" if corrs else ""
        lines.append(
            f"  {rec.get('tag', '?'):<28} [{rec.get('status', '?'):<10}] occ={rec.get('occurrences', 0)} "
            f"streak={streak}/{thresh} metric={val} fixes={len(corrs)}{last_c}"
        )
    return lines
