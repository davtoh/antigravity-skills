# Retrospective Recipe

> Running under Claude Code? Read [`claude-adapter.md`](./claude-adapter.md) first. Vendor vocabulary lives only in §4.

Invoked by `/frontier-architect retrospective [--plan SLUG | --cids ID...] [--vendor ...] [--recipe gemini|claude]`.

## 1. Recipe selection precedence (D3)

| Priority | Source | Result |
| :-- | :-- | :-- |
| 1 | `--recipe <name>` | that recipe |
| 2 | env `RETROSPECTIVE_RECIPE` | that recipe |
| 3 | runtime: `CLAUDECODE=1` | `claude` |
| 4 | anything else | `gemini` |

The recipe follows the **runtime**, not the logs: a Claude session may audit Antigravity logs (`--vendor gemini`) and still use the Claude recipe.

Both recipes share §2 and §3; follow only the matching vendor section in §4.

## 2. Shared rules (both recipes)

1. **Audit, never load raw logs.** Start with `plan_engine.py retro-history trend --root .` and `plan_engine.py retro-history issues --root .` (recurring defects, open issues, metrics, corrective history; no prior CID needed) and `diagnose.py transcript-audit` (and `--list` to find sessions). Never read a session `.jsonl` or brain folder directly.
2. **Propose diffs only.** The deliverable is `learning_proposal*.md`; **no edits to skills, rules, `AGENTS.md`, `CLAUDE.md` or the repo before the user decides.**
3. **Surface the proposal before asking, one decision at a time, and close with open review.** Output the clickable link to `learning_proposal*.md` plus a 2–3 line summary in visible chat before/alongside invoking the question tool (naming the proposal filename in the first question). Ask one decision per question, recommended option first, and **always end with a final open-review question** (`"Any additional observations, corrections to the learning proposal, or extra requests before we proceed?"`).
4. **Honest reporting (Axiom 9):** label every finding `Verified` or `UNVERIFIED`; call out tooling false positives instead of blaming the agent.
5. **Never overwrite & record outcomes.** Never overwrite an existing `learning_proposal.md`; use a suffixed name (`learning_proposal_<scope>.md`). After applying user decisions, record outcomes via `plan_engine.py retro-history record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings <tags...>] [--metrics <tag=val/total...>] --root .`, log applied fixes via `plan_engine.py retro-history corrective --tag <tag> --action "<desc>" --root .` (which moves open/regressed issues to `monitoring` and preserves corrective history in `.frontier/retro_issues.json` until `clean_streak >= 2` closes them), and escalate any finding tag with recurrence `>= 2` to an SSOT tooling fix or recipe rule update.

6. **Unpushed work and CI state:** in Part 1 report `git rev-list --count @{u}..HEAD` per touched repo (commits ahead of the remote; say `no upstream` when there is none) and the last CI result (`gh run list --limit 1`, else the last recorded `diagnose.py ci` exit); mark either `UNVERIFIED` when it cannot be read. Local commits that were never pushed are not delivered work.

7. **Regress-audit nudge:** if `git diff --name-only $(git merge-base HEAD main)..HEAD` touches any monorepo `skills/` path or standalone root-level skill directory (`*/SKILL.md`, `*/scripts/`, `*/references/`), print exactly one line `Next: /frontier-architect regress-audit` (see [`regress-audit-recipe.md`](./regress-audit-recipe.md)); print nothing otherwise. Applies in Part 1 of both vendors.

## 3. The five parts (same in both recipes)

1. **Chronology, before/after skill evolution, and Prior-Retro Closure Audit:** compare `retro-history trend` tags and the prior retrospective's proposals against the audited sessions, marking each prior defect `Fixed` vs `Recurring (ESCALATE)`.
2. **Root-cause matrix & Token-Waste vs Effectiveness Ledger:** the deliverable must have both sections **What went well** and **What went wrong, and a better approach** (write `none` when empty, never omit). Then classify each problem and break down effective work vs token waste (repeated reads `>= 3x`, subagent overlap reads, verifier timeouts, CLI arg errors, single-milestone bloat).
3. **Learning scaffold & Unsolicited Runtime Telemetry Sweep:** audit `LEARNING_SCAFFOLD.md`, `LEARN_QUEUE.md`, and the rules-file size cap (`24,000` bytes). Always run `diagnose.py traces --path <repo>`, `diagnose.py runs list --path <repo>` (flagging `timeout`/`exit=124` and orphaned `running` runs), `diagnose.py observations list --path <repo>`, `diagnose.py scan --path <repo>`, and `git status -s` across touched repos to surface crashes, hangs, quarantined defects and uncommitted fixes.
4. **Plan granularity, master-roadmap alignment, and Adaptive Signal Probes:** check milestone step budgets (`~40–90` ideal vs `> 120` bloated), pre-plan separation, and auto-investigate every `CORRECTION`, `TIMEOUT`, `has_commit_hint: false` on file-editing sessions, `CDP --live` handshake failures, unlogged `/app-debugger` sessions (`is_debug_session && !has_debug_retro` at `>= 20` steps), and `Retrospective integrity` warning; classify every `hook_block` as correct deny or false positive; carry every `COMMITS` finding (wrong plan, deleted plan, repeated file list, open milestone, redundant ledger, file names as the subject, a `Verification:` command the session never ran) into the matrix.
5. **Deliverable `learning_proposal*.md`, Unadopted Agent Proposals, Coverage Check & Recipe Evolution Gate:** include a mandatory **`## Unadopted Agent Proposals (Not Yet in Any Plan)`** section compiling every `unadopted` proposal surfaced by `diagnose.py transcript-audit` (`proposals` in `--json` and `PROPOSALS` lines in markdown) plus any session `--proposal` entries from `retrospectives.json` / `LEARN_QUEUE.md`, and triage each item with the user via one of three actions: **Promote to backlog plan**, **Add to `LEARN_QUEUE`**, or **Dismiss** (persist accepted items via `plan_engine.py retrospective --proposal "<desc>"` when logging). Also answer in every retro **"What did we write down twice, and who reads each copy?"** (a copy nobody reads is a finding), ask one decision per proposed diff, **ask whether automated checks caught every issue (propose a permanent check here or in SSOT scripts for each gap)**, and close with the open-review question.

Final step after applying decisions: run `diagnose.py commit-hint --root . --title "<imperative>" --verify "<command you ran>"` (never commits) and paste its `Suggested Commit` block in the closing reply; no `plan_engine advance` runs for retrospective follow-ups, so it is the only producer. Inspect `diagnose.py transcript-audit` with both table and `--json` output, order sessions by start time, and per session give role, model tiers, steps, failures, subagents, duplicate reads, parallel-edit/correction flags. Evidence in the matrix is an audit step number, never a raw log excerpt. Class values: **agent mistake**, **tooling bug**, **real product bug**, **tooling false positive**. Matrix columns: `# | Finding | Class | Evidence | Proposed fix`. Fix recurring script bugs or CLI friction at their SSOT in `skills/` before proposing prose rules for any `/learn` candidate.

## 4. Vendor sections

### Claude Code

Adapter: [`claude-adapter.md`](./claude-adapter.md). Session ids: `$CLAUDE_CODE_SESSION_ID` (also in `.frontier/sessions.jsonl`); pass `--vendor` when an id could be either vendor.

- **Part 1:** **Never `Read` a session `.jsonl`.** Check `git log` on `skills/` and `rules/` for mid-stream changes; undiffed changes are **not verified**. Delegate sweeps of more than 3 to 4 files to `Agent` with `subagent_type: Explore` and wait for its notification.
- **Part 3:** collect `/learn` candidates in the proposal file only; promote to `AGENTS.md` or memory after the user decides. Do not use `learn-from-review` (PR review comments only). Check the `CLAUDE.md` size per D8 (24,000 bytes; follow the `@AGENTS.md` import) before proposing rule additions.
- **Part 5:** write `.TODO/learning_proposal.md` (suffixed name if it exists). Surface the path plus a 2–3 line summary in visible chat (or `ExitPlanMode`) before/alongside `AskUserQuestion`. One decision per `AskUserQuestion`, recommended first, including the Coverage & Recipe-Evolution question, and finish with the open-review question.

### Gemini / Antigravity

Keeps the user's FOR RETROSPECTIVE vocabulary (`ask_question`, `research`, `RequestFeedback`). Under Claude Code read [`claude-adapter.md`](./claude-adapter.md) and use the Claude section. Session ids come from the brain folder names.

- **Part 1:** prior retrospective CIDs are before/after anchors but excluded from execution step/failure averages. Run `git -C "<config_dir>/skills" log` for mid-stream skill changes; mark `rules/` (outside `skills/.git`) or undiffed changes **not verified**. Delegate sweeps of more than 3 to 4 files to a `research` subagent (`Model: 'flash'`) and wait for its `SYSTEM_MESSAGE`.
- **Part 3:** audit `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md` for stale, duplicate or polluted entries; check `AGENTS.md` size against 24,000 bytes before proposing rule additions; keep `/learn` handling as the user wrote it.
- **Part 5:** write `learning_proposal.md` as an artifact with `RequestFeedback: true` (suffixed if it exists); exit Plan Mode via `exit_plan_mode` first. Output the clickable `file:///` link plus a 2–3 line summary before/alongside `ask_question`, one call per decision, recommended first, including the Coverage & Recipe-Evolution question, ending with the open-review question. Do not edit skills, rules or the repo before the user decides.
