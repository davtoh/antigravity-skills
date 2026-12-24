#!/usr/bin/env python3
"""Reuse of per-plan digests when the learn queue is rebuilt (``.frontier/digest_cache.json``, local and disposable).

A stored digest is used again only while everything it was built from is the same: the plan file, the state and
retrospectives of the plan and its children, the logs of their sessions, and the inputs all plans share (rules, debug
retros, active traces, timed-out runs, the scripts themselves). A plan with a commit still to find is also built again
when a new commit can be that commit. When in doubt, the plan is built again.
"""

from pathlib import Path
from typing import Any, Callable, Iterable
import hashlib
import json
import os

from plan_commit_resolve import _git, _words, reachable_commits, unreachable_milestones
from plan_parser import slugify
from plan_state import get_frontier_dir, save_json
from plan_transcripts import _LOG_REL, _load_auditor

CACHE_NAME = "digest_cache.json"
_SCRIPTS_DIR = Path(__file__).resolve().parent


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _json(path: Path) -> Any:
    try:
        return json.loads(_bytes(path))
    except ValueError:
        return None


def _digest_of(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _file_hashes(paths: Iterable[Path]) -> list[str]:
    return [hashlib.sha256(_bytes(p)).hexdigest() for p in paths]


def _stats(paths: Iterable[Path]) -> list[tuple[str, int, int]]:
    out = []
    for path in paths:
        try:
            st = path.stat()
        except OSError:
            continue
        out.append((path.name, st.st_size, st.st_mtime_ns))
    return sorted(out)


class DigestCache:
    """Stored digests of one workspace; ``wrap`` the builder, then ``save``."""

    def __init__(self, root: Path, brain_dir: str | None) -> None:
        self.root, self.fdir = root, get_frontier_dir(root)
        self.path = self.fdir / CACHE_NAME
        loaded = _load_auditor(brain_dir)  # also makes the system-diagnostics scripts importable
        self.brain = loaded[1] if loaded else None
        self.logs = self._session_logs()
        self.shared = self._shared_key()
        data = _json(self.path)
        data = data if isinstance(data, dict) and data.get("shared") == self.shared and isinstance(data.get("plans"), dict) else {}
        self.old: dict[str, Any] = data.get("plans") or {}
        self.new: dict[str, Any] = {}
        self.head = _git(root, "rev-parse", "HEAD")[1].strip()
        self.old_head = str(data.get("head") or "")
        self.news = self._new_commit_words()
        self.reachable = reachable_commits(root) if self.head != self.old_head else None
        ws = _json(self.fdir / "state.json")
        history = ws.get("plan_history") if isinstance(ws, dict) else None
        self.known = {p.get("slug") for p in history or [] if isinstance(p, dict)}

    def _session_logs(self) -> list[tuple[str, Path]]:
        """``(lowercase session id, log)`` for both vendors, listed once for all plans."""
        if self.brain is None:
            return []
        from transcript_sources import default_claude_dir
        logs = [(p.stem.lower(), p) for p in default_claude_dir().glob("*/*.jsonl")]
        return logs + [(p.parents[2].name.lower(), p) for p in self.brain.glob(f"*/{_LOG_REL.as_posix()}")]

    def _shared_key(self) -> str:
        """Hash of what every digest reads besides its own plan."""
        from plan_digest import _merge_runtime_diagnostics
        runtime: tuple[list[str], list[str]] = ([], [])
        _merge_runtime_diagnostics(self.root, *runtime)
        docs = [self.root / "AGENTS.md", *sorted((self.root / ".agents" / "rules").glob("*.md")), _SCRIPTS_DIR.parent / "SKILL.md",
                self.fdir / "DEBUG_RETRO.md", self.root / ".diagnostics" / "DEBUG_RETRO.md"]
        code = list(_SCRIPTS_DIR.glob("*.py"))
        if self.brain is not None:
            from transcript_cues import CUE_FILE, __file__ as cues_file
            docs.append(Path.cwd() / CUE_FILE)
            code += Path(cues_file).parent.glob("transcript_*.py")
        env = [os.getenv(k, "") for k in ("TRANSCRIPT_VENDOR", "CLAUDE_CONFIG_DIR")]
        return _digest_of([runtime, [str(d) for d in docs], _file_hashes(docs), _stats(code), str(self.brain), env])

    def _new_commit_words(self) -> str | None:
        """Words of the commits made since the store was saved; None when history was rewritten or is unknown."""
        if self.head == self.old_head:
            return ""
        if not self.old_head or _git(self.root, "merge-base", "--is-ancestor", self.old_head, "HEAD")[0] != 0:
            return None
        code, out = _git(self.root, "log", f"{self.old_head}..HEAD", "--format=%B")
        return f" {' '.join(_words(out))} " if code == 0 else None

    def _may_find_commit(self, slug: str, state: dict[str, Any]) -> bool:
        """True when a finished milestone still lacks its commit and the history since the last save can hold it."""
        done = [str(m.get("commit_sha") or "") for m in state.get("milestones") or [] if m.get("status") == "completed"]
        if any(sha.startswith("pending") for sha in done):
            return True
        if self.news == "" or not (not all(done) or unreachable_milestones(self.root, state, self.reachable)):
            return False
        return self.news is None or f" {' '.join(_words(slug.removesuffix('_plan')))} " in self.news

    def _own_files(self, plan: Path, slug: str) -> tuple[str, dict[str, Any]]:
        """Hash of the plan, the retrospectives and the session logs, plus the plan's state (without its timestamp)."""
        state = _json(self.fdir / "plans" / slug / "state.json")
        state = {k: v for k, v in state.items() if k != "updated_at"} if isinstance(state, dict) else {}
        children = [c["slug"] for c in (state.get("child_plans") or {}).values() if isinstance(c, dict) and c.get("slug")]
        retros = [self.fdir / "plans" / s / "retrospectives.json" for s in (slug, *children)]
        rows = [r for p in retros for r in (_json(p) or []) if isinstance(r, dict)]
        cids = {str(c).strip().lower() for c in [*(r.get("cid") for r in rows), *(state.get("followup_cids") or [])] if c}
        logs = [p for sid, p in self.logs if any(sid.startswith(c) for c in cids)]
        agents = [a for p in logs for a in (p.parent / p.stem / "subagents").glob("agent-*.jsonl")]
        return _digest_of([_file_hashes([plan, *retros]), sorted(cids), [str(p) for p in logs], _stats([*logs, *agents])]), state

    def wrap(self, build: Callable[..., dict[str, Any] | None]) -> Callable[..., dict[str, Any] | None]:
        """``build`` that answers from the store when nothing the digest reads has changed."""
        def cached(root: Path, plan: str, cids: list[str] | None, brain_dir: str | None, backfill: bool) -> dict[str, Any] | None:
            path, slug = Path(plan), slugify(Path(plan).stem)
            files, state = self._own_files(path, slug)
            hit = self.old.get(plan)
            if (isinstance(hit, dict) and hit.get("files") == files and hit.get("state") == _digest_of(state)
                    and slug in self.known and not self._may_find_commit(slug, state)):
                self.new[plan] = hit
                return hit["digest"]
            digest = build(root, plan, cids, brain_dir, backfill)
            if digest is not None:  # the build syncs the state, so that one is read again; the rest counts as it was before
                kept = {k: v for k, v in digest.items() if k != "transcripts"}
                self.new[plan] = {"files": files, "state": _digest_of(self._own_files(path, slug)[1]), "digest": kept}
            return digest
        return cached

    def save(self) -> None:
        if self.new != self.old or self.head != self.old_head:
            save_json(self.path, {"shared": self.shared, "head": self.head, "plans": self.new})
