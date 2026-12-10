"""GitHub-workflow hint parsing (apt/pip/python-version) for Mini-CI config scaffolding."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_WF_APT_RE = re.compile(r"apt-get\s+install\s+([^\n;&|#]+)")
_WF_PIP_RE = re.compile(r"pip3?\s+install\s+([^\n;&|#]+)")
_WF_PYVER_RE = re.compile(r"python-version\s*:\s*['\"]?(\d+\.\d+)['\"]?")
_APT_PKG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_-]*$")
_PIP_SPEC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\-\[\],<>=!~]*$")
_SKIP_PIP_PKGS = frozenset({"pip", "setuptools", "wheel", "."})


def _extract_pip_hints(tokens: list[str], root: Path, req_files: list[str], pip_pkgs: list[str]) -> bool:
    editable, idx = False, 0
    while idx < len(tokens):
        tok = tokens[idx].strip("'\"")
        if tok in ("-r", "--requirement") and idx + 1 < len(tokens):
            rel = tokens[idx + 1].strip("'\"").replace("\\", "/")
            if (root / rel).is_file() and rel not in req_files:
                req_files.append(rel)
            idx += 2
        elif tok in ("-e", "--editable") and idx + 1 < len(tokens):
            val = tokens[idx + 1].strip("'\"")
            editable = editable or val in (".", "./") or val.startswith(".[")
            idx += 2
        else:
            if not tok.startswith(("-", "$")) and tok.lower() not in _SKIP_PIP_PKGS and _PIP_SPEC_RE.match(tok) and tok not in pip_pkgs:
                pip_pkgs.append(tok)
            idx += 1
    return editable


def _parse_workflow_hints(root: Path) -> dict[str, Any]:
    wf_dir = root / ".github" / "workflows"
    apt: list[str] = []
    pip_pkgs: list[str] = []
    req_files: list[str] = []
    editable, image = False, None
    if wf_dir.is_dir():
        for wf in sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))):
            text = wf.read_text(encoding="utf-8", errors="replace").replace("\\\n", " ")
            if image is None and (m_py := _WF_PYVER_RE.search(text)):
                image = f"python:{m_py.group(1)}-slim"
            for m in _WF_APT_RE.finditer(text):
                apt.extend(t for t in m.group(1).split() if not t.startswith("-") and _APT_PKG_RE.match(t) and t not in apt)
            for m in _WF_PIP_RE.finditer(text):
                editable = _extract_pip_hints(m.group(1).split(), root, req_files, pip_pkgs) or editable
    return {"apt": apt, "pip": pip_pkgs, "reqs": req_files, "editable": editable, "image": image}
