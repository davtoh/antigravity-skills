# Retrospective Recipe Router

> Running under Claude Code? Read [`claude-adapter.md`](./claude-adapter.md) first. This router only picks a recipe; it holds no vendor vocabulary beyond the table below.

Invoked by `/frontier-architect retrospective [--plan SLUG | --cids ID...] [--vendor ...] [--recipe gemini|claude]`.

## 1. Recipe selection precedence (D3)

| Priority | Source | Result |
| :-- | :-- | :-- |
| 1 | `--recipe <name>` | that recipe |
| 2 | env `RETROSPECTIVE_RECIPE` | that recipe |
| 3 | runtime: `CLAUDECODE=1` | `claude` |
| 4 | anything else | `gemini` |

The recipe follows the **runtime**, not the logs: a Claude session may audit Antigravity logs (`--vendor gemini`) and still use the Claude recipe.

- Gemini / Antigravity runtime: follow [`retrospective-gemini.md`](./retrospective-gemini.md).
- Claude Code runtime: follow [`retrospective-claude.md`](./retrospective-claude.md).

## 2. Shared rules (both recipes)

1. **Audit, never load raw logs.** Start with `plan_engine.py retro-history trend --root .` and `plan_engine.py retro-history issues --root .` (to surface `>= 2` recurring defects plus persistent `open`/`monitoring`/`regressed` issues, metrics, and corrective history without needing a prior CID) and `diagnose.py transcript-audit` (and `--list` to find sessions). Never read a session `.jsonl` or brain folder directly.
2. **Propose diffs only.** The deliverable is `learning_proposal*.md`; **no edits to skills, rules, `AGENTS.md`, `CLAUDE.md` or the repo before the user decides.**
3. **Surface the proposal before asking, one decision at a time, and close with open review.** Output the clickable link to `learning_proposal*.md` plus a 2–3 line summary in visible chat before/alongside invoking the question tool (naming the proposal filename in the first question) so the user never has to hunt for the artifact. Ask one decision per question, recommended option first, and **always end with a final open-review question** (`"Any additional observations, corrections to the learning proposal, or extra requests before we proceed?"`).
4. **Honest reporting (Axiom 9):** label every finding `Verified` or `UNVERIFIED`; call out tooling false positives instead of blaming the agent.
5. **Never overwrite & record outcomes.** Never overwrite an existing `learning_proposal.md`; use a suffixed name (`learning_proposal_<scope>.md`). After applying user decisions, record outcomes via `plan_engine.py retro-history record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings <tags...>] [--metrics <tag=val/total...>] --root .`, log applied fixes via `plan_engine.py retro-history corrective --tag <tag> --action "<desc>" --root .` (which moves open/regressed issues to `monitoring` and preserves corrective history in `.frontier/retro_issues.json` until `clean_streak >= 2` closes them), and escalate any finding tag with recurrence `>= 2` to an SSOT tooling fix or recipe rule update.

6. **Regress-audit nudge:** if `git diff --name-only $(git merge-base HEAD main)..HEAD -- skills/` is non-empty, print exactly one line `Next: /frontier-architect regress-audit` (see [`regress-audit-recipe.md`](./regress-audit-recipe.md)); print nothing otherwise. Both `retrospective-*.md` Part 1 apply this rule.

## 3. The five parts (same in both recipes)

1. **Chronology, before/after skill evolution, and Prior-Retro Closure Audit:** compare `retro-history trend` tags and the prior retrospective's proposals against the audited sessions, marking each prior defect `Fixed` vs `Recurring (ESCALATE)`.
2. **Root-cause matrix & Token-Waste vs Effectiveness Ledger:** classify agent mistakes vs tooling bugs vs real product bugs vs tooling false positives, and break down effective work vs token waste (repeated reads `>= 3x`, subagent overlap reads, verifier timeouts, CLI arg errors, single-milestone bloat).
3. **Learning scaffold & Unsolicited Runtime Telemetry Sweep:** audit `LEARNING_SCAFFOLD.md`, `LEARN_QUEUE.md`, and the rules-file size cap (`24,000` bytes). **Even when the user did not ask**, run `diagnose.py traces --path <repo>`, `diagnose.py runs list --path <repo>` (flagging `timeout`/`exit=124` and orphaned `running` runs), `diagnose.py observations list --path <repo>`, `diagnose.py scan --path <repo>`, and `git status -s` across touched repos so runtime crashes, deadlocks/hangs, quarantined defects, and uncommitted fixes are surfaced automatically.
4. **Plan granularity, master-roadmap alignment, and Adaptive Signal Probes:** check milestone step budgets (`~40–90` ideal vs `> 120` bloated), pre-plan separation, and auto-investigate every `CORRECTION`, `TIMEOUT`, `has_commit_hint: false` on file-editing sessions, `CDP --live` handshake failures, unlogged `/app-debugger` sessions (`is_debug_session && !has_debug_retro` at `>= 20` steps), and `Retrospective integrity` warning.
5. **Deliverable `learning_proposal*.md`, Coverage Check & Recipe Evolution Gate:** ask one decision per proposed diff, **ask whether automated checks captured every issue experienced in the sessions (inspecting any uncaptured gap and proposing a permanent check in `retrospective-recipe.md` or SSOT scripts)**, and close with the open-review question.
