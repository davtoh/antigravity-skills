"""Historical lookup command extracted from plan_telemetry.py."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from plan_state import get_frontier_dir, load_json


def cmd_lookup(root: Path, args: argparse.Namespace) -> int:
    """Surface past decisions, milestones, commits, and retrospectives."""
    q = args.query.lower().strip()
    fdir = get_frontier_dir(root)
    ws = load_json(fdir / "state.json", {})
    results: list[dict[str, Any]] = []

    for item in ws.get("plan_history", []):
        if q in item.get("slug", "").lower() or q in item.get("title", "").lower():
            results.append({"type": "plan", "item": item})

    for pdir in (fdir / "plans").glob("*"):
        st = load_json(pdir / "state.json", {})
        if not st:
            continue
        for m in st.get("milestones", []):
            if q in m.get("title", "").lower() or q in m.get("commit_sha", "").lower():
                results.append({"type": "milestone", "plan": st.get("slug"), "milestone": m})
        for r in load_json(pdir / "retrospectives.json", []):
            learns = " ".join(r.get("learn_candidates", [])).lower()
            escs = " ".join(r.get("root_causes_escalated", [])).lower()
            if q in learns or q in escs:
                results.append({"type": "retrospective", "plan": st.get("slug"), "retro": r})

    if not results:
        print(f"[plan_engine] No historical decisions or plans matched query '{args.query}'.")
        return 0

    print(f"[plan_engine] Lookup results for '{args.query}' ({len(results)} matches):")
    for r in results:
        if r["type"] == "plan":
            print(f"  [PLAN] {r['item'].get('title')} ({r['item'].get('slug')}) - {r['item'].get('status')}")
        elif r["type"] == "milestone":
            m = r["milestone"]
            print(f"  [MILESTONE] Plan: {r['plan']} -> M{m.get('index')}: {m.get('title')} (sha: {m.get('commit_sha')})")
        elif r["type"] == "retrospective":
            print(f"  [RETRO] Plan: {r['plan']} M{r['retro'].get('milestone_index')}: Learn={r['retro'].get('learn_candidates')}")
    return 0
