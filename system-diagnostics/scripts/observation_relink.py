#!/usr/bin/env python3
"""`observations relink`: repair stored commit ids that no branch contains (after a rebase or a history rewrite).

A stored commit is replaced only by the single branch commit with the same subject and the same changes.
Two such commits are listed, never chosen. Without `--apply` nothing is written; `--undo` reverses the last
`--apply`, except for values that changed since. Python standard library only.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any

import observation_commit_repo as commit_repo
import observation_link as store_link
import observation_store as store

SCRIPTS_DIR = Path(__file__).resolve().parent
ACTIONS = ["relink"]
FIELDS = ("linked_commit", "base_commit")
UNDO_NAME = "observation_relink_undo.json"
_STORED = re.compile(r"(pending:)?([0-9a-f]{7,40})")
TIMEOUT = 60


def add_flags(p: Any) -> None:
    p.add_argument("--apply", action="store_true", help="relink/projects/import/restore: save the change (default: only show it)")
    p.add_argument("--undo", action="store_true", help="relink: reverse the last --apply")


def _git(top: Path, *args: str) -> bytes | None:
    """Raw output of a git command (diffs are not always UTF-8); None when it fails."""
    try:
        done = subprocess.run(["git", *args], cwd=top, capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _text(raw: bytes | None) -> str:
    return (raw or b"").decode("utf-8", "replace").strip()


def _patch_id(top: Path, sha: str) -> str:
    """Hash of the commit's changes, equal after a rebase; '' for merges and empty commits, which match nothing.

    Only line numbers and blob ids are left out. `git patch-id` also ignores indentation, which is a real change in Python.
    """
    diff = _git(top, "diff-tree", "-p", "--root", "--no-commit-id", "--no-ext-diff", "--no-textconv", "--full-index", "--binary", sha)
    if not diff:
        return ""
    kept = [b"@@" if ln.startswith(b"@@") else ln for ln in diff.split(b"\n") if not ln.startswith(b"index ")]
    return hashlib.sha256(b"\n".join(kept)).hexdigest()


def _branch_subjects(top: Path) -> dict[str, list[str]]:
    """Full ids of every commit on a local or remote branch, by subject."""
    found: dict[str, list[str]] = {}
    for line in _text(_git(top, "log", "--branches", "--remotes", "--format=%H%x09%s")).splitlines():
        sha, _, subject = line.partition("\t")
        found.setdefault(subject.strip(), []).append(sha)
    return found


def _short(top: Path, sha: str, like: str) -> str:
    """*sha* as short as the stored id was, or longer when git needs that to be unique."""
    return _text(_git(top, "rev-parse", f"--short={len(like)}", sha)) or sha


def _stored_ids(entries: list[dict[str, Any]], name: str) -> tuple[dict[str, list[str]], int]:
    """(stored commit id -> observations naming it, how many entries belong to another repository)."""
    found: dict[str, list[str]] = {}
    other = 0
    for entry in entries:
        ids = [m[2] for field in FIELDS if (m := _STORED.fullmatch(str(entry.get(field) or "")))]
        if ids and entry.get("commit_repo") not in (None, "", name):
            other += 1
            continue
        for sha in dict.fromkeys(ids):
            found.setdefault(sha, []).append(str(entry["id"]))
    return found, other


def _judge(top: Path, sha: str, subjects: dict[str, list[str]]) -> tuple[str, dict[str, Any]] | None:
    """(`relink`, `ambiguous`, `unmatched` or `unknown`, details) for one stored id; None when a branch contains it."""
    if _git(top, "cat-file", "-e", f"{sha}^{{commit}}") is None:
        return "unknown", {}
    refs = _git(top, "for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)", "refs/heads", "refs/remotes")
    if refs is None or refs.strip():  # a git failure proves nothing, so it proposes nothing
        return None
    subject, patch = _text(_git(top, "log", "-1", "--format=%s", sha)), _patch_id(top, sha)
    same = [c for c in subjects.get(subject, []) if patch and _patch_id(top, c) == patch]
    shorts = [_short(top, c, sha) for c in same]
    if len(shorts) == 1:
        return "relink", {"to": shorts[0], "subject": subject}
    if not shorts:
        return "unmatched", {"subject": subject}
    here = [s for s in shorts if _git(top, "merge-base", "--is-ancestor", s, "HEAD") is not None]
    return "ambiguous", {"candidates": shorts, "on_current_branch": here, "subject": subject}


def plan(top: Path, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """What to relink and what a person has to look at. Reads only."""
    stored, other = _stored_ids(entries, commit_repo.repo_name(top))
    subjects = _branch_subjects(top)
    out: dict[str, Any] = {"relink": [], "ambiguous": [], "unmatched": [], "unknown": [], "other_repo": other, "checked": len(stored)}
    for sha, ids in stored.items():
        if verdict := _judge(top, sha, subjects):
            out[verdict[0]].append({"from": sha, "ids": ids, **verdict[1]})
    return out


def _set_fields(ws: Path, changes: list[dict[str, str]], note: str) -> int:
    """Write `{id, field, from, to}` changes; one whose field no longer holds `from` is left alone."""
    catalog, done = store.load_catalog(ws), 0
    by_id = {e.get("id"): e for e in catalog["observations"]}
    for c in changes:
        entry = by_id.get(c["id"])
        if entry is None or entry.get(c["field"]) != c["from"]:
            continue
        now, status = store._now(), entry.get("status")
        entry[c["field"]], entry["updated_at"] = c["to"], now
        entry.setdefault("history", []).append(
            {"ts": now, "from": status, "to": status, "note": f"{note} {c['field']}: {c['from']} -> {c['to']}"})
        done += 1
    if done:
        store.save_catalog(ws, catalog)
    return done


def _changes(entries: list[dict[str, Any]], relinks: list[dict[str, Any]]) -> list[dict[str, str]]:
    new = {(oid, r["from"]): r["to"] for r in relinks for oid in r["ids"]}
    out = []
    for entry in entries:
        for field in FIELDS:
            match = _STORED.fullmatch(str(entry.get(field) or ""))
            if match and (to := new.get((entry["id"], match[2]))):
                out.append({"id": entry["id"], "field": field, "from": match[0], "to": f"{match[1] or ''}{to}"})
    return out


def _undo_path(ws: Path) -> Path:
    return ws / ".diagnostics" / UNDO_NAME


def _read_batches(ws: Path) -> list[list[dict[str, str]]]:
    path = _undo_path(ws)
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    keys = {"id", "field", "from", "to"}
    if not isinstance(data, list) or not all(isinstance(b, list) and all(isinstance(c, dict) and keys <= c.keys() for c in b) for b in data):
        raise ValueError(f"{path.name} is damaged; nothing was changed")
    return data


def _write_batches(ws: Path, batches: list[list[dict[str, str]]]) -> None:
    _undo_path(ws).write_text(json.dumps(batches, indent=2) + "\n", encoding="utf-8", newline="\n")


def _render(report: dict[str, Any], name: str) -> str:
    lines = [f"{report['checked']} stored commit id(s) checked in {name}."]
    for r in report["relink"]:
        lines.append(f"  {r['from']} -> {r['to']}  {', '.join(r['ids'])}  {r['subject']}")
    for r in report["ambiguous"]:
        shown = [f"{c} (current branch)" if c in r["on_current_branch"] else c for c in r["candidates"]]
        lines.append(f"  {r['from']} ?  {', '.join(r['ids'])}  several matches, choose by hand: {', '.join(shown)}")
    for r in report["unmatched"]:
        lines.append(f"  {r['from']} -  {', '.join(r['ids'])}  no branch commit has this subject and these changes: {r['subject']}")
    for r in report["unknown"]:
        lines.append(f"  {r['from']} -  {', '.join(r['ids'])}  this repository does not have the commit")
    if report["other_repo"]:
        lines.append(f"  {report['other_repo']} observation(s) name another repository; run again with --repo <path>")
    if report["applied"]:
        lines.append(f"Relinked {report['written']} field(s). Reverse with --undo.")
    elif report["relink"]:
        lines.append("Nothing was written. Repeat with --apply to store these ids.")
    return "\n".join(lines)


def _err(msg: str, code: int) -> int:
    print(f"[diagnose observations relink] Error: {msg}", file=sys.stderr, flush=True)
    return code


def _undo(ws: Path, as_json: bool) -> int:
    batches = _read_batches(ws)
    if not batches:
        return _err("nothing to undo", 1)
    if not store.load_catalog(ws)["observations"]:  # also what an unreadable catalog looks like
        return _err("the store has no readable observations; the undo record was kept", 2)
    last = batches.pop()
    undone = _set_fields(ws, [{**c, "from": c["to"], "to": c["from"]} for c in last], "undo relink")
    _write_batches(ws, batches)
    skipped = len(last) - undone
    kept = f"; {skipped} changed since and were kept" if skipped else ""
    print(json.dumps({"undone": undone, "kept": skipped}) if as_json else f"Restored {undone} field(s){kept}.")
    return 0


def _quote(text: str) -> str:
    return f'"{text}"' if os.name == "nt" else shlex.quote(text)


def _linked_note(ws: Path, a: Any) -> str:
    """Names the linked store, which `relink` does not follow, and the full command for it; '' without one."""
    other = store_link.linked_elsewhere(ws)
    if not other:
        return ""
    launcher = f"& {_quote(str(SCRIPTS_DIR / 'py.cmd'))}" if os.name == "nt" else f"sh {_quote(str(SCRIPTS_DIR / 'py.sh'))}"
    flags = [f"--path {_quote(other[0].as_posix())}"] + ([f"--repo {_quote(a.repo)}"] if a.repo else [])
    flags += [f"--{name}" for name in ("json", "apply", "undo") if getattr(a, name)]
    return (f"This looks only in {ws.as_posix()}, not in the {store_link.describe(*other)}. For that one run:\n"
            f"  {launcher} {_quote(str(SCRIPTS_DIR / 'diagnose.py'))} observations relink {' '.join(flags)}")


def _relink(ws: Path, a: Any) -> int:
    if a.apply and a.undo:
        return _err("use --apply or --undo, not both", 2)
    if not a.path and (note := _linked_note(ws, a)):  # with --json stdout stays plain
        print(note, file=sys.stderr if a.json else sys.stdout, flush=True)
    try:
        if a.undo:
            return _undo(ws, a.json)
        top = commit_repo.find_repo(ws, a.repo, Path.cwd())
        if top is None:
            return _err("no git repository found; pass --repo <path of the project>", 2)
        entries = store.load_catalog(ws)["observations"]
        report = plan(top, entries)
        changes = _changes(entries, report["relink"]) if a.apply else []
        if changes:  # the undo record goes first, so an interrupted write can still be reversed
            _write_batches(ws, [*_read_batches(ws), changes])
        report.update(applied=bool(changes), written=_set_fields(ws, changes, "relink") if changes else 0)
    except (OSError, ValueError) as exc:
        return _err(str(exc), 2)
    print(json.dumps(report, indent=2, ensure_ascii=False) if a.json else _render(report, commit_repo.repo_name(top)))
    return 0


HANDLERS = {"relink": _relink}
