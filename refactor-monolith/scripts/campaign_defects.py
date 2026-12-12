#!/usr/bin/env python3
"""Latent-defect recording and handoff hooks for refactor campaigns (split from campaign_manager)."""

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

try:
    from campaign_paths import get_repo_root
except ImportError:
    from .campaign_paths import get_repo_root

def _get_defect_catalog() -> Any:
    """Dynamically discover system-diagnostics defect_catalog module."""
    try:
        import defect_catalog
        return defect_catalog
    except ImportError:
        pass
    p = Path(__file__).resolve().parents[2] / "system-diagnostics" / "scripts"
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))
    try:
        import defect_catalog
        return defect_catalog
    except ImportError:
        return None

def _summarize_campaign_defects(target: Path) -> None:
    """Print handoff instructions for quarantined defects upon campaign completion."""
    root = get_repo_root(target)
    cat_file = root / ".diagnostics" / "defect_catalog.json"
    if not cat_file.is_file():
        return
    try:
        data = json.loads(cat_file.read_text(encoding="utf-8"))
        defects = [d for d in data.get("defects", []) if d.get("status") == "quarantined"]
        if not defects:
            return
        print(f"\n[Latent Defect Handoff] {len(defects)} quarantined defect(s) pending remediation in .diagnostics/defect_catalog.json:")
        for d in defects[:5]:
            trk = d.get("track", "tactical")
            flag = "--elevate" if trk == "architectural" else "--branch"
            print(f"  - {d.get('id')} [{trk}]: {d.get('message', '')} ({d.get('file')}:{d.get('line')})")
            print(f"    Action: python skills/system-diagnostics/scripts/diagnose.py scaffold-defect --id {d.get('id')} {flag}")
        if len(defects) > 5:
            print(f"  ... and {len(defects) - 5} more defect(s). See .diagnostics/defect_catalog.json.")
        print()
    except Exception:
        pass

def _save_defect_catalog(root: Path, defects: list[dict[str, Any]]) -> tuple[Path, Path]:
    """Persist defect catalog JSON and human-readable DEFECT_CATALOG.md."""
    try:
        from candidate_defect_scanner import save_defect_catalog
    except ImportError:
        from .candidate_defect_scanner import save_defect_catalog
    return save_defect_catalog(root, defects, mod_catalog=_get_defect_catalog())

def _run_candidate_defect_scan(target: Path, plan_p: str) -> None:
    """Scan candidate source files for latent defects, writing .diagnostics/ and linking in plan.md."""
    try:
        from candidate_defect_scanner import run_candidate_defect_scan
    except ImportError:
        from .candidate_defect_scanner import run_candidate_defect_scan
    run_candidate_defect_scan(target, plan_p, get_repo_root(target), mod_catalog=_get_defect_catalog())

def _parse_defect_payload(
    defect_data: dict[str, Any] | str, rule_id: str, file: str, line: int, message: str, target: Path
) -> dict[str, Any]:
    """Parse defect payload from JSON string, colon string, or dict."""
    if isinstance(defect_data, str) and defect_data.strip():
        if defect_data.strip().startswith("{"):
            try:
                return json.loads(defect_data)
            except Exception:
                return {}
        if ":" in defect_data:
            parts = defect_data.split(":", 3)
            return {
                "rule_id": parts[0] if len(parts) > 0 and parts[0] else (rule_id or "GENERIC_DEFECT"),
                "file": parts[1] if len(parts) > 1 and parts[1] else (file or str(target)),
                "line": int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else line,
                "message": parts[3] if len(parts) > 3 else (message or "Defect discovered during refactoring."),
            }
        return {
            "rule_id": rule_id or "GENERIC_DEFECT",
            "file": file or str(target),
            "line": line,
            "message": defect_data if defect_data != "GENERIC_DEFECT" else (message or "Defect discovered during refactoring."),
        }
    return dict(defect_data) if isinstance(defect_data, dict) else {}

def _build_final_defect_entry(
    entry: dict[str, Any],
    defect_count: int,
    rule_id: str,
    file: str,
    line: int,
    symbol: str,
    message: str,
    suggested_fix: str,
    severity: str,
    track: str,
    target: Path,
) -> tuple[str, dict[str, Any]]:
    """Build standardized defect record dictionary and deduplication fingerprint."""
    r_id = entry.get("rule_id") or rule_id or "GENERIC_DEFECT"
    f_path = str(entry.get("file") or file or target).replace("\\", "/")
    l_no = int(entry.get("line") or line or 1)
    sym = entry.get("symbol") or symbol or f_path
    msg = entry.get("message") or message or "Defect discovered during refactoring."
    d_id = entry.get("id") or f"DEFECT-{defect_count + 1:03d}"
    prefix = r_id.split("_")[0][:7].upper()
    h = hashlib.sha256(f"{r_id}:{sym}:{l_no}".encode("utf-8")).hexdigest()[:6]
    fp = entry.get("fingerprint") or f"DEF-{prefix}-{h}"

    final_entry = {
        "id": d_id, "fingerprint": fp, "rule_id": r_id, "category": entry.get("category", "BAD_LOGIC"),
        "severity": entry.get("severity") or severity or "MEDIUM", "track": entry.get("track") or track or "tactical",
        "file": f_path, "line": l_no, "symbol": sym, "message": msg,
        "suggested_fix": entry.get("suggested_fix") or suggested_fix or "Review and remediate under test verification.",
        "status": entry.get("status", "quarantined"),
    }
    return fp, final_entry

def record_campaign_defect(
    target: Path,
    defect_data: dict[str, Any] | str,
    rule_id: str = "",
    file: str = "",
    line: int = 1,
    symbol: str = "",
    message: str = "",
    suggested_fix: str = "",
    severity: str = "MEDIUM",
    track: str = "tactical",
) -> tuple[Path, dict[str, Any]]:
    """Record a discovered latent defect directly into <workspace>/.diagnostics/defect_catalog.json."""
    root = get_repo_root(target)
    mod = _get_defect_catalog()
    cat_file = root / ".diagnostics" / "defect_catalog.json"
    cat = mod.load_catalog(root) if mod else (json.loads(cat_file.read_text(encoding="utf-8")) if cat_file.is_file() else {"defects": []})
    defects = cat.get("defects", [])
    entry = _parse_defect_payload(defect_data, rule_id, file, line, message, target)
    fp, final_entry = _build_final_defect_entry(
        entry, len(defects), rule_id, file, line, symbol, message, suggested_fix, severity, track, target
    )
    for i, d in enumerate(defects):
        if d.get("fingerprint") == fp:
            final_entry["id"] = d.get("id", final_entry["id"])
            defects[i] = final_entry
            break
    else:
        defects.append(final_entry)

    json_path, _ = _save_defect_catalog(root, defects)
    print(f"[Campaign Hook] Recorded quarantined defect {final_entry['id']} ({final_entry['track']}) in .diagnostics/defect_catalog.json (zero changes to plan.md)")
    return json_path, final_entry
