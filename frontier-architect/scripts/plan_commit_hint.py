#!/usr/bin/env python3
"""``Suggested Commit`` text for ``plan_engine advance`` (split out of plan_cli_helpers for budget)."""

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from typing import Any

from plan_milestone_verify import last_result, verification_text, warn_unverified

_LEAK_SCAN = Path("system-diagnostics") / "scripts" / "leak_scan.py"

_STATUS_TAIL = re.compile(
    r"\s*(?:—|--)\s*\*?(?:Active Execution Target|Deferred to (?:Next|Future) Turn(?:\s*/\s*Milestone)?|Completed|Pending|In Progress)\*?\s*$",
    re.IGNORECASE,
)
_PLAIN_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*$")  # letters and hyphens: no path, file name or identifier
_BARE_ACTIVE = re.compile(r"\s+\*?Active\*?\s*$", re.IGNORECASE)
_FILENAME_RE = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)*[\w.-]+\.(?:py|js|ts|tsx|jsx|mjs|cjs|md|json|sh|cmd|ps1|yaml|yml|toml|html|css|scss|sql|txt|cfg|ini|xml|csv|rs|go|dart|java|kt|rb|php|c|h|cpp)(?![\w./-])",
    re.IGNORECASE,
)
_MORE_TAIL = re.compile(r"\band \d+ more\b", re.IGNORECASE)


def clean_subject(title: str, fallback: str) -> str:
    """Make a milestone title shell- and commit-safe without gluing words together.

    Backticks and asterisks vanish; other punctuation (``&``, ``:``, quotes) becomes a space.
    Dots, slashes, underscores and hyphens survive so ``spike_engine.py`` stays readable. The case is kept
    (``VIRTUAL_ENV``, ``USER SAID``), except for an ordinary capitalized first word.
    """
    text = _STATUS_TAIL.sub("", title)
    text = re.sub(r"\*?\([^)]*\)\*?", "", text)
    text = _BARE_ACTIVE.sub("", text)
    text = re.sub(r"[`*]", "", text)
    text = re.sub(r"[^\w\s./-]", " ", text)
    tokens = [t.rstrip("./-") for t in text.split()]
    tokens = [t for t in tokens if t and t not in ("-", ".", "/")]
    if tokens and _PLAIN_WORD.match(tokens[0]) and tokens[0][1:] == tokens[0][1:].lower():
        tokens[0] = tokens[0].lower()
    return " ".join(tokens) or fallback


def _dedupe_path_tokens(tokens: list[str]) -> list[str]:
    """Keep the first occurrence of each path/directory token (containing ``/``), dropping trailing connectors."""
    seen: set[str] = set()
    out: list[str] = []
    dropped = False
    for tok in tokens:
        if "/" in tok:
            key = tok.lower()
            if key in seen:
                dropped = True
                continue
            seen.add(key)
        out.append(tok)
    if dropped:
        while out and out[-1].lower() in (",", "and", "&"):
            out.pop()
    return out


def _strip_filenames(subject: str, changed_files: list[str] | None, fallback: str) -> str:
    """Strip changed filenames/extensions so auto-generated subjects never trip ``file-list-subject``."""
    text = subject
    if changed_files:
        banned: set[str] = set()
        for raw in changed_files:
            fp = PurePosixPath(raw.replace("\\", "/").strip().removeprefix("./"))
            for tok in (fp.as_posix(), fp.name, fp.stem):
                if len(tok) >= 4:
                    banned.add(tok.lower())
        for tok in sorted(banned, key=len, reverse=True):
            text = re.sub(rf"(?<![\w./-])(?:[\w.-]+/)*{re.escape(tok)}(?![\w./-])", " ", text, flags=re.IGNORECASE)
    else:
        hits = _FILENAME_RE.findall(text)
        if len(hits) >= 2 or (hits and _MORE_TAIL.search(text)):
            text = _FILENAME_RE.sub(" ", text)
    if text != subject:
        text = _MORE_TAIL.sub(" ", text)
        tokens = [t for t in text.split() if t and t not in (",", "and", "&")]
    else:
        tokens = text.split()
    tokens = _dedupe_path_tokens(tokens)
    return " ".join(tokens).strip() or fallback


def build_commit_suggestion(
    ps: dict[str, Any], target_idx: int, changed_files: list[str] | None = None, title: str | None = None,
) -> str:
    """Build a conventional git commit suggestion for the completed milestone."""
    raw_title = (title or "").strip() or next((m["title"] for m in ps.get("milestones", []) if m.get("index") == target_idx), f"milestone {target_idx}")
    scope = ps.get("slug", "feature").removesuffix("_plan").replace("_", "-")
    fallback = f"complete milestone {target_idx}"
    subject = _strip_filenames(clean_subject(raw_title, fallback), changed_files, fallback)
    total = ps.get("total_milestones") or "?"
    return f'git commit -m "feat({scope}): [M{target_idx}/{total}] {subject}"'


def milestone_commit_context(result: dict[str, Any], why: str | None = None) -> dict[str, Any]:
    """Optional reason (``advance --note``) and the recorded ``verify`` result. Task texts stay in the plan, not in the commit."""
    return {"why": (why or "").strip(), "verify": verification_text(result)}


def advance_commit_context(root: Path, slug: str, index: int, why: str | None, warn: bool) -> dict[str, Any]:
    """Commit context from the milestone's recorded ``verify``; ``warn`` when a commit would carry no passing check."""
    result = last_result(root, slug, index)
    if warn:
        warn_unverified(result, slug, index)
    return {**milestone_commit_context(result, why), "root": root}


def is_message(block: str) -> bool:
    """True for commit text; False for a note such as ``(Already committed as ...)`` or a ``REFUSED`` refusal."""
    return bool(block) and not block.startswith(("(", "REFUSED"))


def verify_refusal(block: str, ps: dict[str, Any], target_idx: int, ctx: dict[str, Any] | None) -> str:
    """``REFUSED ...`` text when the milestone's last recorded ``verify`` failed, else ''."""
    verify = str((ctx or {}).get("verify") or "")
    if not is_message(block) or not verify.startswith("FAILED"):
        return ""
    slug = ps.get("slug", "plan")
    return (
        f"REFUSED (no commit command printed; last verify FAILED — fix and re-run "
        f"`plan_engine.py verify {slug} --milestone {target_idx}`, then `advance` again):\n"
        f"Verification: {verify}\n"
    )


def leak_refusal(block: str, ctx: dict[str, Any] | None) -> str:
    """``REFUSED ...`` text in place of a commit block whose message or pending changes hold client data, else ''.

    Runs the repo's own ``system-diagnostics/scripts/leak_scan.py`` (``--pending`` plus the message on stdin), like the
    Checks tier does; a repo without it, or a block that is not a commit, is not scanned.
    """
    root = (ctx or {}).get("root")
    script = Path(root or ".") / _LEAK_SCAN
    if not root or not is_message(block) or not script.is_file():
        return ""
    try:
        res = subprocess.run([sys.executable, _LEAK_SCAN.as_posix(), "--root", ".", "--pending", "--message-file", "-"],
                             cwd=root, input=block, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"REFUSED (leak-scan did not finish: {exc}). Run `diagnose.py leak-scan --pending` before committing."
    if res.returncode == 0:
        return ""
    detail = (res.stdout + res.stderr).strip()
    if res.returncode != 1 or "Traceback (most recent call last):" in res.stderr:
        return (
            f"REFUSED (leak-scan tool error, exit {res.returncode}; scanner failed to run):\n"
            f"{detail}\nFix the scanner error, then run `diagnose.py commit-hint`."
        )
    return f"REFUSED (no commit message printed; client data must not reach a commit):\n{detail}\nFix them, then run `diagnose.py commit-hint`."


def render_message(subject: str, why: str, trailers: list[str]) -> str:
    """The commit text alone (AGENTS.md section 5): subject, optional reason, trailers. No shell command around it."""
    parts = [subject, ""] + ([why, ""] if why else [])
    return "\n".join(parts + trailers) if trailers else "\n".join(parts).rstrip("\n")


def _commit_tools(root: Path) -> Any:
    """``commit_apply`` from system-diagnostics (the sibling skill, else the repo's copy); None when neither exists."""
    here = Path(__file__).resolve().parent
    for cand in (here.parent.parent / "system-diagnostics" / "scripts", root / "system-diagnostics" / "scripts"):
        if (cand / "commit_apply.py").is_file():
            if str(cand) not in sys.path:
                sys.path.append(str(cand))  # appended: frontier-architect's own modules keep their names
            try:
                import commit_apply
            except ImportError:
                return None
            return commit_apply
    return None


def store_commit(root: Path, message: str, slug: str) -> dict[str, Any] | None:
    """Save ``message`` for ``commit-hint --commit <id>``; the record plus ``changes``, or None (no tools, clean tree).

    The ledger is exported first, so the id already covers ``.TODO/ledger/<slug>.json``.
    """
    tools = _commit_tools(root)
    if tools is None:
        return None
    try:
        from plan_ledger_export import export_plan
        export_plan(root, slug)
    except Exception:  # export is best effort, as in export_after_command
        pass
    found = tools.change_set(root)
    if not found or not found[0]:
        return None
    changes, staged = found
    record = tools.make_record(root, message, changes, staged, tools.PLAN_SOURCE)
    tools.save(root, record)
    return {**record, "changes": changes}


def _export_plan_and_parents(root: Path, slug: str) -> None:
    """Export ``slug`` and its parent chain (best effort) before refreshing ``last_commit.json``."""
    from plan_ledger_export import export_plan
    from plan_state import load_json
    seen: list[str] = []
    cur = slug
    while cur and cur not in seen:
        seen.append(cur)
        try:
            export_plan(root, cur)
        except Exception:  # export is best effort, as in export_after_command
            pass
        parent = (load_json(root / ".frontier" / "plans" / cur / "state.json", {}) or {}).get("parent_plan")
        cur = str(parent.get("slug") or "") if isinstance(parent, dict) else ""


def refresh_plan_commit(root: Path, slug: str) -> str:
    """Re-export plan ledgers and refresh ``last_commit.json`` if HEAD still holds ``slug``'s advance message."""
    tools = _commit_tools(root)
    if tools is None:
        return ""
    saved = tools.plan_message(root)
    if not saved or not tools.names_plan(saved, slug):
        return ""
    _export_plan_and_parents(root, slug)
    found = tools.change_set(root)
    if not found or not found[0]:
        return ""
    changes, staged = found
    record = tools.make_record(root, saved, changes, staged, tools.PLAN_SOURCE)
    tools.save(root, record)
    import commit_audience
    return f"{commit_audience.files_line(changes)}\n{commit_audience.commit_line(record['id'])}"


def with_trailers(hint: str, ps: dict[str, Any], target_idx: int, ctx: dict[str, Any] | None = None) -> str:
    """Turn the ``git commit -m`` subject hint into the full commit message; pass other hints (already committed, audit-only) through.

    The ``Co-Authored-By`` trailer is deliberately not added here: attribution is vendor/harness specific.
    """
    m = re.fullmatch(r'git commit -m "(.*)"', hint)
    if not m:
        return hint
    ctx = ctx or {}
    return render_message(m.group(1), ctx.get("why", ""), build_commit_trailers(ps, target_idx, ctx.get("verify")))


def build_commit_trailers(ps: dict[str, Any], target_idx: int, verify: str | None = None) -> list[str]:
    """Trailer lines (AGENTS.md section 5). Plan and milestone are already in the subject and ``Plan-Milestone``."""
    slug = ps.get("slug", "plan")
    return [f"Verification: {verify or verification_text({})}", f"Plan-Milestone: {slug}#{target_idx}"]
