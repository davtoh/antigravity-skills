# Master Roadmap: Skills Token Efficiency, Tool-Call Reduction, Integration & Hygiene

> **Status:** NOT STARTED. Only Milestone 1 is active; M2..M6 are *Deferred to Next Turn / Milestone*.
> Origin: `/frontier-architect audit` of 2026-12-10. Use `plan_engine.py status|next`; do not re-read this file each session.
> Scope, structure, adapter location and risk policy were **chosen by the user on 2026-12-10** (see Decisions).

Goal: cut the per-session token and tool-call cost of the four skills, wire them together with less prose, and clear the debt that blocks it, with **zero behavior regression** at every milestone.

## Intent Ledger

| ID | Intent | Lands in |
| :--- | :--- | :--- |
| I1 | Measure before cutting: a committed token/size baseline and trigger-eval baseline that later milestones must not exceed or regress | M1 |
| I2 | Docs-only token cuts: merge retro recipes, dedupe cheatsheet vs cli-reference, lazy-load connector docs | M2 |
| I3 | Structural token cuts: one shared Claude adapter, slim `system-diagnostics` and `refactor-monolith` routers, trim descriptions | M3 |
| I4 | Split every file within 10 lines of the 350 ceiling before any new code lands | M4 |
| I5 | New CLI: `diagnose.py audit-brief` (replaces audit-recipe steps 1-3, 5) and `brief --compact` session digest | M5 |
| I6 | Hygiene: auto-generated ARCHITECTURE.md with a ci staleness check, archive completed plans, consume `learning_proposal_*` files, plan-doctor drift fixes | M6 |
| I7 | Every milestone ends with all four suites + `validate_skills.py` green and the M1 baselines not regressed | all |

## Decisions (user-chosen 2026-12-10)

| ID | Decision |
| :--- | :--- |
| D1 | Scope = everything in the audit: token cuts 1-5 and 7, `audit-brief` + session digest, hygiene, debt. |
| D2 | Shape = this Master Roadmap, one milestone per theme; child plan per milestone, `--parent <slug> --milestone N`. |
| D3 | Shared Claude adapter lives in `system-diagnostics/references/`; other skills point to it. `package-skill` must materialize a copy so a standalone-installed skill keeps working. |
| D4 | Description and router trims are **gated on trigger evals**: no trim merges unless trigger recall is no worse than the M1 baseline. |
| D5 | Careful on risk: each milestone proves no regression (full ci + baselines) before `advance`; one slice per commit so each is revertable. |

## Corrections found while planning (verify at M1; the audit was partly stale)

- `app-debugger/evals/trigger_eval.json` **exists** (ARCHITECTURE.md said it did not). Drop "add app-debugger trigger_eval"; M1 verifies it has a scorer and a baseline.
- `test_connector_scaffolder.py` **exists**. M1 re-derives the real list of untested scripts instead of trusting ARCHITECTURE.md section 6.
- Current suite counts are unknown per suite (a run showed 182 and 751 tests, all OK). M1 records them.

## Preconditions

- **P0:** `diagnose.py ci --root . --fast` exits 0 (it did on 2026-12-10 on `feature/skill-normalizations-strengthening-4`, clean tree). If red, stop and fix first.
- **P1:** work on a dedicated branch; one commit per slice; never commit without consent (`commit-hint` after each `advance`).

## Architectural Pre-Flight

- **Invariants:** observable CLI behavior unchanged except M5 additions; SSOT rule (fix in `system-diagnostics/scripts/`, never fork into shims); files <= 350 L, functions <= 40 L; stdlib only, `pathlib`, UTF-8 LF; tests use `Path(tempfile.mkdtemp()).resolve()`.
- **Flow risk:** every doc cut can break `test_adapter_gating`, `test_regression_guards`, `validate_skills.py` link checks or evals that quote the doc. Each slice runs those first.
- **Edge cases:** standalone skill install (adapter missing after consolidation); Gemini/Antigravity users reading vocab that moved; `package-skill` stripping/materializing; evals that grep reference text; recipes cited by name in `SKILL.md` Modes line; plans citing moved headings.
- **Verifier (every milestone):** `python system-diagnostics/scripts/diagnose.py ci --root . --fast` plus the M1 `test_token_baseline` and trigger-eval check.

---

## Milestone 1: Safety Net and Baselines (no behavior change)

**Child Plan**: .TODO/step_1_safety_net_and_baselines.md

- [x] **system-diagnostics/tests/test_token_baseline.py**: assert byte size of each `SKILL.md`, description length, and the audit/retro/continue "load sets" against a committed baseline; fails on growth, reports shrink.
- [x] **system-diagnostics/tests/fixtures/token_baseline.json**: record the current numbers (84 KB router/doc set; 28 KB audit load set).
- [x] **trigger eval**: locate or write a stdlib scorer for the four `evals/trigger_eval.json` files; record per-skill baseline recall/precision in `system-diagnostics/tests/fixtures/trigger_baseline.json`. If scoring needs a model call, mark the scorer `UNVERIFIED` offline and record the manual protocol instead.
- [x] **ARCHITECTURE.md**: patch only the two false claims above plus the suite-count table (full regeneration is M6).
- [x] **list of truly untested scripts**: derive by script-vs-test name scan; write the result into this plan's M4 section.

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`
**Exit criteria:** baselines committed; ci green; no skill file changed except ARCHITECTURE.md.

## Milestone 2: Docs-Only Token Cuts (low risk)

**Child Plan**: *Deferred to Next Turn / Milestone*

- [x] **frontier-architect/references/retrospective-recipe.md**: merge `retrospective-claude.md` + `retrospective-gemini.md` into one recipe with a short vendor section; repoint all links; delete the two files. (~5 KB)
- [x] **frontier-architect/references/cli-cheatsheet.md**: reduce to one line per command with the flag names and a `--help`/cli-reference pointer; move long prose (e.g. `advance`) into `system-diagnostics/references/cli-reference.md` or `plan-contracts.md`. (~8 KB)
- [x] **frontier-architect/references/audit-recipe.md**: load `connector-integration.md` and `observations.md` only when `--pull URL` is requested; state the condition in step 1. (~7 KB on offline audits)
- [x] **link integrity**: update every inbound link and the `SKILL.md` Modes line.

**Verifier**: ci --fast, plus `test_token_baseline` showing a shrink and no growth elsewhere.
**Exit criteria:** audit load set <= 21 KB; retro load set smaller; no broken links; eval `audit-mode-pressure` and `regress-audit-pressure` unchanged.

## Milestone 3: Structural Token Cuts (gated on trigger evals)

**Child Plan**: *Deferred to Next Turn / Milestone*

- [x] **system-diagnostics/references/claude-adapter.md**: the single shared adapter (tool map, path map, vendor flags); per-skill files shrink to a one-paragraph delta or are removed.
- [x] **system-diagnostics/scripts/skill_packager.py**: materialize the shared adapter into each packaged skill; add a test that a packaged standalone skill still resolves its adapter.
- [x] **system-diagnostics/SKILL.md**: 18 KB to <= 12 KB by moving command tables into `references/cli-reference.md`.
- [x] **refactor-monolith/SKILL.md**: 16.7 KB to <= 12 KB; description 976 to <= 700 chars.
- [x] **app-debugger/SKILL.md**: description 740 to <= 700 chars if recall holds.
- [x] **gate**: rerun the M1 trigger scorer after each description change; revert a trim that lowers recall.

**Verifier**: ci --fast, `test_adapter_gating`, `test_claude_paths`, `test_eval_cases`, trigger baseline check, and a `package-skill` dry run per skill.
**Exit criteria:** routers <= 12 KB; trigger recall >= baseline; packaged skills self-contained; Gemini vocabulary still mapped once.

## Milestone 4: Budget Splits (behavior-neutral refactors)

**Child Plan**: *Deferred to Next Turn / Milestone*

Targets (>= 340 lines, measured 2026-12-10): `campaign_manager.py` 470, `auxiliary_tool_bridge.py` 449, `plan_state.py` 350, `plan_digest.py` 349, `plan_scaffold.py` 349, `transcript_auditor.py` 349, `cdp_inspect.py` 348, `mini_ci_detect.py` 348, `defect_catalog.py` 347, `plan_engine.py` 347, `shadow_prober.py` 346, `plan_cli_helpers.py` 345, `mini_ci.py` 344, `surface_verifier.py` 344, `diagnose.py` 342, `observation_fields.py` 340.

- [x] **one file per slice**: split along existing seams; leave a 1-line delegate only where a public import path must survive; run the file's own tests before and after.
- [x] **refactor-monolith**: do the two >= 449 files first, using the skill's own contract-snapshot flow.
- [x] **missing tests**: add direct tests for the scripts M1 lists as untested.
  - [x] M1 scan (2026-12-10; no test file references the module name at all): `refactor-monolith/scripts/audit_models.py`; `system-diagnostics/scripts/`: `changelog_archive`, `connector_bridge_common`, `connector_templates_obs`, `observation_cli_remote`, `observation_fields`, `observation_queries`, `router_di_rules`, `runtime_runner`, `scaffold_templates`, `signature_drift_rules`, `surface_layout_checks`. (`connector_scaffolder` IS tested; the old ARCHITECTURE claim was stale. Several of these may be covered indirectly through imports by other names; confirm per file before writing tests.)
- [x] **guard**: add an audit check that fails when any script crosses 350 L without a recorded exception.

**Verifier**: ci --fast and `diagnose.py audit --path <changed files>` clean.
**Exit criteria:** no script >= 350 L; `diagnose.py` has headroom (>= 30 lines) for M5; test count not lower than the M1 baseline.

## Milestone 5: New Tooling: `audit-brief` and `brief --compact`

**Child Plan**: *Deferred to Next Turn / Milestone*

- [ ] **Contracts**: define the JSON schema for `audit-brief` output (sections: probes, observations by kind, surface/scan/audit summaries, plan portfolio, `UNAVAILABLE(reason)` tags) in `system-diagnostics/references/`.
- [ ] **system-diagnostics/scripts/audit_brief.py**: compose existing `brief`, `observations list --json`, `scan`, `audit`, `arch-map` and `plan-status`; no new data collection.
- [ ] **brief --compact**: <= 1.5 KB session-start digest (active plan, drift, dirty tree, open observations, last ci result).
- [ ] **Wiring**: register in `diagnose.py` via the subparser dispatch (<= 5 added lines); update `audit-recipe.md` so steps 1-3 and 5 become one call; keep the manual steps as fallback.
- [ ] **Tests**: unavailable-section tagging, offline mode, no-observation-catalog case, loopback-only `--pull` guard preserved, privacy (nothing leaves the machine).

**Verifier**: ci --fast and the new `test_audit_brief.py`.
**Exit criteria:** an audit run needs <= 3 tool calls before the interview; `UNAVAILABLE` sections never reported as pass; audit eval still passes.

## Milestone 6: Hygiene and Integration

**Child Plan**: *Deferred to Next Turn / Milestone*

- [ ] **ARCHITECTURE.md**: generate counts, file sizes and subcommand list from `arch-map`/`discover`; add a `ci` step that fails when the generated block is stale.
- [ ] **Archive**: move completed plans to `.TODO/archive/` (leave 1-line stubs only if `plan_engine` needs them); `discover` shows active plans only. Confirm with the user before moving files.
- [ ] **learning_proposal consumer**: `digest --backfill` folds the 13 `learning_proposal_*.md` files into `LEARN_QUEUE.md`, then archives them.
- [ ] **plan-doctor**: resolve the 3 drifted plans, the 1 stale ledger entry and the 6 unknown plans (`plan-doctor` dry run first, `--fix` only after review).
- [ ] **Handoff contract** (optional spike): `.frontier/handoff.json` keyed by observation id for app-debugger / frontier-architect / refactor-monolith chaining. Needs a SPIKE Spec first (assumption: agents chain without re-explaining; metric: tool calls per handoff).
- [ ] **regress-audit in ci / commit-hint**: wire its exit code (0/1/2) into the commit-hint gate.

**Verifier**: ci --fast and `plan_engine.py plan-status` shows no drift.
**Exit criteria:** ARCHITECTURE.md matches the tree on a fresh ci run; active plan count <= 5; no unconsumed learning proposals.

---

## Scenario Combinations Matrix

| Scenario | M2 | M3 | M4 | M5 | M6 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Claude Code, symlinked install | ci | adapter gating | tests | audit eval | arch check |
| Gemini/Antigravity (Windows paths) | link check | vocab map | path tests | `py.cmd` run | n/a |
| Standalone packaged skill | n/a | package-skill dry run | n/a | n/a | n/a |
| No `.diagnostics/` / offline | n/a | n/a | n/a | `UNAVAILABLE` tags | n/a |

## Open items to confirm during execution

1. M6 archive: move vs delete completed plans (default: move).
2. M6 handoff contract: ship or drop after its SPIKE verdict.
3. M3: whether `app-debugger` description trim is worth it if recall drops even slightly (default: no).

## Definition of Done

All six milestones advanced; the four suites + `validate_skills.py` green; token baseline shows a net reduction; trigger recall >= baseline; `changelog add` recorded; final `digest --backfill --write-scaffold`; Verified / Not verified split reported.
