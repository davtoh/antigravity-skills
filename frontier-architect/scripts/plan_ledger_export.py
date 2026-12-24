#!/usr/bin/env python3
"""Portable per-plan ledger: ``.TODO/ledger/<slug>.json`` holds only what the plan ``.md`` cannot (retros, parent link).

Cross-plan results and restore live in ``plan_shared_results.py``. Schema and strip rules:
``references/ledger-export-contract.md``. Deterministic, SHA-free, never raises.
"""

from pathlib import Path
from typing import Any
import json
import re
import sys

from plan_ledger_marks import keep_closed, stale_reasons

SCHEMA = 2
READABLE_SCHEMAS = (1, 2)
LEDGER_DIR = ".TODO/ledger"
_STRIP_KEYS = {"timestamp", "updated_at", "created", "closed", "completed_at", "commit_sha",
               "cid", "cids", "followup_cids", "session_id", "conversation_id"}
_ABS_RE = re.compile(r"^(?:/|~|[A-Za-z]:[\\/])\S*$")  # a bare path; prose such as "/learn the rule" is kept
_SCRUB = (
    (re.compile(r"(?:/Users/|/home/|[A-Za-z]:[\\/]+Users[\\/]+)[^\s/\\\"'`:;,)]+", re.I), "<home>"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "<email>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<session>"),
)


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


def _is_private(value: Any) -> bool:
    return isinstance(value, str) and bool(_ABS_RE.match(value) or value.startswith("pending:"))


def _scrub(text: str, ids: tuple[str, ...]) -> str:
    for pattern, label in _SCRUB:
        text = pattern.sub(label, text)
    for sid in ids:
        text = text.replace(sid, "<session>")
    return text


def strip(value: Any, ids: tuple[str, ...] = ()) -> Any:
    """Drop timestamps, SHAs, session ids, ``pending:`` markers and absolute paths; mask the same inside prose.

    ``ids`` are session ids known to belong to this record; their 8-character short form is masked too.
    """
    if isinstance(value, dict):
        own = [value.get("cid"), *(value.get("cids") or [])]
        ids += tuple(s for c in own if isinstance(c, str) and len(c) >= 8 for s in (c, c[:8]))
        return {k: strip(v, ids) for k, v in value.items() if k not in _STRIP_KEYS and not k.endswith("_sha")}
    if isinstance(value, list):
        return [strip(v, ids) for v in value if not _is_private(v)]
    if _is_private(value):
        return None
    return _scrub(value, ids) if isinstance(value, str) else value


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


def plan_files(root: Path) -> dict[str, Path]:
    """Map slug to its plan markdown; live plans win over ``.TODO/archive/``."""
    from plan_parser import discover_plans, slugify
    archived = sorted((root / ".TODO" / "archive").glob("*.md"))
    return {slugify(p.stem): p for p in [*archived, *reversed(discover_plans(root))]}


def _join_retros(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Two local retros for one milestone share a key: keep every list item, newest scalar wins."""
    out = {**old, **new}
    for k, v in old.items():
        if isinstance(v, list) and isinstance(new.get(k), list):
            out[k] = v + [x for x in new[k] if x not in v]
    return out


def build_plan_doc(root: Path, slug: str) -> dict[str, Any] | None:
    """Retros and parent link of one plan, plus entries other machines exported. None when there is nothing to share."""
    pdir = root / ".frontier" / "plans" / slug
    state = _read_json(pdir / "state.json")
    if not isinstance(state, dict):
        return None
    retros = _read_json(pdir / "retrospectives.json")
    local: dict[str, Any] = {}
    for r in retros if isinstance(retros, list) else []:
        if isinstance(r, dict) and r.get("milestone_index") is not None:
            key, entry = f"{slug}#{r['milestone_index']}", strip(r)
            local[key] = _join_retros(local[key], entry) if key in local else entry
    shared = _read_json(root / LEDGER_DIR / f"{slug}.json")
    shared = shared if isinstance(shared, dict) else {}
    theirs = strip(shared.get("retrospectives") or {})
    local = {key: keep_closed(entry, theirs.get(key)) for key, entry in local.items()}
    doc: dict[str, Any] = {"schema": SCHEMA, "slug": slug, "retrospectives": {**theirs, **local}}
    parent = state.get("parent_plan") or shared.get("parent")
    if isinstance(parent, dict) and parent.get("slug"):
        doc["parent"] = {"slug": parent["slug"], "milestone": parent.get("milestone")}
    return doc if doc["retrospectives"] or "parent" in doc else None


def is_malformed(path: Path) -> bool:
    """True for an existing export that is not a JSON object (for example unresolved merge markers)."""
    return path.is_file() and not isinstance(_read_json(path), dict)


def export_plan(root: Path, slug: str) -> bool:
    """Write ``.TODO/ledger/<slug>.json``, or drop it when it adds nothing to the plan. True when the disk changed."""
    out = root / LEDGER_DIR / f"{slug}.json"
    if is_malformed(out):
        _warn(f"{out.name} is malformed; fix it first, nothing was overwritten")
        return False
    if doc := build_plan_doc(root, slug):
        return write_if_changed(out, doc)
    if out.is_file() and (root / ".frontier" / "plans" / slug / "state.json").is_file() and not _is_unreadable_local(root, slug):
        out.unlink()
        return True
    return False


def _is_unreadable_local(root: Path, slug: str) -> bool:
    pdir = root / ".frontier" / "plans" / slug
    return any(is_malformed_local(pdir / n, kind) for n, kind in (("state.json", dict), ("retrospectives.json", list)))


def is_malformed_local(path: Path, kind: type) -> bool:
    """True when a local ledger exists but does not hold ``kind``; callers must not overwrite it."""
    return path.is_file() and not isinstance(_read_json(path), kind)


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


def render_outcome(slug: str, plan_text: str, doc: dict[str, Any]) -> str:
    """Deterministic ``## Outcome`` body: milestones come from the plan text, retros from the export."""
    from plan_parser import parse_plan_markdown
    ms = parse_plan_markdown(plan_text)["milestones"]
    done = sum(1 for m in ms if m["is_complete"])
    active = next((m["index"] for m in ms if not m["is_complete"]), None)
    lines = [f"- **Status:** {'completed' if ms and active is None else 'in_progress'}; {done}/{len(ms)} milestones completed."]
    for m in ms:
        state = "completed" if m["is_complete"] else ("active" if m["index"] == active else "pending")
        lines.append(f"- **{slug}#{m['index']}:** {m['title']} ({state})")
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
    block = f"{OUTCOME_BEGIN}\n{render_outcome(str(doc.get('slug')), text, doc)}{OUTCOME_END}"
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
    """Names of exports or rendered Outcomes that differ from the local ledger. Empty when fresh or no ledger."""
    from plan_shared_results import stale_global
    bad, plans = stale_global(root), plan_files(root)
    for path in sorted((root / LEDGER_DIR).glob("*.json")):
        if path.stem.startswith("_"):
            continue
        doc = _read_json(path)
        if not isinstance(doc, dict):
            bad.append(f"{path.name}: malformed")
            continue
        pdir = root / ".frontier" / "plans" / path.stem
        if isinstance(_read_json(pdir / "state.json"), dict):
            merged = build_plan_doc(root, path.stem)
            if merged is None:
                bad.append(f"{path.name}: adds nothing to its plan")
            else:
                retros = _read_json(pdir / "retrospectives.json")
                bad += [f"{path.name}: {why}" for why in stale_reasons(f"{LEDGER_DIR}/{path.name}", doc, merged, retros)]
        plan = plans.get(path.stem)
        if plan and OUTCOME_BEGIN in plan.read_text(encoding="utf-8", errors="replace") and apply_outcome(plan, doc, write=False):
            bad.append(f"{plan.name}: rendered Outcome stale")
    return bad


def refresh_all(root: Path) -> None:
    """Re-export every local plan that has a markdown file, the global results, and rendered Outcomes."""
    from plan_shared_results import export_global
    plans = plan_files(root)
    exported = {p.stem for p in (root / LEDGER_DIR).glob("*.json") if not p.stem.startswith("_")}
    local = {p.parent.name for p in (root / ".frontier" / "plans").glob("*/state.json")}
    for slug in sorted(exported | (local & set(plans))):
        export_plan(root, slug)
        doc = _read_json(root / LEDGER_DIR / f"{slug}.json")
        if isinstance(doc, dict) and slug in plans:
            apply_outcome(plans[slug], doc)
    export_global(root)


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
        refresh_all(root)
        return 0
    bad = stale_exports(root)
    for b in bad:
        print(f"[plan_ledger_export] STALE: {b}", file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
