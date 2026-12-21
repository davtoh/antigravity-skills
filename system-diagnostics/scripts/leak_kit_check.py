#!/usr/bin/env python3
"""``leak-scan --check-kit <dir>``: verify the clone a scrub kit's ``run.sh`` rewrote.

Checks (each reported ``PASS``/``FAIL``/``INFO``; leaking text is never printed):

* ``count``: each branch holds as many commits as before (a scrub that empties a commit would drop it).
* ``tree``: when the old tip's net diff was already clean (the scrub is committed), the rewritten tip tree equals the old one.
* ``leaks``: a per-commit scan of every rewritten branch (diffs, messages, identities) finds nothing.
* ``am``: the ``format-patch`` series, applied in stack order with ``git am``, give the same trees as the branches.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import leak_identity
import leak_scan
from leak_guard import RuleSet
from leak_scan import GitError, run_git

Result = tuple[str, str, str]  # (PASS|FAIL|INFO, check name, detail)
_AM_ID = ("-c", "user.name=scrub-kit", "-c", "user.email=kit@example.test", "-c", "commit.gpgsign=false")


def patch_dir(branch: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "__" for c in branch)


def load_manifest(kit: Path) -> dict:
    return json.loads((kit / "manifest.json").read_text(encoding="utf-8"))


def read_commit_map(clone: Path) -> dict[str, str]:
    lines = (clone / ".git" / "filter-repo" / "commit-map").read_text(encoding="utf-8").splitlines()[1:]
    return {parts[0]: parts[1] for parts in (ln.split() for ln in lines) if len(parts) == 2}


def _new_base(cmap: dict[str, str], old: str) -> str:
    new = cmap.get(old, "")
    if not new or set(new) == {"0"}:
        raise GitError(f"base commit {old[:12]} is missing from the rewrite's commit map")
    return new


def check_counts(clone: Path, manifest: dict, cmap: dict[str, str]) -> list[Result]:
    out = []
    for br in manifest["branches"]:
        now = int(run_git(clone, "rev-list", "--count", f"{_new_base(cmap, br['base'])}..{br['name']}").strip())
        ok = now == br["count"]
        out.append(("PASS" if ok else "FAIL", f"count {br['name']}", f"{now} commit(s), was {br['count']}"))
    return out


def check_tree(clone: Path, manifest: dict) -> Result:
    last = manifest["branches"][-1]
    same = run_git(clone, "rev-parse", f"{last['name']}^{{tree}}").strip() == last["tree"]
    if not manifest["net_clean"]:
        return ("INFO", "tree", f"scrub not committed in the old tip; tree {'is unchanged' if same else 'differs, as expected'}")
    return ("PASS" if same else "FAIL", "tree", "rewritten tip tree equals the old one" if same else "tip tree changed although the old tip was clean")


def check_leaks(clone: Path, manifest: dict, cmap: dict[str, str], ruleset: RuleSet) -> list[Result]:
    out = []
    for br in manifest["branches"]:
        rng = f"{_new_base(cmap, br['base'])}..{br['name']}"
        hits = (leak_scan.scan_commit_diffs(clone, rng, ruleset) + leak_scan.scan_messages(clone, rng, ruleset)
                + leak_identity.scan_range_identities(clone, rng, ruleset))
        out.append(("PASS" if not hits else "FAIL", f"leaks {br['name']}", f"{len(hits)} hit(s) in {rng.split('..')[1]}"))
    return out


def _am(work: Path, patches: list[Path]) -> bool:
    res = subprocess.run(["git", *_AM_ID, "am", "--quiet", *map(str, patches)], cwd=work, capture_output=True, check=False)
    if res.returncode != 0:
        subprocess.run(["git", "am", "--abort"], cwd=work, capture_output=True, check=False)
    return res.returncode == 0


def check_am(clone: Path, kit: Path, manifest: dict, cmap: dict[str, str]) -> list[Result]:
    work = Path(tempfile.mkdtemp()).resolve()
    out: list[Result] = []
    try:
        subprocess.run(["git", "clone", "--quiet", "--no-local", str(clone), str(work / "w")], check=True, capture_output=True)
        wt = work / "w"
        run_git(wt, "checkout", "--quiet", "--detach", _new_base(cmap, manifest["branches"][0]["base"]))
        for br in manifest["branches"]:
            patches = sorted((kit / "patches" / patch_dir(br["name"])).glob("*.patch"))
            ok = bool(patches or br["count"] == 0) and (not patches or _am(wt, patches))
            same = ok and run_git(wt, "rev-parse", "HEAD^{tree}").strip() == run_git(clone, "rev-parse", f"{br['name']}^{{tree}}").strip()
            out.append(("PASS" if same else "FAIL", f"am {br['name']}", f"{len(patches)} patch(es) {'give the same tree' if same else 'do not reproduce the branch tree'}"))
    except (GitError, subprocess.CalledProcessError, OSError) as exc:
        out.append(("FAIL", "am", f"could not run: {exc}"))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def check_kit(root: Path, kit: Path, clone_arg: str | None, ruleset: RuleSet) -> list[Result]:
    manifest = load_manifest(kit)
    clone = Path(clone_arg or (kit / "clone_path.txt").read_text(encoding="utf-8").strip()).resolve()
    cmap = read_commit_map(clone)
    return [*check_counts(clone, manifest, cmap), check_tree(clone, manifest),
            *check_leaks(clone, manifest, cmap, ruleset), *check_am(clone, kit, manifest, cmap)]


def render(results: list[Result]) -> int:
    for status, name, detail in results:
        print(f"  {status:4}  {name}: {detail}")
    failed = sum(1 for r in results if r[0] == "FAIL")
    print(f"[leak-scan] check-kit: {'all checks passed' if not failed else f'{failed} check(s) FAILED'}.")
    return 1 if failed else 0
