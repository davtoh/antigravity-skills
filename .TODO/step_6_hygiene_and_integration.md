# Step 6: Hygiene and Integration

> Parent: `skills_efficiency_and_integration_master_roadmap` Milestone 6. Slices run one per turn.

## Architectural Pre-Flight

- **Invariants:** no behavior change to existing CLIs; archived plans resolve as `completed` in `plan-status`; `discover` lists only non-archived plans (non-recursive glob); files <= 350 L (`plan_digest.py`, `plan_status.py` budgets checked before growing); stdlib only; POSIX paths, UTF-8 LF.
- **Already done in turn 1:** `plan-doctor --fix header-sync` (3 headers, undo id `20261211-094012-087000`); 35 completed plans moved with `git mv` to `.TODO/archive/`; `plan_status.collect_rows` falls back to `<dir>/archive/<name>` for ledger paths.
- **Edge cases:** `learning_proposal*.md` are skipped by `discover_plans` and must be folded idempotently (re-run adds nothing); the generated ARCHITECTURE block must be deterministic (sorted, no timestamps) or the staleness check flaps; regress-audit exit 0/1/2 must map to pass/warn/fail without changing existing `commit-hint` output when regress-audit is unavailable.
- **Handoff spike:** optional, needs a SPIKE Spec (assumption: agents chain without re-explaining; metric: tool calls per handoff; pass: <= 1 re-explanation call; decision rule: ship only if pass) before any code; register with `plan_engine.py spike init`.
- **Verifier:** `python system-diagnostics/scripts/diagnose.py ci --root . --fast` and `plan_engine.py plan-status` shows no drift.

## Milestone 6: Hygiene and Integration

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [x] **.TODO/archive/**: completed plans moved; `plan_status.py` resolves archived ledger paths; test covers the fallback.
- [x] **frontier-architect/scripts/plan_doctor.py**: resolve header drift (done), classify the 6 unknown plans, drop or restore the stale `debug_observation_connector_adoption_plan` ledger entry.
- [x] **frontier-architect/scripts/plan_digest.py**: `digest --backfill` folds `learning_proposal_*.md` into `.frontier/LEARN_QUEUE.md` idempotently, then archives them; split a helper module first if the file nears 350 L.
- [x] **ARCHITECTURE.md**: generated block (counts, file sizes, subcommand list) plus a `ci` step that fails when stale.
- [x] **system-diagnostics/scripts/commit_hint.py**: wire `regress-audit` exit code (0/1/2) into the commit-hint gate.
- [x] **.frontier/handoff.json**: SPIKE Spec + verdict only; ship or drop per verdict.

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Ledger path points at moved plan | resolves via archive fallback, state `completed` |
| Learning proposals folded twice | second run adds nothing |
| ARCHITECTURE block hand-edited | ci fails naming the stale block |
| regress-audit unavailable | commit-hint unchanged, tagged `UNAVAILABLE` |
| Handoff spike fails | task closed as dropped, no code shipped |

## Outcome (durable record, committed so other machines can reconstruct)

- **Status:** Milestone 6 completed; master `skills_efficiency_and_integration_master_roadmap` 100% complete.
- **Verification:** `diagnose.py ci --root . --fast` exit 0; `plan_engine verify` ran 828 tests, OK.
- **Task 1:** archive fallback already existed (`plan_status.py:115`, test `test_plan_status.py:120`); no change.
- **Task 2:** 6 unknown plans classified COMPLETED via `> **Status:** COMPLETED` headers (deliverables exist in repo); stale `debug_observation_connector_adoption_plan` ledger dropped (plan file gone). `plan-doctor --fix` applied 8 changes.
- **Task 3:** `plan_learn_fold.py`; 13 `learning_proposal*.md` folded into the local ledger `.frontier/learn_folded.md` and archived to `.TODO/archive/`. Titles and decisions are in the archived files.
- **Task 4:** `system-diagnostics/scripts/arch_block.py` (`--write` / `--check`), generated block in `ARCHITECTURE.md`, `ci` step fails when stale.
- **Task 5:** `commit_hint_gate.py` tags commit-hint CLEAN / FINDINGS / UNAVAILABLE from `regress-audit --no-tests`; message unchanged; `--no-regress` skips.
- **Task 6 SPIKE `handoff_contract` (closed, result: inconclusive, dropped):**
  - Assumption: agents chain app-debugger -> frontier-architect -> refactor-monolith without re-explaining if given `.frontier/handoff.json` keyed by observation id.
  - Metric: tool calls spent re-discovering context per handoff; pass if <= 2 and >= 50% fewer than baseline.
  - Measured: not measured; no baseline of chained sessions exists. Decision rule: inconclusive means drop (observations + `brief` already carry the chain). No code shipped.
- **Retrospective M6:** grade B, TRI 4/4/4/4 (self-estimated), retries 2.
  - Went well: reused plan_doctor/status signals instead of hand-editing ledgers; ARCHITECTURE block reads the real argparse tree; SPIKE closed rather than shipping unmeasured code.
  - Tool gap: the `ci` arch-block gate fails on any script change until `arch_block.py --write` is rerun.
  - `/learn` candidate: in zsh a variable holding a multi-word command does not word-split; use a function.
