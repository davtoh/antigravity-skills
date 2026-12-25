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

Recipe follows the **runtime**, not the logs or `--vendor`.

Follow §2, §3, your vendor's §4.

## 2. Shared rules (both recipes)

1. **Audit, never load raw logs.** If `.git` is absent and `skills/.git` exists, resolve `--root skills` before reading scaffolds or retro history. Run `plan_engine.py retro-history trend --root .` and `retro-history issues --root .` (recurring defects, metrics, corrective history) plus `diagnose.py transcript-audit` (`--list` to find sessions). Never read a session `.jsonl` or brain folder directly.
2. **Propose diffs only.** The deliverable is `learning_proposal*.md`; **no edits to skills, rules, `AGENTS.md`, `CLAUDE.md` or the repo before the user decides.**
3. **Surface the proposal before asking, one decision at a time, and close with open review.** Output the clickable link to `learning_proposal*.md` plus a 2–3 line summary in visible chat before/alongside invoking the question tool (naming the proposal filename in the first question). Ask one decision per question, recommended option first, and **always end with a final open-review question** (`"Any additional observations, corrections to the learning proposal, or extra requests before we proceed?"`).
4. **Honest reporting (Axiom 9):** label every finding `Verified` or `UNVERIFIED`; call out tooling false positives instead of blaming the agent.
5. **Never overwrite & record outcomes.** Use `learning_proposal_<scope>.md` if `learning_proposal.md` exists. After user decisions, run `plan_engine.py retro-history record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings <tags...>] [--metrics <tag=val/total...>] --root .`, log fixes via `plan_engine.py retro-history corrective --tag <tag> --action "<desc>" --root .` (`monitoring` in `.frontier/retro_issues.json` until `clean_streak >= 2`), and escalate tags with recurrence `>= 2` to an SSOT fix or recipe update.

6. **Unpushed work and CI state:** in Part 1 report `git rev-list --count @{u}..HEAD` per touched repo (or `no upstream`) and the last CI result (`gh run list`, else the last recorded `diagnose.py ci` exit); compare push and PR runs of one commit (red and green = flaky); mark either `UNVERIFIED` when it cannot be read. Unpushed commits are not delivered work.

7. **One next step:** close with exactly one `Next:` line and its reason: `/frontier-architect continue <slug>` when a plan was registered, else the most useful step. Run `diagnose.py regress-audit --due`; on `due:`, add to the reason that a [`regress-audit`](./regress-audit-recipe.md) is needed before the PR, never as a second `Next:` line. On `not due:`, leave it out.

## 3. The five parts (same in both recipes)

1. **Chronology, before/after skill evolution, and Prior-Retro Closure Audit:** compare `retro-history trend` tags and the prior retrospective's proposals against the audited sessions, marking each prior defect `Fixed` vs `Recurring (ESCALATE)`.
2. **Root-cause matrix & Token-Waste Ledger:** include both **What went well** and **What went wrong, and a better approach** (`none` if empty). Classify each problem and separate effective work from token waste (repeated reads `>= 3x`, subagent overlap, verifier timeouts, CLI arg errors, bloat).
3. **Scaffold & Telemetry Sweep:** audit `LEARNING_SCAFFOLD.md`, `LEARN_QUEUE.md`, and the `24,000`-byte rules cap; check each open tool gap against the commits made since; `--close-gap` fixed ones. Run `diagnose.py traces`, `runs list` (`timeout`/`exit=124`, orphan `running`), `observations list`, `scan`, and `git status -s` across touched repos.
4. **Granularity & Adaptive Signal Probes:** check step budgets (`~40–90` ideal, `> 120` bloated), pre-plan split, and investigate every `CORRECTION`, `TIMEOUT`, `has_commit_hint: false`, `CDP --live` failure, unlogged `/app-debugger` (`is_debug_session && !has_debug_retro` at `>= 20` steps), and `Retrospective integrity` warning; check the master roadmap (`plan_engine.py status`) against what was built; report every `plan-status` `ledger_lag` plan as a finding, even with a clean audit; classify every `hook_block`; read every user message (`USER SAID`), list each complaint or repeat (`CORRECTION` misses some); carry every `COMMITS` finding into the matrix.
5. **Deliverable `learning_proposal*.md`, Unadopted Agent Proposals & Recipe Gate:** add **`## Unadopted Agent Proposals (Not Yet in Any Plan)`** compiling `transcript-audit` `proposals` (`PROPOSALS` lines) plus `--proposal` entries from `retrospectives.json` / `LEARN_QUEUE.md`; triage each (**Promote to backlog plan**: one `- [ ]` item for doc-only edits with the same verifier, one per code change / **Add to `LEARN_QUEUE`** / **Dismiss**; log via `retrospective --proposal`). Answer **"What did we write down twice, and who reads each copy?"**, ask one decision per diff, ask the **Coverage & Recipe-Evolution question** (what did checks or this recipe miss? propose SSOT checks), and close with open review.
   - **Cross-Machine & Multi-Repo Handoff:** whenever a retrospective touches external repos (or before switching machines), run `plan_engine.py compile-pending --repos <repo...>` to report per-repo unpushed commits and gitignored pending counts (`.frontier/` and `.diagnostics/`), and offer `plan_engine.py compile-pending --root <repo> --write --init` for every repo with pending local state so nothing stays stranded off-Git.

Final step after applying decisions: run `diagnose.py commit-hint --root . --title "<imperative>" --verify "<command you ran>"` and follow the commit contract (`AGENTS.md` §5: show, ask, `--commit <id>` on yes); no `plan_engine advance` runs for retrospective follow-ups, so it is the only producer. Inspect `diagnose.py transcript-audit` with both table and `--json` output, order sessions by start time, and per session give role, model tiers, steps, failures, subagents, duplicate reads, parallel-edit/correction flags. Evidence in the matrix is an audit step number, never a raw log excerpt. Class values: **agent mistake**, **tooling bug**, **real product bug**, **tooling false positive**. Matrix columns: `# | Finding | Class | Evidence | Proposed fix`. Fix recurring script bugs or CLI friction at their SSOT in `skills/` before proposing prose rules for any `/learn` candidate.

## 4. Vendor sections

### Claude Code

Adapter: [`claude-adapter.md`](./claude-adapter.md). Session ids: `$CLAUDE_CODE_SESSION_ID` (also in `.frontier/sessions.jsonl`); pass `--vendor` when an id could be either vendor.

- **Part 1:** **Never `Read` a session `.jsonl`.** Check `git log` on `skills/` and `rules/` for mid-stream changes; undiffed changes are **not verified**. Delegate sweeps of more than 3 to 4 files to `Agent` with `subagent_type: Explore` and wait for its notification.
- **Part 3:** collect `/learn` candidates in the proposal file only; promote to `AGENTS.md` or memory after the user decides. Do not use `learn-from-review` (PR review comments only). Check the `CLAUDE.md` size per D8 (24,000 bytes; follow the `@AGENTS.md` import) before proposing rule additions.
- **Part 5:** write `.TODO/learning_proposal.md` (suffixed name if it exists). Surface the path plus a 2–3 line summary in visible chat (or `ExitPlanMode`) before/alongside `AskUserQuestion`. Decision order and closing questions: §2 and §3.

### Gemini / Antigravity

Keeps the FOR RETROSPECTIVE vocabulary (`ask_question`, `research`, `RequestFeedback`). Session ids come from brain folder names.

- **Part 1:** prior retrospective CIDs are before/after anchors but excluded from execution step/failure averages. Run `git -C "<config_dir>/skills" log` for mid-stream skill changes; mark `rules/` (outside `skills/.git`) or undiffed changes **not verified**. Delegate sweeps of more than 3 to 4 files to a `research` subagent (`Model: 'flash'`) and wait for its `SYSTEM_MESSAGE`.
- **Part 3:** audit `LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md` for stale, duplicate or polluted entries; check `AGENTS.md` size against 24,000 bytes before proposing rule additions; keep `/learn` handling as the user wrote it.
- **Part 5:** write `learning_proposal.md` as an artifact with `RequestFeedback: true` (suffixed if it exists); exit Plan Mode via `exit_plan_mode` first. Output the clickable `file:///` link plus a 2–3 line summary before/alongside `ask_question`, one call per decision, recommended first, including the Coverage & Recipe-Evolution question, ending with the open-review question. Do not edit skills, rules or the repo before the user decides.
