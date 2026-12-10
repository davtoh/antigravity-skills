# Retrospective Recipe: Claude Code

> Claude Code vocabulary. Adapter: [`claude-adapter.md`](./claude-adapter.md). Shared rules and the five parts: [`retrospective-recipe.md`](./retrospective-recipe.md). The Antigravity twin is [`retrospective-gemini.md`](./retrospective-gemini.md).

Inputs: `--plan SLUG` or `--cids ID...`, triggered by `/frontier-architect retrospective` or `retrospect` (Claude session ids; the current one is `$CLAUDE_CODE_SESSION_ID`, recorded in `.frontier/sessions.jsonl`). Pass `--vendor` when the id could be either vendor.

## Part 1. Chronology, before/after skill evolution, and Prior-Retro Closure

Run `plan_engine.py retro-history trend --root .` and `plan_engine.py retro-history issues --root .` first to flag any defect recurring `>= 2` times plus persistent `open`/`monitoring`/`regressed` issues in `.frontier/retro_issues.json` and verify whether each action item from the prior retrospective (`retro_history.jsonl`) is `Fixed` or `Recurring`, then run `diagnose.py transcript-audit --plan <slug>` (or `--cids`) with both table output and `--json`, plus `--list` with `Bash` to find timestamps. **Never `Read` a session `.jsonl`.** Order sessions by start time; give role, model tiers, steps, failures, subagents, duplicate reads, and parallel-edit/correction flags. Check `git log` on `skills/` and `rules/` for mid-stream changes; skill/rule changes not diffed per session are **not verified**. Delegate sweeps of more than 3 to 4 files to `Agent` with `subagent_type: Explore` and wait for its notification. Apply shared rule 6 (one `Next: /frontier-architect regress-audit` line when the branch changed `skills/`).

## Part 2. Root-cause matrix and Token-Waste Ledger

Table: `# | Finding | Class | Evidence | Proposed fix`. Class: **agent mistake**, **tooling bug**, **real product bug**, **tooling false positive**. Evidence is an audit step number only. Summarize effective work vs token waste (`REPEAT >= 3x`, `subagent_overlap_reads`, verifier timeouts, CLI arg errors, `> 120`-step bloat).

## Part 3. Learning scaffold, `/learn`, and Unsolicited Runtime Telemetry Audit

Audit `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md` for stale or polluted entries. **Even if the user did not ask**, sweep `.diagnostics/` and working trees across touched repos via `diagnose.py traces --path <repo>`, `diagnose.py runs list --path <repo>` (`timeout`/`exit=124` or orphaned `running`), `diagnose.py observations list --path <repo>`, `diagnose.py scan --path <repo>`, and `git status -s` so runtime tracebacks, deadlocks/hangs, active architectural defects, and uncommitted fixes are surfaced for resolution. Pass `/frontier-architect` over every `/learn` candidate: fix recurring script bugs or CLI friction at their SSOT in `skills/` before proposing prose rules. Collect `/learn` candidates **in the proposal file only**; promote them to `AGENTS.md` or memory only after the user decides. Do not use `learn-from-review` (it learns from PR review comments only). Check the `CLAUDE.md` size per D8 (24,000 bytes; follow the `@AGENTS.md` import) before proposing rule additions.

## Part 4. Plan granularity, master-roadmap alignment, and Adaptive Signal Probes

Were milestones right-sized (`~40–90` steps) or overloaded (`> 120` steps), and were pre-plan (`init`) sessions cleanly separated from execution? Check `plan_engine.py status` and pending commits: does the master roadmap match what was built? Auto-investigate every `CORRECTION`, `TIMEOUT`, `has_commit_hint: false` flag on file-editing sessions, and `Retrospective integrity` warning. Propose splits or merges as diffs.

## Part 5. Deliverable, Coverage Check, and Recipe Evolution Gate

Write `.TODO/learning_proposal.md`; if it exists, write `.TODO/learning_proposal_<scope>.md` (never overwrite). Surface the proposal path/link plus a 2–3 line summary in visible chat (or `ExitPlanMode`) before/alongside `AskUserQuestion` (naming the proposal file in the first question). Then ask each decision with `AskUserQuestion`, **one decision at a time, recommended option first** (Zero-Dangling-Question Invariant applies), **include a Coverage & Recipe-Evolution question asking whether all session issues were captured and whether any missed issue should be added as a permanent check in `retrospective-recipe.md` or SSOT scripts**, and **always end with a final open-review question** asking for any additional observations, corrections to the learning proposal, or extra requests. **No edits to skills, rules, `AGENTS.md`, `CLAUDE.md` or the repo before the user decides.**

**Final step after applying the decisions:** record the retrospective via `plan_engine.py retro-history record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings <tags...>] [--metrics <tag=val/total...>] --root .` (escalate `>= 2` recurring tags) and log applied fixes via `plan_engine.py retro-history corrective --tag <tag> --action "<desc>" --root .` (moving open/regressed issues in `.frontier/retro_issues.json` to `monitoring` until `clean_streak >= 2` closes them), then run `diagnose.py commit-hint --root . --title "<imperative>" --verify "<command you ran>"` (never commits) and paste its `Suggested Commit` block into your closing reply. No `plan_engine advance` runs for retrospective follow-ups, so this is the only producer; do not rely on remembering to write one.
