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
TAP_ASSETS = ("hud_core.js", "hud_recorder.js")  # what the main-world tap reuses; tap_main.js closes over their functions
OUT_NAME = "hud_extension"


def add_flags(p: Any) -> None:
    p.add_argument("--out", default=None, help=f"extension: output folder (default: <workspace>/.diagnostics/{OUT_NAME})")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def tap_bundle() -> str:
    """Main-world script: the HUD's own request, console and history wrappers, reporting through DOM events."""
    parts = [_text(observation_assets.ASSETS_DIR / name) for name in TAP_ASSETS] + [_text(SOURCE_DIR / "tap_main.js")]
    return "(function (win) {\n'use strict';\nvar H = {};\n" + "\n".join(parts) + "\n})(window);\n"


def extension_files() -> dict[str, str]:
    """Every file of the unpacked extension. ``version_name`` ends in a content hash, so a stale install shows on chrome://extensions."""
    files = {name: _text(SOURCE_DIR / name) for name in STATIC_FILES}
    files["hud.js"] = observation_assets.hud_bundle()
    files["tap.js"] = tap_bundle()
    manifest = json.loads(_text(SOURCE_DIR / "manifest.json"))
    digest = hashlib.sha256("\0".join(files[k] for k in sorted(files)).encode("utf-8")).hexdigest()[:8]
    manifest["version_name"] = f"{manifest['version']} ({digest})"
    files["manifest.json"] = json.dumps(manifest, indent=2) + "\n"
    return files


def _is_ours(out: Path, name: str) -> bool:
    try:
        found = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(found, dict) and found.get("name") == name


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
    if a.json:
        print(json.dumps(built, indent=2))
        return 0
    print(f"Built {built['version_name']} in {built['path']}")
    print("1. Open chrome://extensions (Edge: edge://extensions), turn on Developer mode, Load unpacked, choose that folder.")
    print(f"2. In the options page set the store address and, if it asks for one, the token from .diagnostics/{observation_token.TOKEN_NAME}.")
    print("3. Open a page and click the toolbar icon.")
    print(f"After a rebuild: press Reload on the extensions page (the entry loaded from {built['path']}), reload the tab, "
          "then click the toolbar icon again.")
    return 0


HANDLERS = {"extension": _extension}
