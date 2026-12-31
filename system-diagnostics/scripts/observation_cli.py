#!/usr/bin/env python3
"""CLI subparser and handlers for `diagnose.py observations` (system-diagnostics)."""

import json
from pathlib import Path
import sys
from typing import Any

try:
    import observation_store as store
    import observation_commit_repo as commit_repo
    import observation_correlate as correlate
    import observation_link as store_link
    import observation_cli_remote as remote
    import observation_cli_capture as capture
    import observation_cli_request as request_capture
    import observation_cli_perf as perf_cli
    import observation_cli_projects as projects_cli
    import observation_cli_transfer as transfer_cli
    import observation_cli_backup as backup_cli
    import observation_cli_install as install_cli
    import observation_extension as extension_cli
    import observation_relink as relink_cli
    import observation_traces
except ImportError:  # pragma: no cover - package-style import
    from . import observation_store as store
    from . import observation_commit_repo as commit_repo
    from . import observation_correlate as correlate
    from . import observation_link as store_link
    from . import observation_cli_remote as remote
    from . import observation_cli_capture as capture
    from . import observation_cli_request as request_capture
    from . import observation_cli_perf as perf_cli
    from . import observation_cli_projects as projects_cli
    from . import observation_cli_transfer as transfer_cli
    from . import observation_cli_backup as backup_cli
    from . import observation_cli_install as install_cli
    from . import observation_extension as extension_cli
    from . import observation_relink as relink_cli
    from . import observation_traces

ACTIONS = ["list", "show", "add", "triage", "resolve", "confirm", "dismiss"] + remote.ACTIONS + capture.ACTIONS + request_capture.ACTIONS + perf_cli.ACTIONS + install_cli.ACTIONS + extension_cli.ACTIONS + relink_cli.ACTIONS + projects_cli.ACTIONS + transfer_cli.ACTIONS + backup_cli.ACTIONS
COMPACT_FIELDS = ("id", "fingerprint", "status", "kind", "page_path", "selector", "message", "occurrence_count", "last_seen")


def register_parser(sub: Any) -> None:
    """Register the 'observations' subparser."""
    p = sub.add_parser("observations", aliases=["obs", "observe"], help="Capture, triage and resolve debug observations (HUD findings and ideas)")
    p.set_defaults(subcommand="observations")
    p.add_argument("action", nargs="?", choices=ACTIONS, default="list")
    p.add_argument("obs_ids", nargs="*", help="Optional positional OBS-NNN IDs for batch actions; import: the exported JSON file; restore: the backup folder")
    p.add_argument("--path", "--root", dest="path", default=None, help="Folder that holds the store (default: current directory; there, list and show follow its store link)")
    p.add_argument("--json", action="store_true", help="Machine-readable output")
    p.add_argument("--id", dest="obs_id", action="append", default=None, help="OBS-NNN or fingerprint (repeatable)")
    p.add_argument("--status", default=None, help="list: active|all|<status>; triage: triaged|in_progress")
    p.add_argument("--kind", default=None, choices=list(store.KINDS))
    p.add_argument("--limit", type=int, default=20, help="list: most rows to print (default 20, 0 for all)")
    p.add_argument("--full", action="store_true", help="show: include full history; capture/request-capture: whole page instead of the stored selector")
    p.add_argument("--page", default="", help="add: page path; list/projects/export: entries of this page")
    p.add_argument("--selector", default="", help="add: CSS selector; request-capture: element to shoot instead of the picked ones")
    p.add_argument("--message", default=None, help="add: what was observed")
    p.add_argument("--recording-id", dest="recording_id", default=None)
    p.add_argument("--source", choices=("human", "agent"), default="human", help="add: origin of observation (human|agent)")
    p.add_argument("--cid", default="", help="add: conversation ID provenance for agent-logged observations")
    p.add_argument("--root-cause", dest="root_cause", default=None)
    p.add_argument("--plan", default=None, help="triage/resolve: linked or resolved plan slug")
    p.add_argument("--milestone", default=None, help="resolve: milestone identifier")
    p.add_argument("--task", default=None, help="resolve: task reference")
    p.add_argument("--base-commit", dest="base_commit", default=None, help="resolve: base commit SHA (auto pending:<sha> if --commit omitted)")
    p.add_argument("--missed-by", dest="missed_by", default=None, help="triage: comma list of " + ",".join(store.MISSED_BY))
    p.add_argument("--guard", default=None, help="triage: proposed guard (test/probe/rule)")
    p.add_argument("--resolution", default=None)
    p.add_argument("--commit", default=None)
    p.add_argument("--repo", default=None, help="resolve/relink: repository of the commit (default: the current folder's, else the store's)")
    p.add_argument("--note", default=None, help="confirm: optional confirmation note; request-capture: note shown to the user in the HUD")
    p.add_argument("--reason", default=None, help="dismiss: reason")
    remote.add_flags(p)
    capture.add_flags(p)
    perf_cli.add_flags(p)
    install_cli.add_flags(p)
    extension_cli.add_flags(p)
    relink_cli.add_flags(p)
    projects_cli.add_flags(p)
    transfer_cli.add_flags(p)
    backup_cli.add_flags(p)


def _compact(entry: dict[str, Any]) -> dict[str, Any]:
    return {k: entry.get(k) for k in COMPACT_FIELDS}


def format_line(entry: dict[str, Any]) -> str:
    """`OBS-003 [open] element /dashboard button#save "Save does nothing" (2x, 2026-11-26)`."""
    day = str(entry.get("last_seen", ""))[:10]
    return (f'{entry["id"]} [{entry["status"]}] {entry["kind"]} {entry.get("page_path") or "-"} '
            f'{entry.get("selector") or "-"} "{entry.get("message", "")}" ({entry.get("occurrence_count", 1)}x, {day})')


def _err(action: str, msg: str, code: int) -> int:
    print(f"[diagnose observations {action}] Error: {msg}", flush=True)
    return code


def _store_to_read(ws: Path, a: Any) -> Path:
    """The linked store, named in the output; an explicit --path is always that folder. Raises StoreLinkError."""
    if getattr(a, "path", None):
        if other := store_link.linked_elsewhere(ws):
            print(f"[diagnose observations] Note: reading {ws.as_posix()}, not the {store_link.describe(*other)}", file=sys.stderr, flush=True)
        return ws
    folder, source = store_link.open_store(ws)
    if source:  # with --json stdout stays the plain list
        print(store_link.describe(folder, source), file=sys.stderr if a.json else sys.stdout, flush=True)
    return folder


def _list(ws: Path, a: Any) -> int:
    status = a.status or "active"
    valid = ("active", "all") + store.ACTIVE_STATUSES + store.CLOSED_STATUSES
    if status not in valid:
        return _err("list", f"invalid --status {status!r}", 2)
    ws = _store_to_read(ws, a)
    try:
        found = projects_cli.filtered(ws, a, store.list_observations(ws, status=status, limit=0, kind=a.kind))
    except ValueError as exc:
        return _err("list", str(exc), 2)
    items = found[:a.limit] if a.limit > 0 else found
    if a.json:
        print(json.dumps([_compact(e) for e in items], indent=2, ensure_ascii=False))
    elif not items:
        print(f"No {status} observations." if status != "all" else "No observations.")
    else:
        for e in items:
            print(format_line(e))
    if len(items) < len(found):  # with --json stdout stays the plain list
        print(f"{len(items)} of {len(found)} shown; use --limit 0 for all", file=sys.stderr if a.json else sys.stdout, flush=True)
    return 0


def _trace_summary(ws: Path, fp: str) -> str:
    cat = ws / ".diagnostics" / "trace_catalog.json"
    try:
        for issue in json.loads(cat.read_text(encoding="utf-8")).get("issues", []):
            if issue.get("fingerprint") == fp:
                return f'{fp} {issue.get("exception_type")} at {issue.get("culprit_file")}:{issue.get("culprit_line")}'
    except (OSError, ValueError):
        pass
    return fp


def _refresh_correlation(ws: Path, entry: dict[str, Any], save: bool = True) -> dict[str, Any]:
    """Recompute the traces of *entry*; ``save=False`` (a linked store) never writes and keeps the stored ones if none match."""
    if not (entry.get("recording_id") or entry.get("window")):
        return entry
    traces = correlate.correlate(entry, ws / ".diagnostics" / "traces")
    if not save:
        return {**entry, "correlated_traces": traces or entry.get("correlated_traces") or []}
    catalog = store.load_catalog(ws)
    live = next((e for e in catalog["observations"] if e["id"] == entry["id"]), None)
    if live is not None and live.get("correlated_traces") != traces:
        live["correlated_traces"] = traces
        store.save_catalog(ws, catalog)
    entry["correlated_traces"] = traces
    return entry


def _collect_ids(a: Any) -> list[str]:
    """Merge repeatable --id flags and positional obs_ids (comma-separated allowed), preserving order."""
    raw = list(getattr(a, "obs_id", None) or []) if isinstance(getattr(a, "obs_id", None), list) else ([a.obs_id] if getattr(a, "obs_id", None) else [])
    raw.extend(getattr(a, "obs_ids", None) or [])
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        for tok in str(item).split(","):
            val = tok.strip()
            if val and val not in seen:
                seen.add(val)
                out.append(val)
    return out


def _show_one(ws: Path, entry: dict[str, Any], full: bool) -> None:
    print(format_line(entry))
    for key in ("site", "rect", "attrs", "recording_id", "window", "root_cause", "missed_by", "proposed_guard",
                "resolution", "linked_plan", "linked_commit", "resolved_plan", "resolved_milestone",
                "resolved_task", "base_commit", "commit_repo", "confirmed_at", "confirmed_note", "created_source", "created_cid", "source_url"):
        if entry.get(key):
            print(f"  {key}: {entry[key]}")
    if recordings := observation_traces.recordings_line(entry):
        print(f"  recordings: {recordings}")
    parts = observation_traces.recording_parts(entry)
    for ev in [ev for t in parts for ev in t["timeline"]] if parts else entry.get("timeline", []):
        print(f"  timeline: {json.dumps(ev, ensure_ascii=False)}")
    for fp in entry.get("correlated_traces", []):
        print(f"  trace: {_trace_summary(ws, fp)}")
    if isinstance(entry.get("perf_snapshot"), dict) and entry["perf_snapshot"]:
        print(f"  perf_snapshot: {json.dumps(entry['perf_snapshot'], separators=(',', ':'), ensure_ascii=False)}")
    for shot in entry.get("screenshots", []):
        where = shot.get("path") or f'none ({shot.get("capture_failed", "placeholder")})'
        print(f'  screenshot: {where} tier={shot.get("tier")} size={shot.get("size")} dpr={shot.get("dpr")}')
    for att in entry.get("attachments", []):
        print(f'  attachment: {att.get("path") or "none"} filename={att.get("filename")} type={att.get("type")} bytes={att.get("bytes")}')
    hist = entry.get("history", [])
    for h in (hist if full else hist[-3:]):
        print(f'  history: {h.get("ts")} {h.get("from")} -> {h.get("to")} {h.get("note", "")}')


def _show(ws: Path, a: Any) -> int:
    ids = _collect_ids(a)
    if not ids:
        return _err("show", "--id is required", 2)
    here, ws = ws, _store_to_read(ws, a)
    entries: list[dict[str, Any]] = []
    rc = 0
    for oid in ids:
        try:
            entry = store.get_observation(ws, oid)
        except store.observation_queries.AmbiguousKey as exc:
            rc = _err("show", str(exc), 2)
            continue
        if entry is None:
            rc = rc or _err("show", f"'{oid}' not found", 1)
            continue
        entries.append(_refresh_correlation(ws, entry, save=ws == here))
    if a.json:
        if entries:
            payload = entries[0] if len(ids) == 1 else entries
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        return rc
    for idx, entry in enumerate(entries):
        if idx:
            print("")
        _show_one(ws, entry, a.full)
    return rc


def _add(ws: Path, a: Any) -> int:
    if not a.kind or not a.message:
        return _err("add", "--kind and --message are required", 2)
    raw = {"kind": a.kind, "page_path": a.page, "selector": a.selector, "message": a.message,
           "recording_id": a.recording_id, "created_source": getattr(a, "source", "human") or "human",
           "created_cid": getattr(a, "cid", "") or ""}
    try:
        entry, dedup = store.add_observation(ws, raw)
    except ValueError as exc:
        return _err("add", str(exc), 2)
    out = {"id": entry["id"], "fingerprint": entry["fingerprint"], "status": entry["status"], "deduplicated": dedup}
    print(json.dumps(out) if a.json else f'{"Updated" if dedup else "Added"} {entry["id"]} ({entry["fingerprint"]})')
    return 0


def _transition(ws: Path, a: Any, ids: list[str], action: str, status: str, note: str, meta: dict[str, Any]) -> int:
    results: list[dict[str, Any]] = []
    rc = 0
    for oid in ids:
        try:
            entry = store.update_status(ws, oid, status, note=note, **meta)
        except KeyError:
            err_rc = _err(action, store_link.not_found(ws, oid), 1)
            rc = rc or err_rc
            continue
        except ValueError as exc:
            err_rc = _err(action, str(exc), 2)
            rc = rc or err_rc
            continue
        results.append(entry)
        if not a.json:
            print(f'{entry["id"]} -> {entry["status"]}')
    if a.json and results:
        payload = _compact(results[0]) if len(ids) == 1 else [_compact(e) for e in results]
        print(json.dumps(payload))
    return rc


def _triage(ws: Path, a: Any) -> int:
    ids = _collect_ids(a)
    if not ids or not a.root_cause:
        return _err("triage", "--id and --root-cause are required", 2)
    status = a.status or "triaged"
    if status not in ("triaged", "in_progress"):
        return _err("triage", "--status must be triaged or in_progress", 2)
    meta = {"root_cause": a.root_cause, "linked_plan": a.plan, "missed_by": a.missed_by, "proposed_guard": a.guard}
    return _transition(ws, a, ids, "triage", status, a.root_cause, meta)


def _resolve(ws: Path, a: Any) -> int:
    ids = _collect_ids(a)
    if not ids or not a.resolution:
        return _err("resolve", "--id and --resolution are required", 2)
    where, warnings = commit_repo.commit_meta(ws, a.repo, a.commit, a.base_commit)
    for text in warnings:
        print(f"[diagnose observations resolve] Warning: {text}", file=sys.stderr, flush=True)
    meta = {
        "resolution": a.resolution, "linked_commit": a.commit, "resolved_plan": a.plan,
        "resolved_milestone": a.milestone, "resolved_task": a.task, **where,
    }
    return _transition(ws, a, ids, "resolve", "resolved", a.resolution, meta)


def _confirm(ws: Path, a: Any) -> int:
    ids = _collect_ids(a)
    if not ids:
        return _err("confirm", "--id is required", 2)
    note = a.note or ""
    return _transition(ws, a, ids, "confirm", "confirmed", note, {"confirmed_note": note})


def _dismiss(ws: Path, a: Any) -> int:
    ids = _collect_ids(a)
    if not ids or not a.reason:
        return _err("dismiss", "--id and --reason are required", 2)
    return _transition(ws, a, ids, "dismiss", "dismissed", a.reason, {"resolution": a.reason})


def cmd_observations(args: Any) -> int:
    """CLI handler for 'diagnose.py observations'."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    ws = Path(args.path).resolve() if getattr(args, "path", None) else Path.cwd().resolve()
    handlers = {
        "list": _list, "show": _show, "add": _add, "triage": _triage,
        "resolve": _resolve, "confirm": _confirm, "dismiss": _dismiss, **remote.HANDLERS, **capture.HANDLERS,
        **request_capture.HANDLERS, **perf_cli.HANDLERS, **install_cli.HANDLERS, **extension_cli.HANDLERS,
        **relink_cli.HANDLERS, **projects_cli.HANDLERS, **transfer_cli.HANDLERS, **backup_cli.HANDLERS,
    }
    action = getattr(args, "action", None) or "list"
    try:
        rc = handlers[action](ws, args)
    except (store_link.StoreLinkError, store.observation_queries.AmbiguousKey, store.observation_queries.DamagedCatalog) as exc:
        return _err(action, str(exc), 2)
    if rc == 0 and action in ("add", "pull") and not getattr(args, "path", None) and (note := store_link.saved_here_note(ws)):
        print(f"[diagnose observations {action}] Note: {note}", file=sys.stderr, flush=True)
    return rc
