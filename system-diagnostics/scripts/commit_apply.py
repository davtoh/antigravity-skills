#!/usr/bin/env python3
"""One commit path for ``commit-hint --commit <id>`` and ``plan_engine advance``/``init``: what to commit, its id, the commit.

* ``change_set`` decides the files: the staged set, or every change when nothing is staged.
* ``fingerprint`` is the id a person approves: the message, the paths and their content. Any edit changes it.
* ``apply`` stages exactly those paths when the index was empty and runs ``git commit -F -``; it refuses first on a
  placeholder title, a leak, a merge/rebase/cherry-pick in progress or a clean tree. A failing git hook passes through
  with git's exit code and stderr, and the paths it staged are unstaged again.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import leak_scan

TITLE_PLACEHOLDER = "<imperative description: pass --title>"
IGNORED = (".diagnostics/", ".frontier/", ".refactor/", "__pycache__/")
STORE = Path(".frontier") / "last_commit.json"
MAX_HINTS = 10
PLAN_SOURCE = "plan_engine"
_TRAILER = re.compile(r"(?:Verification|Plan-Milestone): ")
_IN_PROGRESS = {"MERGE_HEAD": "a merge", "CHERRY_PICK_HEAD": "a cherry-pick", "REVERT_HEAD": "a revert",
                "rebase-merge": "a rebase", "rebase-apply": "a rebase"}


def _git(root: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "--literal-pathspecs", *args], cwd=root, input=stdin, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)


def parse_porcelain_z(raw: str) -> list[tuple[str, str]]:
    """Parse ``git status --porcelain=v1 -z`` into ``(status, path)`` pairs (rename keeps the new path)."""
    parts, out, i = raw.split("\0"), [], 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        status, path = entry[:2], entry[3:]
        if status[0] in "RC":
            i += 1  # skip the original path that follows a rename/copy
        if not any(tok in f"{path}/" or path.startswith(tok) for tok in IGNORED):
            out.append((status, path))
    return out


def is_staged(status: str) -> bool:
    return status[0] not in " ?!"


def change_set(root: Path) -> tuple[list[tuple[str, str]], bool] | None:
    """``(changes, staged)``: the staged entries when any are staged, else every change; None when git cannot read."""
    try:
        res = _git(root, "status", "--porcelain=v1", "-z", "-uall")
    except OSError:
        return None
    if res.returncode != 0:
        return None
    changes = parse_porcelain_z(res.stdout)
    staged = [c for c in changes if is_staged(c[0])]
    return (staged, True) if staged else (changes, False)


def path_blobs(root: Path, paths: list[str], staged: bool = False) -> dict[str, str]:
    """Per-path blob SHA (or ``deleted``) in the working tree or staged index."""
    if not paths:
        return {}
    if staged:
        res = _git(root, "ls-files", "-s", "-z", "--", *paths)
        blobs: dict[str, str] = {}
        if res.returncode == 0:
            for entry in res.stdout.split("\0"):
                if "\t" in entry:
                    meta, p = entry.split("\t", 1)
                    cols = meta.split()
                    if len(cols) >= 2:
                        blobs[p] = cols[1]
        return {p: blobs.get(p, "deleted") for p in paths}
    present = [p for p in paths if (root / p).is_file()]
    res = _git(root, "hash-object", "--stdin-paths", stdin="".join(f"{p}\n" for p in present)) if present else None
    blobs = dict(zip(present, res.stdout.split())) if res and res.returncode == 0 else {}
    return {p: blobs.get(p, "deleted") for p in paths}


def _content_hashes(root: Path, paths: list[str]) -> list[str]:
    """Working-tree blob per path; a deleted path hashes as ``deleted``."""
    blobs = path_blobs(root, paths, staged=False)
    return [f"{p}\0{blobs.get(p, 'deleted')}" for p in paths]


def index_matches_worktree(root: Path, paths: list[str]) -> bool:
    """True when the staged index matches the working tree for ``paths``."""
    return bool(paths) and _git(root, "diff", "--quiet", "--", *paths).returncode == 0


def fingerprint(root: Path, message: str, paths: list[str], staged: bool) -> str:
    """12-hex id of the message, the paths and their content (the index tree when committing what is staged)."""
    content = [_git(root, "write-tree").stdout.strip()] if staged else _content_hashes(root, sorted(paths))
    payload = "\0\0".join([message, "staged" if staged else "all", *sorted(paths), *content])
    return hashlib.sha256(payload.encode("utf-8", "replace")).hexdigest()[:12]


def make_record(root: Path, message: str, changes: list[tuple[str, str]], staged: bool, source: str = "") -> dict[str, Any]:
    """What ``save`` keeps: id, message, paths, staged, blobs; a ``plan_engine`` message also keeps source and HEAD."""
    paths = [p for _, p in changes]
    rec: dict[str, Any] = {
        "id": fingerprint(root, message, paths, staged),
        "message": message,
        "paths": paths,
        "staged": staged,
        "blobs": path_blobs(root, paths, staged),
    }
    return {**rec, "source": source, "head": head(root)} if source else rec


def save(root: Path, record: dict[str, Any]) -> None:
    """Keep the last hint at top level and the last ``MAX_HINTS`` hints in ``hints`` (local, never committed)."""
    existing = load(root)
    hints: dict[str, Any] = dict(existing["hints"]) if isinstance(existing.get("hints"), dict) else {}
    old_id = str(existing.get("id") or "")
    if old_id and old_id not in hints and existing.get("message"):
        hints[old_id] = {k: v for k, v in existing.items() if k != "hints"}
    clean = {k: v for k, v in record.items() if k != "hints"}
    new_id = str(clean.get("id") or "")
    if new_id:
        hints.pop(new_id, None)
        hints[new_id] = clean
    while len(hints) > MAX_HINTS:
        hints.pop(next(iter(hints)))
    path = root / STORE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**clean, "hints": hints}, indent=2) + "\n", encoding="utf-8", newline="\n")


def lookup(root: Path, commit_id: str) -> dict[str, Any]:
    """Find a saved hint by id in ``hints``, falling back to a legacy single-record top level."""
    stored = load(root)
    hints = stored.get("hints")
    if isinstance(hints, dict) and isinstance(hints.get(commit_id), dict):
        return hints[commit_id]
    if stored.get("id") == commit_id:
        return {k: v for k, v in stored.items() if k != "hints"}
    return {}


def _all_changes(root: Path) -> list[tuple[str, str]]:
    """All tracked/untracked changes ignoring ``IGNORED`` (even when unrelated files are staged)."""
    res = _git(root, "status", "--porcelain=v1", "-z", "-uall")
    return parse_porcelain_z(res.stdout) if res.returncode == 0 else []


def _match_legacy(root: Path, rec: dict[str, Any], paths: list[str], staged: bool,
                  commit_id: str, warn: str) -> tuple[str, list[str]]:
    msg = str(rec.get("message") or "")
    rec_paths = list(rec.get("paths") or [])
    if rec_paths == paths and not rec.get("staged") and staged and fingerprint(root, msg, paths, False) == commit_id and index_matches_worktree(root, paths):
        return "normal", [warn]
    return "", []


def _match_scoped(root: Path, rec: dict[str, Any], changes: list[tuple[str, str]],
                  staged: bool, warn: str) -> tuple[str, list[str]]:
    rec_paths = list(rec.get("paths") or [])
    rec_blobs = rec["blobs"]
    rec_staged = bool(rec.get("staged"))
    full = _all_changes(root) if staged else changes
    changed_set = {p for _, p in full}
    if not any(p in changed_set for p in rec_paths):
        return "", []
    cur_staged = {p for s, p in full if is_staged(s)}
    other_staged = any(p not in rec_paths for p in cur_staged)
    if rec.get("source") == PLAN_SOURCE and not other_staged:
        return "", []
    if not rec_staged:
        if path_blobs(root, rec_paths, staged=False) != rec_blobs:
            return "", []
        rec_cur_staged = [p for p in rec_paths if p in cur_staged]
        if rec_cur_staged and not index_matches_worktree(root, rec_cur_staged):
            return "", []
        mode = "scoped" if (other_staged or [p for _, p in full] != rec_paths) else "normal"
        return mode, ([warn] if rec_cur_staged else [])
    if path_blobs(root, rec_paths, staged=True) != rec_blobs or not all(p in cur_staged for p in rec_paths):
        return "", []
    if other_staged and not index_matches_worktree(root, rec_paths):
        return "", []
    return ("scoped" if other_staged else "normal"), []


def match_hint(root: Path, rec: dict[str, Any], changes: list[tuple[str, str]], staged: bool,
               commit_id: str) -> tuple[str, list[str]]:
    """Return ``(mode, warnings)`` where ``mode`` is ``''``, ``'normal'``, or ``'scoped'``."""
    msg = str(rec.get("message") or "")
    paths = [p for _, p in changes]
    rec_paths = list(rec.get("paths") or [])
    if rec.get("id") != commit_id or not rec_paths:
        return "", []
    rec_staged = bool(rec.get("staged"))
    if rec_paths == paths and rec_staged == staged and fingerprint(root, msg, paths, staged) == commit_id:
        return "normal", []
    warn = (f"[commit-hint] WARNING: files were staged after hint {commit_id} was generated; "
            "paths and contents still match, committing staged changes.")
    if not isinstance(rec.get("blobs"), dict):
        return _match_legacy(root, rec, paths, staged, commit_id, warn)
    return _match_scoped(root, rec, changes, staged, warn)


def load(root: Path) -> dict[str, Any]:
    try:
        data = json.loads((root / STORE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def head(root: Path) -> str:
    """Full SHA of HEAD ('' before the first commit or outside git)."""
    res = _git(root, "rev-parse", "-q", "--verify", "HEAD")
    return res.stdout.strip() if res.returncode == 0 else ""


def plan_message(root: Path) -> str:
    """The message ``plan_engine advance``/``init`` saved, while nothing was committed since ('' otherwise).

    A milestone's commit also carries the retrospective written after ``advance``, so its id goes stale on purpose;
    ``commit-hint`` then keeps this message (``Plan-Milestone`` included) and only prints a fresh id.
    """
    stored = load(root)
    message = str(stored.get("message") or "")
    return message if stored.get("source") == PLAN_SOURCE and stored.get("head") == head(root) else ""


def names_plan(message: str, plan: str) -> bool:
    """True when ``message`` belongs to the plan file ``plan``: its ``Plan-Milestone:`` slug, else its subject's scope."""
    found = re.search(r"^Plan-Milestone: (.+)#\d+$", message, re.M) or re.match(r"\w+\(([^)]+)\)", message)
    return bool(found) and found[1].replace("_", "-") == Path(plan).stem.replace("_", "-")


def revise(message: str, why: str | None, verify: str | None) -> str:
    """``message`` with only its reason and/or ``Verification:`` line replaced (added when missing)."""
    subject, *rest = message.rstrip("\n").split("\n")
    start = next((i for i, ln in enumerate(rest) if _TRAILER.match(ln)), len(rest))
    reason, trailers = "\n".join(rest[:start]).strip(), rest[start:]
    if verify:
        trailers = [f"Verification: {verify}"] + [ln for ln in trailers if not ln.startswith("Verification:")]
    parts = [subject, (why or "").strip() or reason, "\n".join(trailers)]
    return "\n\n".join(p for p in parts if p)


def in_progress(root: Path) -> str:
    """Name of the git operation in progress ('' when none)."""
    res = _git(root, "rev-parse", "--absolute-git-dir")
    git_dir = Path(res.stdout.strip()) if res.returncode == 0 else None
    return next((what for name, what in _IN_PROGRESS.items() if git_dir and (git_dir / name).exists()), "")


def with_trailers(message: str, trailers: list[str]) -> str:
    """Trailers join the message's last paragraph (``Verification:`` is already a trailer line)."""
    extra = [t.strip() for t in trailers if t.strip()]
    return "\n".join([message.rstrip("\n"), *extra])


def refusal(root: Path, message: str, paths: list[str]) -> str:
    """Why this commit must not run ('' when it may)."""
    if not paths:
        return "working tree clean; nothing to commit"
    if TITLE_PLACEHOLDER in message.splitlines()[0]:
        return "the subject is still a placeholder; re-run commit-hint with --title"
    if what := in_progress(root):
        return f"{what} is in progress; finish or abort it first"
    hits, error = leak_scan.gate(root, message)
    if error:
        return f"leak-scan could not run ({error})"
    if hits:
        return "leak-scan found client data:\n" + "\n".join(f"  {h.render()}" for h in hits)
    return ""


def apply(root: Path, message: str, paths: list[str], staged: bool, trailers: list[str] | None = None,
          edit: bool = False, only_paths: bool = False) -> int:
    """Commit; 0 with the new SHA printed, 5 on a refusal, git's own exit code when git fails."""
    full = with_trailers(message, trailers or [])
    if why := refusal(root, full, paths):
        print(f"[commit-hint] REFUSED: {why}")
        return 5
    if not staged:
        added = _git(root, "add", "-A", "--", *paths)
        if added.returncode != 0:
            print(added.stderr.rstrip())
            return added.returncode
    res = _commit(root, full, edit, paths if only_paths else None)
    if res.returncode != 0:
        print((res.stderr or res.stdout or "").rstrip())
        if not staged:
            _git(root, "reset", "-q", "--", *paths)
        return res.returncode
    sha = _git(root, "rev-parse", "--short", "HEAD").stdout.strip()
    print(f"[commit-hint] committed {sha} {full.splitlines()[0]}")
    return 0


def _commit(root: Path, message: str, edit: bool, paths: list[str] | None = None) -> subprocess.CompletedProcess:
    extra = ["--only", "--", *paths] if paths else []
    if not edit:
        return _git(root, "commit", "-q", "-F", "-", *extra, stdin=message)
    git_dir = Path(_git(root, "rev-parse", "--absolute-git-dir").stdout.strip())
    draft = git_dir / "COMMIT_HINT_MSG"
    draft.write_text(message + "\n", encoding="utf-8", newline="\n")
    try:  # the editor needs the terminal, so the message comes from a file, not stdin
        return subprocess.run(["git", "--literal-pathspecs", "commit", "-q", "-e", "-F", str(draft), *extra], cwd=root,
                              check=False, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
    finally:
        draft.unlink(missing_ok=True)
