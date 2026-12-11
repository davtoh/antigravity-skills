#!/usr/bin/env python3
"""Portable ledger export: mirror ``.frontier/`` plan state into tracked ``.TODO/ledger/*.json``.

Schema and strip rules: ``references/ledger-export-contract.md``. Deterministic, SHA-free, never raises.
"""

from pathlib import Path
from typing import Any
import json
import re
import sys

SCHEMA = 1
LEDGER_DIR = ".TODO/ledger"
_STRIP_KEYS = {"timestamp", "updated_at", "created", "closed", "commit_sha", "cid"}
_ABS_RE = re.compile(r"^(?:/|~|[A-Za-z]:[\\/])")


def _warn(msg: str) -> None:
    print(f"[plan_ledger_export] WARNING: {msg}", file=sys.stderr)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return None
    except ValueError:
        _warn(f"malformed JSON skipped: {path.name}")
        return None


def strip(value: Any) -> Any:
    """Recursively drop timestamps, SHAs, machine ids, ``pending:`` markers and absolute paths."""
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if k not in _STRIP_KEYS and not k.endswith("_sha")}
    if isinstance(value, list):
        return [strip(v) for v in value if not (isinstance(v, str) and (_ABS_RE.match(v) or v.startswith("pending")))]
    return None if isinstance(value, str) and (_ABS_RE.match(value) or value.startswith("pending:")) else value


def render(doc: dict[str, Any]) -> str:
    """Deterministic serialization: sorted keys, LF, trailing newline."""
    return json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def write_if_changed(path: Path, doc: dict[str, Any]) -> bool:
    """Write ``doc`` only when the bytes differ. Returns True when a write happened."""
    data = render(doc).encode("utf-8")
    try:
        if path.is_file() and path.read_bytes() == data:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError as exc:
        _warn(f"cannot write {path.name}: {exc}")
        return False
    return True


def build_plan_doc(root: Path, slug: str) -> dict[str, Any] | None:
    """Assemble the export document for one plan from its local ledger, or None when absent."""
    pdir = root / ".frontier" / "plans" / slug
    state = _read_json(pdir / "state.json")
    if not isinstance(state, dict):
        return None
    retros = _read_json(pdir / "retrospectives.json")
    retros = retros if isinstance(retros, list) else []
    doc: dict[str, Any] = {
        "schema": SCHEMA, "slug": slug, "title": state.get("title"), "plan_path": state.get("plan_path"),
        "status": state.get("status"), "milestones": {}, "retrospectives": {},
        "learn": {"project": [], "skill": [], "tool_gaps": []},
    }
    if isinstance(state.get("parent_plan"), dict):
        doc["parent"] = {"slug": state["parent_plan"].get("slug"), "milestone": state["parent_plan"].get("milestone")}
    for m in state.get("milestones", []):
        doc["milestones"][f"{slug}#{m.get('index')}"] = strip({k: m.get(k) for k in ("title", "status", "total_tasks", "completed_tasks")})
    for r in retros:  # later entry wins per key
        if isinstance(r, dict) and r.get("milestone_index") is not None:
            doc["retrospectives"][f"{slug}#{r['milestone_index']}"] = strip(r)
    for r in retros:
        for dst, src in (("project", "learn_candidates"), ("skill", "skill_learn_candidates"), ("tool_gaps", "tool_gaps")):
            doc["learn"][dst] += [x for x in (r.get(src) or []) if isinstance(x, str) and x not in doc["learn"][dst]]
    return strip(doc)


def build_global_doc(root: Path) -> dict[str, Any]:
    """SPIKE specs/verdicts and folded /learn text."""
    spikes = []
    for sp in sorted((root / ".frontier" / "spikes").glob("*/state.json")):
        if isinstance(s := _read_json(sp), dict):
            spikes.append(strip(s))
    folded = root / ".frontier" / "learn_folded.md"
    text = folded.read_text(encoding="utf-8").replace("\r\n", "\n") if folded.is_file() else ""
    return {"schema": SCHEMA, "spikes": spikes, "folded_learn": text}


def export_plan(root: Path, slug: str) -> bool:
    """Write ``.TODO/ledger/<slug>.json``; True when the file changed. No-op when unchanged or no ledger."""
    doc = build_plan_doc(root, slug)
    return bool(doc) and write_if_changed(root / LEDGER_DIR / f"{slug}.json", doc)


def export_global(root: Path) -> bool:
    """Write ``.TODO/ledger/_global.json`` when SPIKE or folded-learn data exists and ``.TODO/`` already exists."""
    if not (root / ".TODO").is_dir():
        return False
    doc = build_global_doc(root)
    return bool(doc["spikes"] or doc["folded_learn"]) and write_if_changed(root / LEDGER_DIR / "_global.json", doc)


def _state_from_doc(doc: dict[str, Any]) -> dict[str, Any]:
    """Rebuild a local ``state.json`` from an export document. ``commit_sha`` stays empty: it is re-resolved from git."""
    slug = str(doc["slug"])
    prefix = f"{slug}#"
    ms = []
    for key, m in doc.get("milestones", {}).items():
        if key.startswith(prefix) and key[len(prefix):].isdigit():
            ms.append({"index": int(key[len(prefix):]), "title": m.get("title"), "total_tasks": m.get("total_tasks", 0),
                       "completed_tasks": m.get("completed_tasks", 0), "status": m.get("status"), "commit_sha": ""})
    ms.sort(key=lambda m: m["index"])
    open_ms = [m["index"] for m in ms if m["status"] != "completed"]
    state: dict[str, Any] = {
        "slug": slug, "title": doc.get("title"), "plan_path": doc.get("plan_path"), "status": doc.get("status"),
        "active_milestone_index": open_ms[0] if open_ms else (ms[-1]["index"] if ms else 1),
        "total_milestones": len(ms), "milestones": ms,
    }
    if isinstance(doc.get("parent"), dict):
        state["parent_plan"] = dict(doc["parent"])
    return state


def _retros_from_doc(doc: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for key, r in sorted(doc.get("retrospectives", {}).items()):
        if isinstance(r, dict):
            out.append({**r, "milestone_index": r.get("milestone_index", int(key.rsplit("#", 1)[-1]) if key.rsplit("#", 1)[-1].isdigit() else None)})
    return out


def hydrate_missing(root: Path) -> list[str]:
    """Rebuild ``.frontier/plans/<slug>/`` from ``.TODO/ledger/<slug>.json`` when that ledger is absent.

    Never overwrites an existing local ledger (a differing local copy only produces a warning).
    Malformed exports are skipped. Returns the slugs that were hydrated.
    """
    done: list[str] = []
    for path in sorted((root / LEDGER_DIR).glob("*.json")):
        if path.stem.startswith("_"):
            continue
        doc = _read_json(path)
        slug = doc.get("slug") if isinstance(doc, dict) else None
        if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", slug) or doc.get("schema") != SCHEMA:
            continue
        pdir = root / ".frontier" / "plans" / slug
        if (pdir / "state.json").is_file():
            local = build_plan_doc(root, slug)
            if local and local.get("milestones") != doc.get("milestones"):
                _warn(f"local ledger for {slug} differs from {LEDGER_DIR}/{path.name}; local kept")
            continue
        try:
            (pdir / "artifacts").mkdir(parents=True, exist_ok=True)
            (pdir / "state.json").write_text(json.dumps(_state_from_doc(doc), indent=2) + "\n", encoding="utf-8")
            if not (pdir / "retrospectives.json").exists():
                (pdir / "retrospectives.json").write_text(json.dumps(_retros_from_doc(doc), indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            _warn(f"cannot hydrate {slug}: {exc}")
            continue
        done.append(slug)
    return done
