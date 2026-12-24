#!/usr/bin/env python3
"""`diagnose.py observations backup` and `restore`: keep a copy of a whole store (OBS-058)."""

import json
from pathlib import Path
import sys
from typing import Any

import observation_backup as backup
import observation_cli_transfer as transfer_cli

ACTIONS = ["backup", "restore"]
MAX_IDS = 10
PRIVACY = ("Screenshots and notes can show personal data. Keep the folder private: do not commit or share it. "
           "The access token is never copied.")


def add_flags(p: Any) -> None:
    p.add_argument("--replace", action="store_true",
                   help="restore: with --apply, replace a store that holds data (its files are kept in .diagnostics/replaced-*)")


def _err(action: str, msg: str) -> int:
    print(f"[diagnose observations {action}] Error: {msg}", file=sys.stderr, flush=True)
    return 2


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _some(ids: list[str]) -> str:
    more = len(ids) - MAX_IDS
    return ", ".join(ids[:MAX_IDS]) + (f" and {more} more" if more > 0 else "")


def _backup(ws: Path, a: Any) -> int:
    if not a.out or a.obs_ids:
        return _err("backup", "--out FOLDER is required, and nothing else is chosen: a backup is the whole store")
    try:
        ws = transfer_cli.store_folder(ws, a, writes=False)
        print(PRIVACY, file=sys.stderr if a.json else sys.stdout, flush=True)  # before anything leaves the store
        done = backup.create(ws, Path(a.out).expanduser())
    except (ValueError, OSError) as exc:
        return _err("backup", str(exc))
    if a.json:
        print(json.dumps(done, indent=2, ensure_ascii=False))
        return 0
    print(f"Backed up {_count(done['observations'], 'observation')} and {_count(done['images'], 'image')} to {done['folder']}")
    if done["missing_images"]:
        print(f"Already gone from the store, so not in the backup: {_some(done['missing_images'])}")
    return 0


def _render(info: dict[str, Any], applied: bool) -> str:
    lines = [f"Backup of {info['created_at'][:16].replace('T', ' ')} UTC: {_count(info['observations'], 'observation')}, "
             f"{_count(info['images'], 'image')}; every file matches its hash.",
             info["damaged"] or f"This store has {_count(info['current'], 'observation')}."]
    if info["only_here"]:
        lines.append(f"Only in this store, not in the backup: {_some(info['only_here'])}")
    if info["different"]:
        lines.append(f"Different in the backup: {_some(info['different'])}")
    if applied:
        return "\n".join([*lines, "Restored." + (f" The old files are in {info['kept']}" if info["kept"] else "")])
    flags = "--apply --replace" if info["needs_replace"] else "--apply"
    return "\n".join([*lines, f"Nothing was written. Stop the app or sidecar, then repeat with {flags} to restore."])


def _restore(ws: Path, a: Any) -> int:
    if len(a.obs_ids) != 1:
        return _err("restore", "name one backup folder")
    if a.replace and not a.apply:
        return _err("restore", "--replace needs --apply; without both, restore only shows what would change")
    folder = Path(a.obs_ids[0]).expanduser()
    try:
        ws = transfer_cli.store_folder(ws, a, writes=a.apply)
        info = backup.restore(ws, folder, a.replace) if a.apply else backup.preview(ws, folder)
    except (ValueError, OSError) as exc:
        return _err("restore", str(exc))
    print(json.dumps({"applied": bool(a.apply), **info}, indent=2, ensure_ascii=False) if a.json else _render(info, a.apply))
    return 0


HANDLERS = {"backup": _backup, "restore": _restore}
