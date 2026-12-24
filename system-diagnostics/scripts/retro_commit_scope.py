#!/usr/bin/env python3
"""Repository-ownership and touched-file scope helpers for ``retro_commit_check``."""

import re
from pathlib import Path
from typing import Any

from transcript_io import _tool_args

_EDIT_TOOLS = frozenset({"edit_file", "write_file", "Edit", "Write", "NotebookEdit"})
_SHARED_SKILL_REF = re.compile(r"/[\w.-]+/(?:scripts|references)/[^\s\"'&;|)]+|/[\w.-]+/skill\.md\b", re.I)
_ABS_PATH_RE = re.compile(r"^(?:[a-z]:/|/)", re.I)
_WS_LINE_RE = re.compile(
    r"^(?:Command Working Directory:\s*|Active Workspaces:\s*(?:\\n|\n)-\s+)(?P<path>(?:[A-Za-z]:[/\\]|/)[^\r\n\\]+)",
    re.M,
)


def is_under_root(path_val: Any, root_l: str) -> bool:
    """True when ``path_val`` is ``root_l`` or sits inside it (case-insensitive POSIX comparison)."""
    if not path_val:
        return False
    norm = str(path_val).strip().strip('"').replace("\\", "/").rstrip("/").lower()
    return norm == root_l or norm.startswith(root_l + "/")


def _extract_arg_path(mapping: Any, keys: tuple[str, ...]) -> str:
    if not isinstance(mapping, dict):
        return ""
    for key in keys:
        val = mapping.get(key)
        if val:
            return str(val).strip().strip('"')
    return ""


def _is_child_skills_parent(cwd_val: Any, root: Path) -> bool:
    """True when ``cwd_val`` is the non-git parent directory of a ``skills/`` git repo."""
    if not cwd_val or root.name.lower() != "skills" or (root.parent / ".git").exists():
        return False
    norm = str(cwd_val).strip().strip('"').replace("\\", "/").rstrip("/").lower()
    return norm == root.parent.as_posix().rstrip("/").lower()


def _iter_edit_paths(steps: list[dict[str, Any]]) -> list[str]:
    """Collect edit/write target paths across Antigravity and Claude step shapes."""
    paths: list[str] = []
    for step in steps:
        for call in step.get("tool_calls") or []:
            if isinstance(call, dict) and call.get("name") in _EDIT_TOOLS:
                decoded = _tool_args(call)
                if not decoded and call.get("input") is not None:
                    decoded = _tool_args({"args": call.get("input")})
                if p := _extract_arg_path(decoded, ("Path", "file_path", "path", "TargetFile", "notebook_path")):
                    paths.append(p)
        msg = step.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in _EDIT_TOOLS:
                if p := _extract_arg_path(block.get("input"), ("file_path", "path", "Path", "notebook_path")):
                    paths.append(p)
    return paths


def _workspace_cwds(steps: list[dict[str, Any]], blob: str) -> list[str]:
    cwds = [str(s["cwd"]) for s in steps if s.get("cwd")]
    if cwds:
        return cwds
    normalized = blob.replace("\\n", "\n")
    return [m.group("path").strip() for m in _WS_LINE_RE.finditer(normalized)]


def session_scope(steps: list[dict[str, Any]], root: Path, blob: str) -> dict[str, Any]:
    """Summarize whether a session's cwd and edited paths belong to ``root``."""
    root_l = root.as_posix().rstrip("/").lower()
    cwds = _workspace_cwds(steps, blob)
    has_repo_cwd = any(is_under_root(c, root_l) for c in cwds)
    has_parent_skills_cwd = not has_repo_cwd and any(_is_child_skills_parent(c, root) for c in cwds)
    has_external_cwd = bool(cwds) and not has_repo_cwd and not has_parent_skills_cwd
    touched_in_root: set[str] = set()
    touched_outside: set[str] = set()
    touched_rel: set[str] = set()
    for raw in _iter_edit_paths(steps):
        norm = raw.replace("\\", "/").lstrip("./").lower()
        abs_norm = raw.replace("\\", "/").rstrip("/").lower()
        if is_under_root(abs_norm, root_l):
            rel = abs_norm[len(root_l) :].lstrip("/")
            if rel:
                touched_in_root.add(rel)
        elif _ABS_PATH_RE.match(raw.replace("\\", "/")):
            touched_outside.add(abs_norm)
        elif norm:
            touched_rel.add(norm)
            if has_parent_skills_cwd and norm.startswith("skills/"):
                touched_rel.add(norm[len("skills/") :])
    touched_for_root = set(touched_in_root)
    if not has_external_cwd and not touched_outside:
        touched_for_root |= touched_rel
    return {
        "has_repo_cwd": has_repo_cwd,
        "has_parent_skills_cwd": has_parent_skills_cwd,
        "has_external_cwd": has_external_cwd,
        "touched_in_root": touched_in_root,
        "touched_outside": touched_outside,
        "touched_for_root": touched_for_root,
    }


def belongs_to_repo(steps: list[dict[str, Any]], root: Path, blob: str) -> bool:
    """True when the session works in ``root`` (not merely citing ``root/<skill>/scripts|references|SKILL.md``)."""
    root_l = root.as_posix().rstrip("/").lower()
    blob_l = blob.lower()
    if root_l not in blob_l:
        return False
    scope = session_scope(steps, root, blob)
    if scope["has_repo_cwd"] or scope["touched_in_root"]:
        return True
    if scope["has_external_cwd"] or scope["touched_outside"]:
        return False
    stripped = re.sub(re.escape(root_l) + f"(?:{_SHARED_SKILL_REF.pattern})", "", blob_l, flags=re.I)
    return root_l in stripped


def eligible_for_commit(scope: dict[str, Any], commit_paths: set[str]) -> bool:
    """Require a confirmed ``root`` cwd or touched-file intersection before attributing by timestamp."""
    if scope.get("has_repo_cwd"):
        return True
    return bool((scope.get("touched_for_root") or set()) & commit_paths)
