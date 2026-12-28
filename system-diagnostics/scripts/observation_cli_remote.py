#!/usr/bin/env python3
"""`observations pull` and `observations verify-connector` handlers (hooked into observation_cli)."""

import json
from pathlib import Path
import sys
from typing import Any

import observation_choice as choice
import observation_pull as pull
import observation_verify as verify

ACTIONS = ["pull", "verify-connector"]


def add_flags(p: Any) -> None:
    p.add_argument("--url", default=None, help="pull/verify-connector/request-capture: app base URL, e.g. http://127.0.0.1:8000")
    p.add_argument("--allow-remote", action="store_true", help="pull: allow a non-loopback host (warns)")
    p.add_argument("--timeout", type=float, default=10.0, help="pull/verify-connector/request-capture: seconds per request")
    p.add_argument("--token", default=None, help="pull/verify-connector/request-capture: store access token (default: env FRONTIER_OBS_TOKEN)")
    p.add_argument("--resolve", action="append", default=None, metavar="OBS-NNN=ours|theirs|both@VERSION",
                   help="pull: decide a wording that pull listed as undecided (repeatable)")


def _interactive(a: Any) -> bool:
    """Ask only a person: a terminal on both ends and no machine-readable output."""
    return not a.json and sys.stdin.isatty() and sys.stdout.isatty()


def _ask(pairs: list[dict[str, Any]]) -> pull.Choices:
    """One answer per pair; `skip` leaves it for the next pull."""
    answers: pull.Choices = {}
    letters = {"o": "ours", "t": "theirs", "b": "both", "s": "skip"}
    for pair in pairs:
        print("\n".join(choice.describe(pair)))
        picked = ""
        while not picked:
            typed = input("  [o]urs / [t]heirs / [b]oth / [s]kip: ").strip().lower()
            picked = letters.get(typed) or (typed if typed in letters.values() else "")
        if picked != "skip":
            answers[pair["id"]] = (picked, pair["version"])
    return answers


def _run_pull(ws: Path, a: Any) -> dict[str, Any]:
    """Pull with the answers given in `--resolve`, and in a terminal those asked for before the single save."""
    choices = choice.parse(a.resolve or [])

    def once(**kw: Any) -> dict[str, Any]:
        return pull.pull(ws, a.url, a.status or "all", a.kind, a.timeout, a.token, choices=choices, project=getattr(a, "project", None) or "", **kw)

    if _interactive(a):
        choices = {**choices, **_ask(once(dry_run=True)["conflicts"])}
    return once()


def _err(action: str, msg: str, code: int) -> int:
    print(f"[diagnose observations {action}] Error: {msg}", flush=True)
    return code


def _pull(ws: Path, a: Any) -> int:
    if not a.url:
        return _err("pull", "--url is required", 2)
    try:
        warning = pull.check_url(a.url, a.allow_remote)
        if warning:
            print(warning, flush=True)
        counts = _run_pull(ws, a)
    except (pull.PullUsageError, ValueError) as exc:
        return _err("pull", str(exc), 2)
    except (KeyboardInterrupt, EOFError):
        return _err("pull", "interrupted; nothing written", 1)
    except pull.PullError as exc:
        return _err("pull", f"{exc}; nothing written", 1)
    total = counts["new"] + counts["updated"] + counts["unchanged"]
    if a.json:
        print(json.dumps({"pulled": total, **counts}))
    else:
        print(f"pulled {total} (new {counts['new']}, updated {counts['updated']}, unchanged {counts['unchanged']})")
        for item in counts["resolved"]:
            print(f"{item['id']}: kept {item['choice']}")
        for line in choice.undecided_lines(counts["conflicts"]):
            print(line)
        if counts["dropped_links"]:
            lost = ", ".join(f"{d['id']} -> {d['link']}" for d in counts["dropped_links"])
            print(f"note: dropped links to observations that were not pulled (remote IDs): {lost}")
        if counts["truncated"]:
            print("note: remote list truncated at 200; narrow with --status or --kind")
    return 0


def _verify(ws: Path, a: Any) -> int:
    if not a.url:
        return _err("verify-connector", "--url is required", 2)
    try:
        results = verify.run(a.url, a.timeout, a.token)
    except pull.PullError as exc:
        return _err("verify-connector", str(exc), 1)
    ok = verify.passed(results)
    if a.json:
        print(json.dumps({"ok": ok, "checks": results}, indent=2))
    else:
        for r in results:
            print(f"{r['result']:<4} {r['check']}" + (f": {r['detail']}" if r["detail"] else ""))
        print("CONFORMANT" if ok else "NOT CONFORMANT")
    return 0 if ok else 1


HANDLERS = {"pull": _pull, "verify-connector": _verify}
