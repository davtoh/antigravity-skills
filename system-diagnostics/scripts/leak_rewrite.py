#!/usr/bin/env python3
"""``leak-scan --range A..B --rewrite-kit <dir under .diagnostics/>``: a guided history scrub that never touches your repo.

The kit holds leaking text, so it must live under the git-ignored ``.diagnostics/`` and is never printed:

* ``leaks.txt``: every unique leaking line with the first commit that has it.
* ``replacements.txt``: a draft for ``git filter-repo --replace-text`` and ``--replace-message``, one commented
  ``literal==>FILL_IN`` line per hit; uncomment each and set the replacement.
* ``mailmap``: a draft for identity hits (``# Proper Name <proper@example.test> Old Name <old@address>``).
* ``run.sh``: clones the branches into a temp dir, runs ``git filter-repo`` there, writes one ``format-patch``
  series per branch and one bundle into the kit, and records the clone in ``clone_path.txt``.
* ``run_kit.py``: stdlib Python fallback for ``run.sh`` (usable on Windows hosts without POSIX ``sh``/``awk``/``mktemp``).
* ``manifest.json``: shas, commit counts and tree of the old branches (the baseline ``--check-kit`` compares to).

``--check-kit <dir>`` (``leak_kit_check.py``) then verifies the rewritten clone. GitHub keeps old SHAs reachable
after a force-push until support purges them: treat the old commits as published.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

import leak_guard
import leak_kit_check
import leak_scan
from leak_guard import RuleSet
from leak_scan import GitError, run_git

_SHOW = ("show", "-U0", "--format=", "--no-color", "--no-ext-diff", "--text")


@dataclass
class Findings:
    lines: dict[str, tuple[str, str, str]] = field(default_factory=dict)   # text -> (sha, where, rule ids)
    literals: dict[str, tuple[str, str]] = field(default_factory=dict)     # matched text -> (rule id, sha)
    identities: dict[tuple[str, str], str] = field(default_factory=dict)   # (name, email) -> sha


def _note(found: Findings, text: str, where: str, sha: str, ruleset: RuleSet) -> bool:
    matches = leak_guard.find_matches(text, ruleset)
    for rule, literal in matches:
        found.literals.setdefault(literal, (rule.rid, sha))
    if matches:
        found.lines.setdefault(text.strip(), (sha[:12], where, ",".join(sorted({r.rid for r, _ in matches}))))
    return bool(matches)


def collect(root: Path, rev_range: str, ruleset: RuleSet) -> Findings:
    """Leaks of each commit of the range (diff lines, message lines, identities), oldest commit first."""
    found = Findings()
    for sha in run_git(root, "rev-list", "--reverse", "--no-merges", rev_range).split():
        for where, text in leak_scan.added_lines(run_git(root, *_SHOW, sha)):
            _note(found, text, where, sha, ruleset)
        for num, text in enumerate(run_git(root, "show", "-s", "--format=%B", sha).splitlines(), 1):
            _note(found, text, f"message:{num}", sha, ruleset)
        n_a, e_a, n_c, e_c = (run_git(root, "show", "-s", "--format=%an%x1f%ae%x1f%cn%x1f%ce", sha).rstrip("\n").split("\x1f") + ["", "", "", ""])[:4]
        for name, email in ((n_a, e_a), (n_c, e_c)):
            if any(leak_guard.find_matches(v, ruleset) for v in (name, email) if v):
                found.identities.setdefault((name, email), sha)
    return found


def _head_branch(root: Path, tip_spec: str) -> str:
    try:
        return run_git(root, "symbolic-ref", "--short", "HEAD").strip()
    except GitError:
        raise GitError(f"HEAD is detached for range tip {tip_spec or 'HEAD'!r}; pass --branches B1,B2") from None


def _default_branch_names(root: Path, tip_spec: str, tip: str, branches: str | None) -> list[str]:
    explicit = [b.strip() for b in (branches or "").split(",") if b.strip()]
    if explicit:
        return explicit
    if not tip_spec or tip_spec == "HEAD":
        return [_head_branch(root, tip_spec)]
    try:
        run_git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{tip_spec}")
        return [tip_spec]
    except GitError:
        pass
    current = _head_branch(root, tip_spec)
    if run_git(root, "rev-parse", "--verify", f"refs/heads/{current}").strip() == tip:
        return [current]
    raise GitError(f"range tip {tip_spec!r} is not a local branch; pass --branches B1,B2 or checkout that branch")


def _reject_merges(root: Path, rev_range: str) -> None:
    merges = run_git(root, "rev-list", "--merges", rev_range).split()
    if merges:
        sample = ", ".join(s[:12] for s in merges[:3])
        raise GitError(
            f"range {rev_range} contains {len(merges)} merge commit(s) ({sample}); "
            "flat format-patch scrub kits require a linear history (rebase or pass a merge-free sub-range)"
        )


def resolve_stack(root: Path, rev_range: str, branches: str | None) -> dict:
    """Manifest core: base, tip and, per stacked branch, ``name``/``base``/``tip``/``count``/``tree``. Raises ``GitError``."""
    base_spec, sep, tip_spec = rev_range.partition("..")
    if not sep or tip_spec.startswith(".") or not base_spec:
        raise GitError("--rewrite-kit needs a two-dot range A..B")
    _reject_merges(root, rev_range)
    base, tip = (run_git(root, "rev-parse", "--verify", s or "HEAD").strip() for s in (base_spec, tip_spec))
    names = _default_branch_names(root, tip_spec, tip, branches)
    out, prev = [], base
    for name in names:
        head = run_git(root, "rev-parse", "--verify", f"refs/heads/{name}").strip()
        try:
            run_git(root, "merge-base", "--is-ancestor", prev, head)
        except GitError:
            raise GitError(f"branch {name} does not sit on top of the previous one in the stack") from None
        count = int(run_git(root, "rev-list", "--count", f"{prev}..{head}").strip())
        out.append({"name": name, "base": prev, "tip": head, "count": count, "tree": run_git(root, "rev-parse", f"{head}^{{tree}}").strip()})
        prev = head
    if prev != tip:
        raise GitError(f"the last branch ({names[-1]}) is not the tip of {rev_range}")
    return {"base": base, "tip": tip, "branches": out}


def _replacements(found: Findings) -> str:
    head = ("# Draft for: git filter-repo --replace-text <this file> --replace-message <this file>\n"
            "# Uncomment each line and replace FILL_IN with a neutral placeholder (<host app>, /app/page, example.test).\n")
    ordered = sorted(found.literals, key=lambda lit: (-len(lit), lit))
    return head + "".join(f"#{lit}==>FILL_IN\n" for lit in ordered)


def _mailmap(found: Findings) -> str:
    head = "# Draft for: git filter-repo --mailmap <this file>. Uncomment and set the proper identity.\n"
    return head + "".join(f"# Proper Name <proper@example.test> {n} <{e}>\n" for n, e in found.identities)


def _leaks(found: Findings) -> str:
    return "".join(f"{sha} {where} [{rules}] {text}\n" for text, (sha, where, rules) in found.lines.items())


def _run_sh(manifest: dict) -> str:
    names = " ".join(shlex.quote(b["name"]) for b in manifest["branches"])
    blocks = "".join(
        f"NB=$(map {b['base']}) && [ -n \"$NB\" ] || {{ echo 'base commit missing from the commit map' >&2; exit 1; }}\n"
        f"git format-patch --quiet -o \"$KIT/patches/{leak_kit_check.patch_dir(b['name'])}\" \"$NB..\"{shlex.quote(b['name'])}\n"
        for b in manifest["branches"])
    return f"""#!/bin/sh
# Generated by leak-scan --rewrite-kit. Rewrites a CLONE in a temp dir; the repository it came from is never touched.
set -eu
KIT=$(cd "$(dirname "$0")" && pwd)
SRC=$(git -C "$KIT" rev-parse --show-toplevel)
command -v git-filter-repo >/dev/null 2>&1 || {{ echo 'git filter-repo is not installed' >&2; exit 2; }}
WORK=$(mktemp -d)
git clone --quiet --no-local "$SRC" "$WORK/clone"
cd "$WORK/clone"
for b in {names}; do git checkout --quiet -B "$b" "origin/$b"; done
git filter-repo --force --quiet --replace-text "$KIT/replacements.txt" --replace-message "$KIT/replacements.txt" --mailmap "$KIT/mailmap"
map() {{ awk -v s="$1" 'NR>1 && $1==s {{print $2}}' .git/filter-repo/commit-map; }}
rm -rf "$KIT/patches" && mkdir -p "$KIT/patches"
{blocks}FIRST=$(map {manifest['base']})
git bundle create "$KIT/scrubbed.bundle" {names} "^$FIRST" >/dev/null 2>&1
printf '%s\\n' "$WORK/clone" > "$KIT/clone_path.txt"
echo "Rewritten clone: $WORK/clone"
echo "Next: diagnose.py leak-scan --check-kit \\"$KIT\\""
"""


def _run_py() -> str:
    return (Path(__file__).resolve().parent / "leak_kit_runner.py").read_text(encoding="utf-8")


def write_kit(root: Path, kit: Path, rev_range: str, branches: str | None, ruleset: RuleSet) -> tuple[Findings, dict]:
    manifest = resolve_stack(root, rev_range, branches)
    manifest.update(range=rev_range, net_clean=not leak_scan.scan_net(root, rev_range, ruleset))
    found = collect(root, rev_range, ruleset)
    kit.mkdir(parents=True, exist_ok=True)
    for rel, text in (("leaks.txt", _leaks(found)), ("replacements.txt", _replacements(found)), ("mailmap", _mailmap(found)),
                      ("run.sh", _run_sh(manifest)), ("run_kit.py", _run_py()), ("manifest.json", json.dumps(manifest, indent=2) + "\n")):
        (kit / rel).write_text(text, encoding="utf-8", newline="\n")
    (kit / "run.sh").chmod(0o755)
    (kit / "run_kit.py").chmod(0o755)
    return found, manifest


def _kit_dir(root: Path, spec: str) -> Path | None:
    kit = Path(spec) if Path(spec).is_absolute() else root / spec
    kit = kit.resolve()
    return kit if (root / ".diagnostics").resolve() in kit.parents else None


def cmd_kit(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    spec = args.check_kit or args.rewrite_kit
    kit = _kit_dir(root, spec)
    if kit is None or (args.check_kit and args.rewrite_kit):
        print("[leak-scan] error: pass one kit directory under .diagnostics/ (it holds leaking text).", file=sys.stderr)
        return 2
    if args.rewrite_kit and not args.range:
        print("[leak-scan] error: --rewrite-kit needs --range A..B.", file=sys.stderr)
        return 2
    try:
        ruleset = leak_guard.load_rules(root)
        if args.check_kit:
            return leak_kit_check.render(leak_kit_check.check_kit(root, kit, args.clone, ruleset))
        found, manifest = write_kit(root, kit, args.range, args.branches, ruleset)
    except (ValueError, GitError, OSError, KeyError) as exc:
        print(f"[leak-scan] error: {exc}", file=sys.stderr)
        return 2
    print(f"[leak-scan] kit written to {kit}: {len(found.lines)} leaking line(s), {len(found.literals)} distinct match(es), "
          f"{len(found.identities)} identit(y/ies), {len(manifest['branches'])} branch(es).")
    print("  1. Edit replacements.txt and mailmap (uncomment, fill in).  2. sh run.sh (or python run_kit.py)  3. leak-scan --check-kit <dir>")
    print("  The kit holds leaking text: never commit it. GitHub keeps old SHAs reachable after a force-push until support purges them.")
    return 0
