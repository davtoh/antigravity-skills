#!/usr/bin/env python3
"""`observations extension`: build the unpacked browser extension that runs the HUD on strict pages (OBS-021).

Pages with Trusted Types or a tight ``connect-src`` block the pasted snippet. The extension runs the unchanged HUD bundle in the
isolated world. Only its glue lives in ``extension/``; ``hud.js`` and ``tap.js`` are generated here, so they never fork the assets.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import defect_catalog
import observation_assets
import observation_token

ACTIONS = ["extension"]
SOURCE_DIR = Path(__file__).resolve().parent.parent / "extension"
STATIC_FILES = ("bridge.js", "options.html", "options.js", "prelude.js", "settings.js", "sw.js")
README_FILE = "README.md"  # excluded from _digest() so doc edits do not force a store/extension hash mismatch
TAP_ASSETS = ("hud_core.js", "hud_recorder.js")  # what the main-world tap reuses; tap_main.js closes over their functions
OUT_NAME = "hud_extension"


def add_flags(p: Any) -> None:
    p.add_argument("--out", default=None, help=f"extension: output folder (default: <workspace>/.diagnostics/{OUT_NAME}); export: the file to write; backup: the new folder")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def tap_bundle() -> str:
    """Main-world script: the HUD's own request, console and history wrappers, reporting through DOM events."""
    parts = [_text(observation_assets.ASSETS_DIR / name) for name in TAP_ASSETS] + [_text(SOURCE_DIR / "tap_main.js")]
    return "(function (win) {\n'use strict';\nvar H = {};\n" + "\n".join(parts) + "\n})(window);\n"


def _sources() -> dict[str, str]:
    """Every file as built, except that the manifest has no ``version_name`` yet."""
    files = {name: _text(SOURCE_DIR / name) for name in (*STATIC_FILES, "manifest.json")}
    files["hud.js"] = observation_assets.hud_bundle()
    files["tap.js"] = tap_bundle()
    return files


def _digest(files: dict[str, str]) -> str:
    return hashlib.sha256("\0".join(files[k] for k in sorted(files)).encode("utf-8")).hexdigest()[:8]


def extension_build() -> str:
    """Content hash of the extension these sources build. ``OSError`` when they are absent, as in a vendored copy."""
    return _digest(_sources())


def _render_readme(version_name: str) -> str:
    """Stamp the built version under the title without altering the standalone source README."""
    text = _text(SOURCE_DIR / README_FILE)
    head, sep, rest = text.partition("\n")
    return f"{head}\n\n> Built version: `{version_name}`\n{rest}" if sep else f"{text}\n\n> Built version: `{version_name}`\n"


def extension_files() -> dict[str, str]:
    """Every file of the unpacked extension. ``version_name`` ends in the build hash: chrome://extensions shows it, and sw.js compares
    it with ``extension_build`` of the store's ``/health`` (OBS-059). ``README.md`` is added after hashing."""
    files = _sources()
    manifest = json.loads(files["manifest.json"])
    manifest["version_name"] = f"{manifest['version']} ({_digest(files)})"
    files["manifest.json"] = json.dumps(manifest, indent=2) + "\n"
    files[README_FILE] = _render_readme(manifest["version_name"])
    return files


def _manifest(out: Path) -> dict[str, Any]:
    try:
        found = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _is_ours(out: Path, name: str) -> bool:
    return _manifest(out).get("name") == name


def _other_build(ws: Path, built: dict[str, Any]) -> dict[str, str] | None:
    """The build in the default folder, when this one went elsewhere: the browser may still run that copy."""
    default = ws.resolve() / defect_catalog.DIAGNOSTICS_DIRNAME / OUT_NAME
    version = _manifest(default).get("version_name")
    if not version or default.resolve() == Path(built["path"]).resolve():
        return None
    return {"path": str(default), "version_name": str(version)}


def build(out: Path) -> dict[str, Any]:
    """Write the extension into ``out``; refuses a folder that holds something else."""
    files = extension_files()
    manifest = json.loads(files["manifest.json"])
    if out.exists() and (not out.is_dir() or (any(out.iterdir()) and not _is_ours(out, manifest["name"]))):
        raise ValueError(f"{out} already holds something else; choose an empty folder with --out")
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    return {"path": str(out), "version_name": manifest["version_name"], "files": sorted(files)}


def _extension(ws: Path, a: Any) -> int:
    try:
        if not ws.is_dir():
            raise ValueError(f"workspace '{ws}' does not exist")
        out = Path(a.out).resolve() if a.out else defect_catalog.ensure_diagnostics_dir(ws) / OUT_NAME
        built = build(out)
    except (OSError, ValueError) as exc:
        print(f"[diagnose observations extension] Error: {exc}", flush=True)
        return 2
    other = _other_build(ws, built)
    if a.json:
        print(json.dumps({**built, "other_build": other}, indent=2))
        return 0
    print(f"Built {built['version_name']} in {built['path']}")
    if other:
        print(f"Another build exists: {other['path']} ({other['version_name']}). Check on the extensions page which folder the browser loaded.")
    print("1. Open chrome://extensions (Edge: edge://extensions), turn on Developer mode, Load unpacked, choose that folder.")
    print(f"2. In the options page set the store address and, if it asks for one, the token from .diagnostics/{observation_token.TOKEN_NAME}.")
    print("3. Open a page and click the toolbar icon.")
    print(f"After a rebuild: press Reload on the extensions page (the entry loaded from {built['path']}), reload the tab, "
          "then click the toolbar icon again.")
    return 0


HANDLERS = {"extension": _extension}
