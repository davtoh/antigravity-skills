#!/usr/bin/env python3
"""`diagnose.py observations export` and `import`: move a chosen part of a store (OBS-057)."""

import json
import shlex
import sys
from pathlib import Path
from typing import Any

import observation_import
import observation_link as store_link
import observation_store as store
import observation_transfer as transfer

ACTIONS = ["export", "import"]


def add_flags(p: Any) -> None:
    p.add_argument("--with-site", dest="with_site", action="store_true",
                   help="export: include site and project names (they can identify a client)")


def _err(action: str, msg: str) -> int:
    print(f"[diagnose observations {action}] Error: {msg}", file=sys.stderr, flush=True)
    return 2


def store_folder(ws: Path, a: Any, writes: bool) -> Path:
    """The store to use; without --path the linked one, which is only written when --path names it."""
    if a.path:
        return ws
    folder, source = store_link.open_store(ws)
    if source and folder != ws and writes:
        raise ValueError(f"--apply does not follow the {store_link.describe(folder, source)}; add --path {shlex.quote(folder.as_posix())}")
    if source:  # with --json stdout stays plain
        print(store_link.describe(folder, source), file=sys.stderr if a.json else sys.stdout, flush=True)
    return folder


def _export(ws: Path, a: Any) -> int:
    ids = [t.strip() for raw in [*(a.obs_id or []), *a.obs_ids] for t in raw.split(",") if t.strip()]
    if not a.out:
        return _err("export", "--out FILE is required")
    out = Path(a.out).expanduser()
    try:
        ws = store_folder(ws, a, writes=False)
        bundle = transfer.export_bundle(ws, a.status or "all", a.kind, a.with_site, a.project or "", a.page, ids)
        with out.open("x", encoding="utf-8", newline="\n") as fh:  # never replaces a file
            fh.write(json.dumps(bundle, indent=2, ensure_ascii=False) + "\n")
    except FileExistsError:
        return _err("export", f"{out} exists; choose another name")
    except (ValueError, OSError) as exc:
        return _err("export", str(exc))
    total = len(store.load_catalog(ws)["observations"])
    if a.json:
        print(json.dumps({"exported": bundle["count"], "total": total, "file": out.as_posix(), "with_site": a.with_site}))
        return 0
    print(f"Exported {bundle['count']} of {total} observations to {out}")
    print("The file includes site and project names." if a.with_site else "Site and project names are left out; --with-site includes them.")
    return 0


def _read_bundle(path: Path) -> Any:
    if path.stat().st_size > observation_import.MAX_BUNDLE_BYTES:
        raise ValueError(f"{path} exceeds {observation_import.MAX_BUNDLE_BYTES} bytes")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc


def _render(counts: dict[str, Any], applied: bool) -> str:
    lines = [f"{p['name']}: {p['imported']} new, {p['updated']} updated, {p['skipped']} skipped" for p in counts["projects"]]
    if lost := counts["dropped_links"]:
        lines.append(f"links dropped (target not imported): {', '.join(d['id'] + ' -> ' + d['link'] for d in lost)}")
    if not lines:
        return "The file has no observations."
    return "\n".join([*lines, "Saved." if applied else "Nothing was written. Repeat with --apply to save this."])


def _import(ws: Path, a: Any) -> int:
    if len(a.obs_ids) != 1:
        return _err("import", "name one exported JSON file")
    try:
        ws = store_folder(ws, a, writes=a.apply)
        payload = _read_bundle(Path(a.obs_ids[0]).expanduser())
        counts = store.import_observations(ws, payload, [a.project] if a.project else [], dry_run=not a.apply)
    except (ValueError, OSError) as exc:
        return _err("import", str(exc))
    print(json.dumps({"applied": bool(a.apply), **counts}, indent=2, ensure_ascii=False) if a.json else _render(counts, a.apply))
    return 0


HANDLERS = {"export": _export, "import": _import}
