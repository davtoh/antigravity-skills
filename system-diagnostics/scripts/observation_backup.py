#!/usr/bin/env python3
"""Back up an observation store to a folder and restore it (OBS-058).

Only the files on a fixed list are copied, byte for byte, so the access token can never be in a backup. A restore
trusts nothing in the folder: it checks each path and hash on the copy it installs, keeps the files it replaces, and
puts them back when it fails half way. Python standard library only.
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

import defect_catalog
import observation_attachments as attachments
import observation_projects as projects
import observation_relink as relink
import observation_screenshots as screenshots
import observation_store as store

MANIFEST = "manifest.json"
KIND, SCHEMA = "observation-backup", 1
DIAG = ".diagnostics"
STORE_FILES = (store.RAW_NAME, store.BACKUP_NAME, projects.RULES_NAME, relink.UNDO_NAME, store.CATALOG_NAME)
_IMAGE = re.compile(rf"{screenshots.SHOT_DIR}/OBS-[0-9]+-[0-9]+\.(?:png|jpg|jpeg|gif|webp)")
_ATTACHMENT = re.compile(rf"{attachments.ATTACH_DIR}/OBS-[0-9]+-[0-9]+\.(?:txt|log|json|csv|png|jpg|jpeg|webp|gif)")
Found = dict[str, Any]


def allowed(name: Any) -> bool:
    """True for a path that a backup may hold, relative to `.diagnostics/`."""
    return isinstance(name, str) and (name in STORE_FILES or _IMAGE.fullmatch(name) is not None or _ATTACHMENT.fullmatch(name) is not None)


def _names(folder: Path) -> list[str]:
    """The store files present in *folder*."""
    shots = sorted(f"{screenshots.SHOT_DIR}/{p.name}" for p in (folder / screenshots.SHOT_DIR).glob("*"))
    atts = sorted(f"{attachments.ATTACH_DIR}/{p.name}" for p in (folder / attachments.ATTACH_DIR).glob("*"))
    return [n for n in (*STORE_FILES, *shots, *atts) if allowed(n) and _plain_file(folder, n)]


def _plain_file(folder: Path, name: str) -> bool:
    path = folder / name
    return path.is_file() and not path.is_symlink() and not path.parent.is_symlink()


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _entries(folder: Path) -> list[Found]:
    """The observations of the catalog in *folder*, [] without one; ValueError when it is damaged (never read as empty)."""
    path = folder / store.CATALOG_NAME
    try:
        found = json.loads(path.read_text(encoding="utf-8"))["observations"]
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{path} is damaged: {exc}") from exc
    if not isinstance(found, list) or not all(isinstance(e, dict) for e in found):
        raise ValueError(f"{path} is damaged: observations is not a list of objects")
    return found


def _copy(source: Path, target: Path, names: list[str]) -> None:
    for name in names:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target / name)


def _missing_images(entries: list[Found], names: list[str]) -> list[str]:
    paths = [s.get("path") for e in entries for s in e.get("screenshots") or [] if isinstance(s, dict)]
    return [p for p in paths if p and str(p).removeprefix(f"{DIAG}/") not in names]


def _image_count(names: list[str]) -> int:
    return sum(_IMAGE.fullmatch(name) is not None for name in names)


def _attachment_count(names: list[str]) -> int:
    return sum(_ATTACHMENT.fullmatch(name) is not None for name in names)


def _check_out(diag: Path, out: Path) -> None:
    if out == diag or diag in out.parents:
        raise ValueError(f"{out} is inside the store; choose a folder outside {diag}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"{out} exists and is not an empty folder; choose another name")
    if not out.parent.is_dir():
        raise ValueError(f"{out.parent} does not exist")


def create(workspace: Path, out: Path) -> Found:
    """Write the backup to the new or empty folder *out*. ValueError or OSError when it cannot; *out* is then unchanged."""
    diag, out = (Path(workspace) / DIAG).resolve(), Path(out).resolve()
    _check_out(diag, out)
    stage = Path(tempfile.mkdtemp(prefix=f"{out.name}.partial-", dir=out.parent))  # readable by the owner only
    try:
        _copy(diag, stage, [n for n in _names(diag) if n in STORE_FILES])
        names = _names(stage) + [n for n in _names(diag) if n not in STORE_FILES]  # listed after the catalog that names them
        _copy(diag, stage, [n for n in names if n not in STORE_FILES])
        entries = _entries(stage)
        if not entries:
            raise ValueError(f"{diag} has no observations to back up")
        files = [{"path": n, "bytes": (stage / n).stat().st_size, "sha256": _digest(stage / n)} for n in sorted(names)]
        manifest = {"kind": KIND, "schema": SCHEMA, "created_at": datetime.now(timezone.utc).isoformat(),
                    "observations": len(entries), "files": files}
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        if out.exists():
            out.rmdir()
        os.replace(stage, out)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return {"folder": out.as_posix(), "observations": len(entries), "images": _image_count(names),
            "attachments": _attachment_count(names),
            "bytes": sum(f["bytes"] for f in files), "missing_images": _missing_images(entries, names)}


def _read_manifest(folder: Path) -> tuple[str, dict[str, str]]:
    """When the backup was made, and `{path: sha256}`. ValueError when the manifest cannot be trusted."""
    path = folder / MANIFEST
    if not path.is_file():
        raise ValueError(f"{folder} is not a finished backup: it has no {MANIFEST}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        kind, schema, created = data["kind"], data["schema"], str(data["created_at"])
        pairs = [(f["path"], f["sha256"]) for f in data["files"]]
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{path} is damaged: {exc}") from exc
    if kind != KIND or schema != SCHEMA:
        raise ValueError(f"{path} is not an observation backup that this version can read")
    names = [name for name, _ in pairs]
    if bad := [str(n) for n in names if not allowed(n)]:
        raise ValueError(f"{path} lists files that a backup never has: {', '.join(bad)}")
    if len(set(names)) != len(names) or store.CATALOG_NAME not in names:
        raise ValueError(f"{path} is damaged: a file is listed twice, or the catalog is not listed")
    return created, dict(pairs)


def _check_files(folder: Path, hashes: dict[str, str]) -> None:
    """ValueError that names each file that is missing, a link, or changed."""
    if bad := [n for n, sha in hashes.items() if not _plain_file(folder, n) or _digest(folder / n) != sha]:
        raise ValueError(f"the backup is damaged; missing or changed: {', '.join(bad)}")


def _compare(current: list[Found], saved: list[Found]) -> Found:
    """IDs that only the current store has, and IDs whose content is different in the backup."""
    def key(entry: Found) -> str:
        return str(entry.get("uid") or entry.get("id"))

    there = {key(e): e for e in saved}
    return {"only_here": [str(e.get("id")) for e in current if key(e) not in there],
            "different": [str(e.get("id")) for e in current if key(e) in there and there[key(e)] != e]}


def preview(workspace: Path, folder: Path) -> Found:
    """Check the backup and say what a restore would do; writes nothing."""
    diag, folder = Path(workspace) / DIAG, Path(folder).resolve()
    created, hashes = _read_manifest(folder)
    _check_files(folder, hashes)
    saved, held = _entries(folder), _names(diag)
    info: Found = {"created_at": created, "observations": len(saved), "images": _image_count(list(hashes)),
                   "attachments": _attachment_count(list(hashes)), "damaged": ""}
    try:
        current = _entries(diag)
    except ValueError as exc:
        current, info["damaged"] = [], str(exc)
    only_catalog = held in ([], [store.CATALOG_NAME])
    return {**info, "current": len(current), **_compare(current, saved),
            "needs_replace": bool(current or info["damaged"] or not only_catalog)}


def _install(source: Path, diag: Path, names: list[str]) -> None:
    """Move *names* into the store, the catalog last, then remove the store files that are not among them."""
    for name in sorted(names, key=lambda n: n == store.CATALOG_NAME):
        (diag / name).parent.mkdir(parents=True, exist_ok=True)
        os.replace(source / name, diag / name)
    for name in set(_names(diag)) - set(names):
        (diag / name).unlink()


def _swap(stage: Path, diag: Path, names: list[str]) -> Path | None:
    """Install the staged files; return the folder with the old ones, None when there were none."""
    old = _names(diag)
    kept = None
    if old:
        kept = Path(tempfile.mkdtemp(prefix=f"replaced-{datetime.now():%Y%m%d-%H%M%S}-", dir=diag))
        _copy(diag, kept, old)
    try:
        _install(stage, diag, names)
    except OSError as exc:
        _put_back(kept, stage / "old", diag, old, exc)
        raise
    return kept


def _put_back(kept: Path | None, back: Path, diag: Path, old: list[str], cause: OSError) -> None:
    """Undo a half-done install; *kept* goes only when every old file is in place again."""
    try:
        if kept:
            _copy(kept, back, old)
        _install(back, diag, old)
    except OSError as exc:
        raise OSError(f"the restore failed ({cause}) and the store is incomplete ({exc}); the old files are in {kept}") from exc
    if kept:
        shutil.rmtree(kept, ignore_errors=True)


def restore(workspace: Path, folder: Path, replace: bool = False) -> Found:
    """Put the backup in place. ValueError when it is damaged, or when the store holds data and *replace* is false."""
    folder = Path(folder).resolve()
    info = preview(workspace, folder)
    if info["needs_replace"] and not replace:
        raise ValueError("this store holds data; add --replace to replace it (the old files are kept)")
    _, hashes = _read_manifest(folder)
    diag = defect_catalog.ensure_diagnostics_dir(Path(workspace))
    stage = Path(tempfile.mkdtemp(prefix="restore-", dir=diag))
    try:
        _copy(folder, stage, list(hashes))
        _check_files(stage, hashes)
        kept = _swap(stage, diag, list(hashes))
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return {**info, "kept": kept.as_posix() if kept else ""}
