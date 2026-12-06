# Retrospective Recipe: Gemini / Antigravity

> Running under Claude Code? Read [`claude-adapter.md`](./claude-adapter.md) first, then use [`retrospective-claude.md`](./retrospective-claude.md) instead. This file keeps the Antigravity vocabulary (`ask_question`, `research`, `RequestFeedback`) of the user's FOR RETROSPECTIVE prompt, unchanged in substance. Shared rules: [`retrospective-recipe.md`](./retrospective-recipe.md).

Inputs: plan slug or conversation ids (`--plan SLUG | --cids ID...`), triggered by `/frontier-architect retrospective` or `retrospect`. Session ids come from the brain folder names.

## Part 1. Chronology, before/after skill evolution, and Prior-Retro Closure

Run `plan_engine.py retro-history trend --root .` first to flag any defect recurring `>= 2` times and verify whether each action item from the prior retrospective (`retro_history.jsonl`) is `Fixed` or `Recurring`, then run `diagnose.py transcript-audit --plan <slug>` (or `--cids`) with both table output and `--json`, plus `--list` to find timestamps. Order sessions by start time (prior retrospective CIDs are useful as before/after baseline anchors, but exclude them from execution step/failure averages); for each give role, model tiers, steps, failures, subagents, duplicate reads, and parallel-edit/correction flags. Run `git -C "<config_dir>/skills" log` for mid-stream skill changes between sessions; mark `rules/` (when outside `skills/.git`) or any undiffed change as **not verified**. Delegate sweeps of more than 3 to 4 files to a `research` subagent (`Model: 'flash'`) and wait for its `SYSTEM_MESSAGE`. Apply shared rule 6 (one `Next: /frontier-architect regress-audit` line when the branch changed `skills/`).

## Part 2. Root-cause matrix and Token-Waste Ledger

Table: `# | Finding | Class | Evidence | Proposed fix`. Class is one of **agent mistake**, **tooling bug**, **real product bug**, **tooling false positive**. Evidence is a step number from the audit, never a raw log excerpt. Summarize effective work vs token waste (`REPEAT >= 3x`, `subagent_overlap_reads`, verifier timeouts, CLI arg errors, `> 120`-step bloat).

## Part 3. Learning scaffold, `/learn`, and Unsolicited Runtime Telemetry Audit

Audit `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md`: stale, duplicate or polluted entries (false flags). **Even if the user did not ask**, sweep `.diagnostics/` and working trees across touched repos via `diagnose.py traces --path <repo>`, `diagnose.py runs list --path <repo>` (`timeout`/`exit=124` or orphaned `running`), `diagnose.py observations list --path <repo>`, `diagnose.py scan --path <repo>`, and `git status -s` so runtime tracebacks, deadlocks/hangs, active architectural defects, and uncommitted fixes are surfaced for resolution. Pass `/frontier-architect` over every `/learn` candidate: fix recurring script bugs or CLI friction at their SSOT in `skills/` before proposing prose rules. Check the `AGENTS.md` size against the 24,000-byte threshold before proposing any rule addition. Keep `/learn` handling as the user wrote it.

## Part 4. Plan granularity, master-roadmap alignment, and Adaptive Signal Probes

Were milestones right-sized (`~40–90` steps) or overloaded (`> 120` steps, e.g., Step 1 collapsed into a single `M1/1` child plan), and were pre-plan (`init`) sessions cleanly separated from execution? Check `plan_engine.py status` and pending commits: does the master roadmap match what was built? Auto-investigate every `CORRECTION`, `TIMEOUT`, `has_commit_hint: false` flag on file-editing sessions, and `Retrospective integrity` warning. Propose splits or merges as diffs.

## Part 5. Deliverable, Coverage Check, and Recipe Evolution Gate

Write `learning_proposal.md` (artifact with `RequestFeedback: true`; if it already exists use a suffixed name) containing parts 1 to 4 and a numbered list of proposed changes as diffs; if Plan Mode is active, exit it via `exit_plan_mode` before writing `learning_proposal*.md`. In visible chat before/alongside `ask_question`, output the clickable `file:///` link to the proposal plus a 2–3 line summary (and name the proposal file in the first question) so the user never has to search for it. Then call `ask_question` once per decision, recommended option first, **include a Coverage & Recipe-Evolution question asking whether all session issues were captured and whether any missed issue should be added as a permanent check in `retrospective-recipe.md` or SSOT scripts**, and **always end with a final open-review question** asking for any additional observations, corrections to the learning proposal, or extra requests. **Do not edit skills, rules or the repo before the user decides.**

**Final step after applying the decisions:** record the retrospective via `plan_engine.py retro-history record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings <tags...>] --root .` (escalate `>= 2` recurring tags), then run `diagnose.py commit-hint --root . --title "<imperative>" --verify "<command you ran>"` (never commits) and paste its `Suggested Commit` block into your closing reply; no `plan_engine advance` runs for retrospective follow-ups, so this is the only producer.
