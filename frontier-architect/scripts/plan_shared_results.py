#!/usr/bin/env python3
"""Results shared across machines: ``.TODO/ledger/_global.json`` and restore on a fresh clone.

``_global.json`` carries SPIKE specs and verdicts, retro history and recurring issues. Export and restore
are both unions, so neither side loses entries. Contract: ``references/ledger-export-contract.md``.
"""

from pathlib import Path
from typing import Any
import json
import re

from plan_ledger_export import (
    LEDGER_DIR, READABLE_SCHEMAS, SCHEMA, _read_json, _warn, is_malformed, is_malformed_local, plan_files,
    render, strip, write_if_changed,
)
from retro_history import _write_entries, load_entries
from retro_issues import DEFAULT_CLOSE_THRESHOLD, issues_path, load_issues, save_issues

GLOBAL_REL = f"{LEDGER_DIR}/_global.json"
_SLUG_RE = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
_SPIKE_RANK = {"active": 0, "closed": 1, "promoted": 2}
_LOCAL_REF_RE = re.compile(r"\S*\.frontier/scratch\S*|\b[\w-]+\.[A-Za-z]\w{1,5}\b")


def _canon(value: Any) -> str:
    return json.dumps(strip(value), sort_keys=True, ensure_ascii=False)


def _date(entry: dict[str, Any]) -> str:
    return str(entry.get("date") or "")


def only_local_evidence(spike: dict[str, Any]) -> bool:
    """True when a verdict's evidence is just a ``.frontier/scratch`` path, which other machines cannot open."""
    text = str(spike.get("evidence") or "")
    return ".frontier/scratch" in text and len(re.findall(r"[A-Za-z]{2,}", _LOCAL_REF_RE.sub(" ", text))) < 3


def _warn_local_evidence(spikes: list[dict[str, Any]]) -> None:
    for s in spikes:
        if s.get("verdict") and only_local_evidence(s):
            _warn(f"SPIKE '{s.get('slug')}': evidence is only a .frontier/scratch path; write the result itself into --evidence")


def merge_history(mine: list[dict[str, Any]], theirs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``mine`` plus the entries only ``theirs`` has, oldest first. Returns ``mine`` itself when nothing is new."""
    seen = {_canon(e) for e in mine}
    new = [e for e in theirs if isinstance(e, dict) and _canon(e) not in seen]
    return sorted([*mine, *new], key=_date) if new else mine


def _merge_diverged(mine: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any]:
    """Both machines recorded something the other lacks: union the history and derive the status from it."""
    def union(key: str) -> list[dict[str, Any]]:
        items = {_canon(p): p for p in [*(theirs.get(key) or []), *(mine.get(key) or [])]}
        return [items[c] for c in sorted(items, key=lambda c: (_date(items[c]), items[c].get("note") != "clean", c))]

    points, fixes = union("metric_history"), union("correctives")
    streak = next((i for i, p in enumerate(reversed(points)) if p.get("note") != "clean"), len(points))
    observed = sum(1 for p in points if p.get("note") != "clean")
    out = {**theirs, **mine, "metric_history": points, "correctives": fixes, "clean_streak": streak}
    out["occurrences"] = max(observed, int(mine.get("occurrences") or 0), int(theirs.get("occurrences") or 0))
    out["first_seen"] = min(str(s.get("first_seen") or "") for s in (mine, theirs))
    out["last_seen"] = max(str(s.get("last_seen") or "") for s in (mine, theirs))
    if streak >= int(out.get("close_threshold") or DEFAULT_CLOSE_THRESHOLD):
        out["status"] = "closed"
    elif {"closed", "regressed"} & {mine.get("status"), theirs.get("status")}:
        out["status"] = "regressed"
    else:
        out["status"] = "monitoring" if fixes else "open"
    if out["status"] != "closed":
        out.pop("close_note", None)
    return out


def merge_issue(mine: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any]:
    """The side that already contains the other wins whole; a manual close wins a tie (it leaves no history point)."""
    a, b = ({(k, _canon(p)) for k in ("metric_history", "correctives") for p in s.get(k) or []} for s in (mine, theirs))
    if a == b:
        return theirs if theirs.get("status") == "closed" and mine.get("status") != "closed" else mine
    if a > b:
        return mine
    return theirs if b > a else _merge_diverged(mine, theirs)


def merge_issues(mine: dict[str, Any], theirs: dict[str, Any]) -> dict[str, Any]:
    out = dict(mine)
    for tag, rec in theirs.items():
        if isinstance(rec, dict):
            out[tag] = merge_issue(mine[tag], rec) if tag in mine else rec
    return out


def _merge_spikes(mine: list[dict[str, Any]], theirs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Union by slug; the further lifecycle stage wins, then the local copy."""
    out = {s["slug"]: s for s in theirs if isinstance(s, dict) and isinstance(s.get("slug"), str)}
    for s in mine:
        old = out.get(s["slug"], {})
        if _SPIKE_RANK.get(s.get("status"), 0) >= _SPIKE_RANK.get(old.get("status"), 0):
            out[s["slug"]] = s
    return [out[k] for k in sorted(out)]


def _shared_doc(root: Path) -> dict[str, Any]:
    doc = _read_json(root / GLOBAL_REL)
    return doc if isinstance(doc, dict) and doc.get("schema") in READABLE_SCHEMAS else {}


def build_global_doc(root: Path) -> dict[str, Any]:
    """Local results merged over what ``_global.json`` already shares."""
    from spike_engine import load_all
    shared = _shared_doc(root)
    issues = {tag: strip(rec) for tag, rec in load_issues(root)["issues"].items() if isinstance(rec, dict)}
    shared_issues = {tag: strip(rec) for tag, rec in (shared.get("retro_issues") or {}).items()}
    # The shared order is the base, so two machines never rewrite the file just to reorder one day's entries.
    history = merge_history(strip(shared.get("retro_history") or []), [strip(e) for e in load_entries(root)])
    return {
        "schema": SCHEMA,
        "spikes": _merge_spikes([strip(s) for s in load_all(root)], strip(shared.get("spikes") or [])),
        "retro_history": sorted(history, key=_date),
        "retro_issues": merge_issues(issues, shared_issues),
    }


def export_global(root: Path) -> bool:
    """Write ``_global.json`` when there is something to share, or to refresh an older file. Needs ``.TODO/``."""
    out = root / GLOBAL_REL
    if not (root / ".TODO").is_dir():
        return False
    if is_malformed(out):
        _warn(f"{out.name} is malformed; fix it first, nothing was overwritten")
        return False
    doc = build_global_doc(root)
    if not (doc["spikes"] or doc["retro_history"] or doc["retro_issues"] or out.is_file()):
        return False
    changed = write_if_changed(out, doc)
    if changed:
        _warn_local_evidence(doc["spikes"])
    return changed


def stale_global(root: Path) -> list[str]:
    """Report ``_global.json`` when it is malformed or lacks results recorded on this machine."""
    out = root / GLOBAL_REL
    if is_malformed(out):
        return [f"{out.name}: malformed"]
    fdir = root / ".frontier"
    has_local = any((fdir / n).exists() for n in ("spikes", "retro_history.jsonl", "retro_issues.json"))
    if out.is_file() and has_local and render(build_global_doc(root)) != out.read_text(encoding="utf-8"):
        return [f"{out.name}: the export is behind the local results. Run `plan_ledger_export.py --write --root .`"]  # the merge is a union
    return []


def _state_from_v1(doc: dict[str, Any]) -> dict[str, Any] | None:
    """Schema v1 also carried milestones; use them only when the plan markdown is gone."""
    ms = [{"index": int(k.rsplit("#", 1)[-1]), "title": m.get("title"), "total_tasks": m.get("total_tasks", 0),
           "completed_tasks": m.get("completed_tasks", 0), "status": m.get("status"), "commit_sha": ""}
          for k, m in (doc.get("milestones") or {}).items() if k.rsplit("#", 1)[-1].isdigit() and isinstance(m, dict)]
    if not ms:
        return None
    ms.sort(key=lambda m: m["index"])
    active = next((m["index"] for m in ms if m["status"] != "completed"), ms[-1]["index"])
    return {"slug": doc["slug"], "title": doc.get("title"), "plan_path": doc.get("plan_path"), "status": doc.get("status"),
            "active_milestone_index": active, "total_milestones": len(ms), "milestones": ms}


def _restored_state(root: Path, doc: dict[str, Any], plans: dict[str, Path]) -> dict[str, Any] | None:
    """Plan state from the markdown, plus the parent link from the export."""
    from plan_parser import parse_plan_markdown
    from plan_state import _build_plan_state
    def parsed(p: Path) -> dict[str, Any]:
        return parse_plan_markdown(p.read_text(encoding="utf-8"))

    plan = plans.get(doc["slug"])
    state = _build_plan_state(doc["slug"], plan.relative_to(root).as_posix(), parsed(plan), {}, "") if plan else _state_from_v1(doc)
    parent = doc.get("parent")
    if state and isinstance(parent, dict) and parent.get("slug"):
        pp = plans.get(parent["slug"])
        state["parent_plan"] = {**parent, "title": parsed(pp)["title"] if pp else parent["slug"],
                                "plan_path": pp.relative_to(root).as_posix() if pp else f".TODO/{parent['slug']}.md"}
    return state


def _restore_retros(path: Path, doc: dict[str, Any]) -> None:
    """Append shared retros for milestones that have no local one."""
    if is_malformed_local(path, list):
        return
    local = _read_json(path) or []
    have = {r.get("milestone_index") for r in local if isinstance(r, dict)}
    new = []
    for key, r in (doc.get("retrospectives") or {}).items():
        idx = key.rsplit("#", 1)[-1]
        if isinstance(r, dict) and idx.isdigit() and int(idx) not in have:
            new.append({**r, "milestone_index": int(idx)})
    if new or not path.exists():
        rows = local + sorted(new, key=lambda r: r["milestone_index"])
        path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


def _restore_plans(root: Path, plans_dir: Path) -> list[str]:
    done, plans = [], plan_files(root)
    for path in sorted((root / LEDGER_DIR).glob("*.json")):
        doc = None if path.stem.startswith("_") else _read_json(path)
        if not isinstance(doc, dict) or doc.get("schema") not in READABLE_SCHEMAS:
            continue
        if doc.get("slug") != path.stem or not _SLUG_RE.fullmatch(path.stem):
            continue
        pdir = plans_dir / path.stem
        try:
            (pdir / "artifacts").mkdir(parents=True, exist_ok=True)
            if not (pdir / "state.json").exists() and (state := _restored_state(root, doc, plans)):
                (pdir / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
                done.append(path.stem)
            _restore_retros(pdir / "retrospectives.json", doc)
        except OSError as exc:
            _warn(f"cannot restore {path.stem}: {exc}")
    return done


def _restore_spikes(root: Path, spikes: list[Any]) -> None:
    from spike_engine import _write, render_spec, render_verdict, save_state, spikes_dir
    restored = []
    for s in spikes:
        slug = s.get("slug") if isinstance(s, dict) else None
        if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug) or (spikes_dir(root) / slug / "state.json").exists():
            continue
        save_state(root, s)
        restored.append(s)
        try:
            _write(spikes_dir(root) / slug / "SPIKE_SPEC.md", render_spec(s))
            if s.get("verdict"):
                _write(spikes_dir(root) / slug / "SPIKE_VERDICT.md", render_verdict({"closed": "date not shared", **s}))
        except KeyError as exc:
            _warn(f"SPIKE '{slug}' has no {exc}; state restored without its markdown")
    _warn_local_evidence(restored)


def _restore_global(root: Path) -> None:
    doc = _shared_doc(root)
    _restore_spikes(root, doc.get("spikes") or [])
    local = load_entries(root)
    merged = merge_history(local, doc.get("retro_history") or [])
    if merged is not local:
        _write_entries(root, merged)
    if is_malformed_local(issues_path(root), dict):
        return
    data = load_issues(root)
    issues = merge_issues(data["issues"], doc.get("retro_issues") or {})
    if issues != data["issues"]:
        save_issues(root, {**data, "issues": issues})


def restore_shared(root: Path) -> list[str]:
    """Bring shared results into ``.frontier/``: fills what is missing and never removes a local entry.

    Returns the slugs whose plan state was rebuilt.
    """
    if not any((root / LEDGER_DIR).glob("*.json")):
        return []
    from plan_state import get_frontier_dir
    done = _restore_plans(root, get_frontier_dir(root) / "plans")
    _restore_global(root)
    return done
