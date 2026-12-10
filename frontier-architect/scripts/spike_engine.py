#!/usr/bin/env python3
"""Zero-dependency SPIKE lifecycle manager backed by ``.frontier/spikes/<slug>/``.

Each SPIKE owns ``state.json`` (machine state), ``SPIKE_SPEC.md`` (the six-line
``spike-protocol.md`` section 5 template) and, once closed, ``SPIKE_VERDICT.md``.
Never touches ``.TODO/`` plans. Pure stdlib, UTF-8 LF.
"""

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import plan_state
from plan_parser import slugify

SPIKES_REL = Path(".frontier") / "spikes"
RESULTS = ("pass", "fail", "inconclusive")
DEFAULT_TIMEBOX_DAYS = 7
TBD = "TBD"


def spikes_dir(root: Path) -> Path:
    return root / SPIKES_REL


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def load_state(root: Path, slug: str) -> dict[str, Any] | None:
    path = spikes_dir(root) / slug / "state.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("slug"), str) else None


def save_state(root: Path, state: dict[str, Any]) -> None:
    _write(spikes_dir(root) / state["slug"] / "state.json", json.dumps(state, indent=2, sort_keys=True) + "\n")


def load_all(root: Path) -> list[dict[str, Any]]:
    base = spikes_dir(root)
    if not base.is_dir():
        return []
    states = [load_state(root, p.name) for p in sorted(base.iterdir()) if p.is_dir()]
    return [s for s in states if s]


def is_stale(state: dict[str, Any], now: datetime | None = None) -> bool:
    """An ``active`` SPIKE older than its timebox is stale."""
    if state.get("status") != "active":
        return False
    try:
        created = datetime.fromisoformat(str(state["created"]).replace("Z", "+00:00"))
        raw = state.get("timebox_days")
        days = DEFAULT_TIMEBOX_DAYS if raw is None else int(raw)
    except (KeyError, TypeError, ValueError):
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (now or _now()) - created > timedelta(days=days)


def summarize(root: Path, now: datetime | None = None) -> dict[str, Any]:
    states = load_all(root)
    counts = {"active": 0, "closed": 0, "promoted": 0}
    for s in states:
        counts[s.get("status", "active")] = counts.get(s.get("status", "active"), 0) + 1
    stale = [s["slug"] for s in states if is_stale(s, now)]
    return {"counts": counts, "stale": stale, "spikes": states}


def render_spec(s: dict[str, Any]) -> str:
    return (
        f"# SPIKE Spec: {s['slug']}\n\n"
        f"1. **Riskiest assumption (SRA)**: {s['sra']}\n"
        f"2. **Metric**: {s['metric']}\n"
        f"3. **Pass threshold / fail threshold**: {s['pass_threshold']} / {s['fail_threshold']}\n"
        f"4. **Fixture and timebox**: {s['fixture']}; {s['timebox_days']} day(s)\n"
        f"5. **Decision rule**: {s['decision_rule']}\n"
        f"6. **Where it lives**: `{s['scratch']}`\n"
    )


def render_verdict(s: dict[str, Any]) -> str:
    return (
        f"# SPIKE Verdict: {s['slug']}\n\n"
        f"- **Result**: {s['verdict']}\n"
        f"- **Closed**: {s['closed']}\n"
        f"- **Measured**: {s.get('measured') or TBD}\n"
        f"- **SRA**: {s['sra']}\n"
        f"- **Decision rule**: {s['decision_rule']}\n\n"
        f"## Evidence\n\n{s.get('evidence') or TBD}\n"
    )


def init_spike(root: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    slug = slugify(args.slug) if re.search(r"[A-Za-z0-9]", str(args.slug)) else ""
    if not slug:
        return 1, {"error": "invalid slug"}
    if load_state(root, slug) is not None:
        return 1, {"error": f"SPIKE '{slug}' already exists"}
    state = {
        "slug": slug, "status": "active", "verdict": None, "created": _now().isoformat(), "closed": None,
        "sra": args.sra, "metric": args.metric or TBD, "pass_threshold": args.pass_threshold or TBD,
        "fail_threshold": args.fail_threshold or TBD, "fixture": args.fixture or TBD,
        "decision_rule": args.decision_rule or TBD, "timebox_days": args.timebox_days,
        "scratch": f".frontier/scratch/{slug}/", "promoted_plan": None,
    }
    plan_state.get_frontier_dir(root)
    save_state(root, state)
    _write(spikes_dir(root) / slug / "SPIKE_SPEC.md", render_spec(state))
    return 0, state


def close_spike(root: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    state = load_state(root, slugify(args.slug))
    if state is None:
        return 1, {"error": f"unknown SPIKE '{args.slug}'"}
    if state["status"] != "active":
        return 1, {"error": f"SPIKE '{state['slug']}' is already {state['status']}"}
    state.update(status="closed", verdict=args.result, closed=_now().isoformat(),
                 measured=args.measured, evidence=args.evidence)
    plan_state.get_frontier_dir(root)
    save_state(root, state)
    _write(spikes_dir(root) / state["slug"] / "SPIKE_VERDICT.md", render_verdict(state))
    return 0, state


def render_plan(s: dict[str, Any]) -> str:
    return (
        f"# Implementation Plan: {s['slug']} (promoted from SPIKE)\n\n"
        f"> **Status:** Active\n"
        f"> **Source:** SPIKE `.frontier/spikes/{s['slug']}/` (verdict: {s['verdict']}; measured: {s.get('measured') or TBD})\n\n"
        f"## Milestone 1: Productionize `{s['slug']}`\n"
        f"- [ ] **TBD/path**: Implement the validated assumption: {s['sra']}\n"
        f"- [ ] **TBD/tests**: Add tests asserting the SPIKE pass threshold ({s['pass_threshold']})\n\n"
        f"**Verifier (Milestone 1):** TBD (OS-agnostic command)\n"
    )


def promote_spike(root: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    state = load_state(root, slugify(args.slug))
    if state is None:
        return 1, {"error": f"unknown SPIKE '{args.slug}'"}
    if state["status"] == "promoted":
        return 1, {"error": f"SPIKE '{state['slug']}' is already promoted to {state['promoted_plan']}"}
    if state["status"] != "closed":
        return 1, {"error": f"SPIKE '{state['slug']}' is still active; close it with `spike verdict` first"}
    if state["verdict"] != "pass" and not getattr(args, "force", False):
        return 1, {"error": f"SPIKE '{state['slug']}' verdict is {state['verdict']}; use --force to promote anyway"}
    stem = state["slug"]
    rel = f".TODO/{stem if stem.endswith('_plan') else stem + '_plan'}.md"
    if (root / rel).exists():
        return 1, {"error": f"{rel} already exists; refusing to overwrite"}
    _write(root / rel, render_plan(state))
    state.update(status="promoted", promoted_plan=rel)
    plan_state.get_frontier_dir(root)
    save_state(root, state)
    return 0, state


def summary_lines(root: Path, now: datetime | None = None) -> list[str]:
    """One-line SPIKE summary plus a warning per stale SPIKE; empty when no SPIKEs exist."""
    s = summarize(root, now)
    if not s["spikes"]:
        return []
    c = s["counts"]
    head = f"SPIKES: active={c['active']} closed={c['closed']} promoted={c['promoted']} stale={len(s['stale'])}"
    return [head, *(f"! stale SPIKE (past timebox): {slug}" for slug in s["stale"])]


def _fmt_row(s: dict[str, Any], stale: bool) -> str:
    flag = " STALE" if stale else ""
    return f"  {s['slug']:<40} {s['status']:<9} {s.get('verdict') or '-':<13}{flag}"


def _emit(payload: dict[str, Any], as_json: bool, text: str) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True) if as_json else text)


def _fail(msg: str, as_json: bool) -> int:
    print(json.dumps({"error": msg}) if as_json else f"[spike] error: {msg}")
    return 1


def cmd_spike(root: Path, args: argparse.Namespace) -> int:
    action = getattr(args, "spike_action", None) or "status"
    as_json = bool(getattr(args, "json", False))
    if action in ("init", "verdict", "promote"):
        rc, payload = {"init": init_spike, "verdict": close_spike, "promote": promote_spike}[action](root, args)
        if rc:
            return _fail(payload["error"], as_json)
        _emit(payload, as_json, f"[spike] {action}: {payload['slug']} -> {payload['status']}")
        return 0
    summary = summarize(root)
    slug = getattr(args, "slug", None)
    if slug:
        state = load_state(root, slugify(slug))
        if state is None:
            return _fail(f"unknown SPIKE '{slug}'", as_json)
        _emit(state, as_json, _fmt_row(state, is_stale(state)))
        return 0
    c = summary["counts"]
    head = f"SPIKES: active={c['active']} closed={c['closed']} promoted={c['promoted']} stale={len(summary['stale'])}"
    rows = [_fmt_row(s, s["slug"] in summary["stale"]) for s in summary["spikes"]] if action == "list" else []
    _emit(summary, as_json, "\n".join([head, *rows]))
    return 0


def register_spike_parser(sub: Any, root_parent: argparse.ArgumentParser) -> None:
    p = sub.add_parser("spike", parents=[root_parent], help="SPIKE lifecycle ledger (.frontier/spikes/)")
    p.add_argument("--json", action="store_true")
    ssub = p.add_subparsers(dest="spike_action")
    init = ssub.add_parser("init", parents=[root_parent], help="Create a SPIKE with a six-line spec")
    init.add_argument("slug")
    init.add_argument("--sra", required=True, help="Single riskiest assumption (falsifiable)")
    for flag in ("metric", "pass-threshold", "fail-threshold", "fixture", "decision-rule"):
        init.add_argument(f"--{flag}", default=None)
    init.add_argument("--timebox-days", type=int, default=DEFAULT_TIMEBOX_DAYS)
    init.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    ssub.add_parser("list", parents=[root_parent]).add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    st = ssub.add_parser("status", parents=[root_parent], help="Read-only summary (optionally one SPIKE)")
    st.add_argument("slug", nargs="?")
    st.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    pro = ssub.add_parser("promote", parents=[root_parent], help="Scaffold .TODO/<slug>_plan.md from a closed pass SPIKE")
    pro.add_argument("slug")
    pro.add_argument("--force", action="store_true", help="Promote even when the verdict is not pass")
    pro.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    ver = ssub.add_parser("verdict", parents=[root_parent], help="Close a SPIKE with a result")
    ver.add_argument("slug")
    ver.add_argument("--result", required=True, choices=RESULTS)
    ver.add_argument("--measured", default=None)
    ver.add_argument("--evidence", default=None)
    ver.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
