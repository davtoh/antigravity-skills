#!/usr/bin/env python3
"""Stdlib Python runner for ``leak-scan --rewrite-kit`` (Windows/POSIX fallback for ``run.sh``)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _patch_dir(branch: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "__" for c in branch)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=False)
    if res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} failed: {res.stderr.strip() or res.returncode}")
    return res.stdout


def _commit_map(clone: Path) -> dict[str, str]:
    lines = (clone / ".git" / "filter-repo" / "commit-map").read_text(encoding="utf-8").splitlines()[1:]
    return {p[0]: p[1] for p in (ln.split() for ln in lines) if len(p) == 2}


def _export_patches(clone: Path, kit: Path, manifest: dict, cmap: dict[str, str]) -> int:
    patches_root = kit / "patches"
    if patches_root.exists():
        shutil.rmtree(patches_root)
    patches_root.mkdir(parents=True, exist_ok=True)
    for br in manifest["branches"]:
        new_base = cmap.get(br["base"], "")
        if not new_base or set(new_base) == {"0"}:
            print("base commit missing from the commit map", file=sys.stderr)
            return 1
        out_dir = patches_root / _patch_dir(br["name"])
        _git(clone, "format-patch", "--quiet", "-o", str(out_dir), f"{new_base}..{br['name']}")
    return 0


def main() -> int:
    kit = Path(__file__).resolve().parent
    manifest = json.loads((kit / "manifest.json").read_text(encoding="utf-8"))
    src = Path(_git(kit, "rev-parse", "--show-toplevel").strip())
    if not shutil.which("git-filter-repo"):
        print("git filter-repo is not installed", file=sys.stderr)
        return 2
    work = Path(tempfile.mkdtemp()).resolve()
    clone = work / "clone"
    _git(work, "clone", "--quiet", "--no-local", str(src), str(clone))
    names = [b["name"] for b in manifest["branches"]]
    for name in names:
        _git(clone, "checkout", "--quiet", "-B", name, f"origin/{name}")
    _git(clone, "filter-repo", "--force", "--quiet", "--replace-text", str(kit / "replacements.txt"),
         "--replace-message", str(kit / "replacements.txt"), "--mailmap", str(kit / "mailmap"))
    cmap = _commit_map(clone)
    if (rc := _export_patches(clone, kit, manifest, cmap)) != 0:
        return rc
    first = cmap.get(manifest["base"], "")
    if not first or set(first) == {"0"}:
        print("base commit missing from the commit map", file=sys.stderr)
        return 1
    _git(clone, "bundle", "create", str(kit / "scrubbed.bundle"), *names, f"^{first}")
    (kit / "clone_path.txt").write_text(f"{clone}\n", encoding="utf-8", newline="\n")
    print(f"Rewritten clone: {clone}")
    print(f'Next: diagnose.py leak-scan --check-kit "{kit}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
