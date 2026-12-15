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


_SUBJECT_RE = re.compile(r"^\w+\((?P<scope>[^)]+)\): \[M(?P<i>\d+)/(?P<n>\d+)\]")


def _norm(text: str) -> str:
    return re.sub(r"[_\W]+", "", text.lower())


def backfill_from_git(root: Path, n: int = 8) -> dict[str, dict[str, Any]]:
    """Rebuild ``slug#<i>`` completion for the last ``n`` plan commits from subjects (``[M<i>/<n>]``) and plan files.

    Returns ``{"slug#i": {"title", "status": "completed", "source": "git-subject"}}``. Fewer than ``n`` commits
    is fine; a scope that matches no ``.TODO/*.md`` plan is skipped. Never raises.
    """
    from plan_commit_resolve import _git
    code, out = _git(root, "log", "-n300", "--format=%s")
    plans = {_norm(p.stem): p for p in (root / ".TODO").glob("*.md")} if (root / ".TODO").is_dir() else {}
    found: dict[str, dict[str, Any]] = {}
    seen = 0
    for subject in out.splitlines() if code == 0 else []:
        m = _SUBJECT_RE.match(subject)
        if not m:
            continue
        seen += 1
        if seen > n:
            break
        plan = plans.get(_norm(m["scope"]))
        if plan is None:
            continue
        idx = int(m["i"])
        title = ""
        try:
            for line in plan.read_text(encoding="utf-8").splitlines():
                hm = re.match(rf"^#{{2,3}} Milestone {idx}:\s*(.*?)\s*(?:\*\(Active\)\*)?$", line)
                if hm:
                    title = hm.group(1)
                    break
        except OSError:
            pass
        found.setdefault(f"{plan.stem}#{idx}", {"title": title, "status": "completed", "source": "git-subject"})
    return found


OUTCOME_BEGIN = "<!-- BEGIN GENERATED: outcome (python frontier-architect/scripts/plan_ledger_export.py --write) -->"
OUTCOME_END = "<!-- END GENERATED: outcome -->"


def render_outcome(doc: dict[str, Any]) -> str:
    """Deterministic markdown for the ``## Outcome`` body of one export document."""
    ms = doc.get("milestones", {})
    done = sum(1 for m in ms.values() if m.get("status") == "completed")
    lines = [f"- **Status:** {doc.get('status')}; {done}/{len(ms)} milestones completed."]
    for key in sorted(ms, key=lambda k: (int(k.rsplit("#", 1)[-1]) if k.rsplit("#", 1)[-1].isdigit() else 0)):
        lines.append(f"- **{key}:** {ms[key].get('title')} ({ms[key].get('status')})")
    for key, r in sorted(doc.get("retrospectives", {}).items()):
        tri = (r.get("tool_reliability_scores") or {}).get("overall")
        lines.append(f"- **Retrospective {key}:** grade {r.get('token_efficiency_grade')}, overall {tri}, retries {r.get('retries')}")
        lines += [f"  - Went well: {x}" for x in r.get("went_well") or []]
        lines += [f"  - Went wrong: {x}" for x in r.get("went_wrong") or []]
        lines += [f"  - Tool gap: {x}" for x in r.get("tool_gaps") or []]
        lines += [f"  - `/learn` candidate: {x}" for x in r.get("learn_candidates") or []]
    return "\n".join(lines) + "\n"


_OUTCOME_RE = re.compile(re.escape(OUTCOME_BEGIN) + r".*?" + re.escape(OUTCOME_END), re.S)


def apply_outcome(plan_file: Path, doc: dict[str, Any], write: bool = True) -> bool:
    """Replace the generated Outcome block; True when the file differs from the rendering.

    A plan with a hand-written ``## Outcome`` heading and no markers gets the markers on first write.
    """
    try:
        text = plan_file.read_text(encoding="utf-8").replace("\r\n", "\n")
    except OSError:
        return False
    block = f"{OUTCOME_BEGIN}\n{render_outcome(doc)}{OUTCOME_END}"
    if _OUTCOME_RE.search(text):
        new = _OUTCOME_RE.sub(lambda _m: block, text)
    else:
        hm = re.search(r"^## Outcome[^\n]*\n", text, re.M)
        if not hm:
            return False
        new = text[:hm.end()] + "\n" + block + "\n"
    if new == text:
        return False
    if write:
        plan_file.write_text(new, encoding="utf-8")
    return True


def stale_exports(root: Path) -> list[str]:
    """Names of exports or rendered Outcomes that differ from the local ledger / export. Empty when fresh or no ledger."""
    bad: list[str] = []
    for path in sorted((root / LEDGER_DIR).glob("*.json")):
        if path.stem.startswith("_"):
            continue
        doc = _read_json(path)
        if not isinstance(doc, dict):
            bad.append(f"{path.name}: malformed")
            continue
        local = build_plan_doc(root, path.stem)
        if local and render(local) != render(doc):
            bad.append(f"{path.name}: export differs from local ledger")
        plan_file = root / str(doc.get("plan_path") or "")
        if plan_file.is_file() and OUTCOME_BEGIN in plan_file.read_text(encoding="utf-8", errors="replace") and apply_outcome(plan_file, doc, write=False):
            bad.append(f"{doc.get('plan_path')}: rendered Outcome stale")
    return bad


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Check or refresh portable ledger exports and rendered Outcome blocks.")
    ap.add_argument("--root", default=".")
    ap.add_argument("--write", action="store_true", help="re-export and re-render")
    ap.add_argument("--check", action="store_true", help="exit 1 when stale (default)")
    ap.add_argument("--backfill", type=int, metavar="N", help="print milestones inferred from the last N plan commits")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.backfill:
        print(json.dumps(backfill_from_git(root, a.backfill), indent=2, sort_keys=True))
        return 0
    if a.write:
        for path in sorted((root / LEDGER_DIR).glob("*.json")):
            if not path.stem.startswith("_"):
                export_plan(root, path.stem)
                doc = _read_json(path)
                if isinstance(doc, dict) and doc.get("plan_path"):
                    apply_outcome(root / doc["plan_path"], doc)
        return 0
    bad = stale_exports(root)
    for b in bad:
        print(f"[plan_ledger_export] STALE: {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
