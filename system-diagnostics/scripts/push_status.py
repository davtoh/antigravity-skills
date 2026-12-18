#!/usr/bin/env python3
"""How many commits GitHub CI has not checked, and its last result, for ``plan_engine advance`` and ``commit-hint``.

Read-only: it suggests a push and never runs one. Anything it cannot find out is printed as ``UNVERIFIED``.
Run as a script it prints the same lines; it always exits 0, because the result is advice.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from regress_refs import MAIN_CANDIDATES, git, rev_parse

PUSH_AT = 5
_FIELDS = "headSha,status,conclusion,createdAt,url,workflowName,databaseId"
# A cancelled or skipped run says nothing about the code.
_VERDICTS = {"success": "passed", "failure": "FAILED", "timed_out": "FAILED", "startup_failure": "FAILED"}


def _gh_runs(root: Path, branch: str) -> list[dict[str, Any]] | str:
    """Recent runs of ``branch``, newest first, or the reason they cannot be read."""
    command = ["gh", "run", "list", "--branch", branch, "--limit", "30", "--json", _FIELDS]
    try:
        res = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=15, env={**os.environ, "GH_PROMPT_DISABLED": "1"})
        runs = json.loads(res.stdout) if res.returncode == 0 else None
    except FileNotFoundError:
        return "gh is not installed"
    except subprocess.TimeoutExpired:
        return "gh did not answer in 15 s"
    except (OSError, ValueError):
        return "gh gave an unreadable answer"
    if not isinstance(runs, list):
        return (res.stderr.strip().splitlines() or ["gh failed"])[0]
    return runs


def _last_checked(runs: list[dict[str, Any]]) -> dict[str, str] | None:
    """Newest commit with a finished run: sha, verdict, url, workflow and run id. One failed run makes that commit FAILED."""
    done = [r for r in runs if r.get("conclusion") in _VERDICTS]
    if not done:
        return None
    done.sort(key=lambda r: str(r.get("createdAt")), reverse=True)
    same = [r for r in done if r["headSha"] == done[0]["headSha"]]
    worst = next((r for r in same if _VERDICTS[r["conclusion"]] == "FAILED"), same[0])
    return {"last_sha": worst["headSha"], "last_result": _VERDICTS[worst["conclusion"]], "url": str(worst.get("url", "")),
            "workflow": str(worst.get("workflowName") or ""), "run_id": str(worst.get("databaseId") or "")}


def _count(root: Path, *revs: str) -> int | None:
    rc, out = git(root, "rev-list", "--count", *revs)
    return int(out) if rc == 0 and out.strip().isdigit() else None


def _unchecked(root: Path, checked: str | None) -> tuple[int | None, str]:
    """``(commits, note)`` that GitHub has not checked. After a rebase, commits whose patch was checked are not counted."""
    if checked and rev_parse(root, checked):
        if git(root, "merge-base", "--is-ancestor", checked, "HEAD")[0] == 0:
            return _count(root, f"{checked}..HEAD"), ""
        return (_count(root, "--cherry-pick", "--right-only", "--no-merges", f"{checked}...HEAD"),
                "history was rewritten since that run; only commits with new content are counted")
    note = "the checked commit is not in this clone; counted from main" if checked else "counted from main"
    main = next((m for m in MAIN_CANDIDATES if rev_parse(root, m)), None)
    return (_count(root, f"{main}..HEAD") if main else None), note


def push_status(root: Path) -> dict[str, Any] | None:
    """Facts for the current branch, or ``None`` when the repository has no GitHub workflows."""
    rc, top = git(root, "rev-parse", "--show-toplevel")
    if rc != 0 or not any((Path(top.strip()) / ".github" / "workflows").glob("*.y*ml")):
        return None
    rc, branch = git(root, "symbolic-ref", "--short", "-q", "HEAD")
    runs = _gh_runs(root, branch.strip()) if rc == 0 and branch.strip() else "no branch is checked out"
    if isinstance(runs, str):
        return {"state": "UNVERIFIED", "reason": runs}
    last = _last_checked(runs)
    count, note = _unchecked(root, last["last_sha"] if last else None)
    if count is None:
        return {"state": "UNVERIFIED", "reason": "git could not count the commits"}
    facts = last or {"last_sha": "", "last_result": "none", "url": "", "workflow": "", "run_id": ""}
    return {"state": "ok", "unchecked": count, "note": note, **facts, "branch": branch.strip(),
            "running": any(r.get("status") != "completed" for r in runs), "suggest_push": count >= PUSH_AT}


def _failed_warning(status: dict[str, Any]) -> str:
    """Names the red run, so it is read before more commits are stacked on top of it."""
    run = " ".join(filter(None, ["run", status.get("run_id"), f"({status['workflow']})" if status.get("workflow") else ""]))
    view = f"gh run view {status['run_id']} --log-failed" if status.get("run_id") else "gh run list"
    return (f"  WARNING: the last GitHub {run} on {status.get('branch') or 'this branch'} FAILED: {status['url'] or 'no url'}. "
            f"Read why ({view}) before adding commits on top.")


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print how many commits GitHub CI has not checked (never pushes)")
    parser.add_argument("--root", default=".", help="Repository root (default: .)")
    for text in render(push_status(Path(parser.parse_args().root).resolve())):
        print(text)
