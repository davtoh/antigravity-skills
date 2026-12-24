#!/usr/bin/env python3
"""How many commits GitHub CI has not checked, and its last result, for ``plan_engine advance`` and ``commit-hint``.

It suggests a push and never runs one. Anything it cannot find out is printed as ``UNVERIFIED``.
Run as a script it prints the same lines and exits 0, because the result is advice. ``--explain <run id> --commit <sha>``
records (local, git-ignored) that a later commit fixes a failed run, so its warning becomes one line; the run stays FAILED.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from regress_refs import MAIN_CANDIDATES, git, rev_parse

PUSH_AT = 5
EXPLAINED = Path(".diagnostics") / "ci_explained.json"
_GH_TIMEOUT = 15.0
_RED_GH_TIMEOUT = 3.0  # ``plan_engine next`` waits for this answer
_FIELDS = "headSha,headBranch,status,conclusion,createdAt,url,workflowName,databaseId"
# A cancelled or skipped run says nothing about the code.
_VERDICTS = {"success": "passed", "failure": "FAILED", "timed_out": "FAILED", "startup_failure": "FAILED"}


def _gh_runs(root: Path, branch: str | None, timeout: float) -> list[dict[str, Any]] | str:
    """Recent runs of ``branch`` (``None``: of every branch), newest first, or the reason they cannot be read."""
    scope = ["--branch", branch, "--limit", "30"] if branch else ["--limit", "100"]
    try:
        res = subprocess.run(["gh", "run", "list", *scope, "--json", _FIELDS], cwd=root, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=timeout, env={**os.environ, "GH_PROMPT_DISABLED": "1"})
        runs = json.loads(res.stdout) if res.returncode == 0 else None
    except FileNotFoundError:
        return "gh is not installed"
    except subprocess.TimeoutExpired:
        return f"gh did not answer in {timeout:g} s"
    except (OSError, ValueError):
        return "gh gave an unreadable answer"
    if not isinstance(runs, list):
        return (res.stderr.strip().splitlines() or ["gh failed"])[0]
    return runs


def _is_ancestor(root: Path, sha: str, of: str = "HEAD") -> bool:
    return git(root, "merge-base", "--is-ancestor", sha, of)[0] == 0


def _explanations(root: Path) -> dict[str, str]:
    """``{run id: commit}`` as recorded by ``explain``; empty when there is no readable record."""
    try:
        data = json.loads((root / EXPLAINED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def _explained_by(root: Path, run: dict[str, Any], records: dict[str, str]) -> str:
    """The recorded commit when it is in this history and was not in the failed run, else ``""``."""
    sha = records.get(str(run.get("databaseId") or ""), "")
    return sha if sha and _is_ancestor(root, sha) and not _is_ancestor(root, sha, run["headSha"]) else ""


def explain(root: Path, run_id: str, rev: str) -> str | None:
    """Record that commit ``rev`` fixes the cause of failed run ``run_id``. Returns an error, or ``None`` when it was saved."""
    if not (run_id.isascii() and run_id.isdigit()):
        return f"'{run_id}' is not a GitHub run id (the number in the run's URL)"
    sha = rev_parse(root, rev)
    if not sha or not _is_ancestor(root, sha):
        return f"'{rev}' is not a commit in the history of HEAD"
    path = root / EXPLAINED
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**_explanations(root), run_id: sha}, indent=2) + "\n", encoding="utf-8", newline="\n")
    return None


def _last_checked(root: Path, runs: list[dict[str, Any]]) -> dict[str, str] | None:
    """Newest commit with a finished run: sha, verdict, url, workflow and run id. One failed run makes that commit FAILED.

    With several failed runs, one that nobody explained comes first, so an explained run never hides it.
    """
    done = [r for r in runs if r.get("conclusion") in _VERDICTS]
    if not done:
        return None
    done.sort(key=lambda r: str(r.get("createdAt")), reverse=True)
    same = [r for r in done if r["headSha"] == done[0]["headSha"]]
    records = _explanations(root)
    failed = [(r, _explained_by(root, r, records)) for r in same if _VERDICTS[r["conclusion"]] == "FAILED"]
    worst, explained = min(failed, key=lambda pair: bool(pair[1])) if failed else (same[0], "")
    return {"last_sha": worst["headSha"], "last_result": _VERDICTS[worst["conclusion"]], "url": str(worst.get("url", "")),
            "workflow": str(worst.get("workflowName") or ""), "run_id": str(worst.get("databaseId") or ""),
            "run_branch": str(worst.get("headBranch") or ""), "explained_by": explained}


def _below(root: Path, runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The finished runs of the newest-checked commit that this branch is built on; empty when there is none."""
    done = sorted((r for r in runs if r.get("conclusion") in _VERDICTS), key=lambda r: str(r.get("createdAt")), reverse=True)
    sha = next((s for s in dict.fromkeys(r["headSha"] for r in done) if _is_ancestor(root, s)), None)
    return [r for r in done if r["headSha"] == sha]


def _count(root: Path, *revs: str) -> int | None:
    rc, out = git(root, "rev-list", "--count", *revs)
    return int(out) if rc == 0 and out.strip().isdigit() else None


def _unchecked(root: Path, checked: str | None) -> tuple[int | None, str]:
    """``(commits, note)`` that GitHub has not checked. After a rebase, commits whose patch was checked are not counted."""
    if checked and rev_parse(root, checked):
        if _is_ancestor(root, checked):
            return _count(root, f"{checked}..HEAD"), ""
        return (_count(root, "--cherry-pick", "--right-only", "--no-merges", f"{checked}...HEAD"),
                "history was rewritten since that run; only commits with new content are counted")
    note = ("the checked commit is not in this clone; counted from main" if checked
            else "no commit below this branch has a finished run either; counted from main")
    main = next((m for m in MAIN_CANDIDATES if rev_parse(root, m)), None)
    return (_count(root, f"{main}..HEAD") if main else None), note


def push_status(root: Path, timeout: float = _GH_TIMEOUT) -> dict[str, Any] | None:
    """Facts for the current branch, or ``None`` when the repository has no GitHub workflows. ``timeout`` is per ``gh`` call."""
    rc, top = git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not any((Path(top.strip()) / ".github" / "workflows").glob("*.y*ml")):
        return None
    rc, branch = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    runs = _gh_runs(root, branch.strip(), timeout) if rc == 0 and branch.strip() else "no branch is checked out"
    if isinstance(runs, str):
        return {"state": "UNVERIFIED", "reason": runs}
    last, borrowed = _last_checked(root, runs), ""
    if not last:
        everyone = _gh_runs(root, None, timeout)
        if isinstance(everyone, str):
            return {"state": "UNVERIFIED", "reason": everyone}
        if last := _last_checked(root, _below(root, everyone)):
            borrowed = f"this branch has no finished run of its own; using the newest one below it (branch {last['run_branch'] or 'unknown'})"
    count, note = _unchecked(root, last["last_sha"] if last else None)
    if count is None:
        return {"state": "UNVERIFIED", "reason": "git could not count the commits"}
    facts = last or {"last_sha": "", "last_result": "none", "url": "", "workflow": "", "run_id": "", "run_branch": ""}
    return {"state": "ok", "unchecked": count, "note": borrowed or note, **facts, "branch": branch.strip(),
            "running": any(r.get("status") != "completed" for r in runs), "suggest_push": count >= PUSH_AT}


def _failed_warning(status: dict[str, Any]) -> str:
    """Names the red run, so it is read before more commits are stacked on top of it; shorter when a commit already explains it."""
    run_id = status.get("run_id")
    run = " ".join(filter(None, ["run", run_id, f"({status['workflow']})" if status.get("workflow") else ""]))
    where = status.get("run_branch") or status.get("branch") or "this branch"
    if status.get("explained_by"):
        return f"  GitHub {run} on {where} FAILED; explained by commit {status['explained_by'][:10]}, not confirmed until pushed."
    view = f"gh run view {run_id} --log-failed" if run_id else "gh run list"
    record = f" If a later commit fixes it, record that: push_status.py --explain {run_id} --commit <sha>." if run_id else ""
    return (f"  WARNING: the last GitHub {run} on {where} FAILED: {status['url'] or 'no url'}. "
            f"Read why ({view}) before adding commits on top.{record}")


def render(status: dict[str, Any] | None) -> list[str]:
    """Lines to print; empty when there is nothing to say about this repository."""
    if status is None:
        return []
    if status["state"] == "UNVERIFIED":
        return [f"GitHub CI: UNVERIFIED ({status['reason']})."]
    last = f"last result {status['last_result']} on {status['last_sha'][:10]} {status['url']}".rstrip()
    lines = [f"GitHub CI: {status['unchecked']} commit(s) not checked; {last if status['last_sha'] else 'no finished run for this branch'}"
             + (" (a newer run may be in progress)" if status["running"] else "")]
    if status["note"]:
        lines.append(f"  Note: {status['note']}.")
    if status["last_result"] == "FAILED":
        lines.append(_failed_warning(status))
    if status["suggest_push"]:
        lines.append(f"  {PUSH_AT} or more commits are waiting: consider a push after this commit, so CI problems show up now. Nothing is pushed for you.")
    return lines


def render_red(status: dict[str, Any] | None) -> list[str]:
    """Only the warning of a FAILED last run, with the commits made since; quiet for everything else, ``UNVERIFIED`` included."""
    if not status or status.get("last_result") != "FAILED":
        return []
    return [f"{_failed_warning(status).strip()} {status['unchecked']} commit(s) were added since that run."]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print how many commits GitHub CI has not checked (never pushes)")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    parser.add_argument("--red-only", action="store_true", help="Print only the warning of a FAILED last run, and wait less for gh")
    parser.add_argument("--explain", metavar="RUN_ID", help="Record that --commit fixes the cause of this failed run")
    parser.add_argument("--commit", metavar="SHA", help="With --explain: the commit with the fix; it must be newer than the one the run tested")
    opts = parser.parse_args(argv)
    where = Path(opts.root).resolve()
    if bool(opts.explain) != bool(opts.commit):
        parser.error("--explain and --commit go together")
    if opts.explain:
        problem = explain(where, opts.explain, opts.commit)
        print(f"Not recorded: {problem}." if problem else f"Recorded: run {opts.explain} is explained by {opts.commit}. It stays FAILED until a newer run passes.",
              file=sys.stderr if problem else sys.stdout)
        return 2 if problem else 0
    for text in render_red(push_status(where, _RED_GH_TIMEOUT)) if opts.red_only else render(push_status(where)):
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
