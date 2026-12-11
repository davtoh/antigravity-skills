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

- [ ] **.TODO/archive/**: completed plans moved; `plan_status.py` resolves archived ledger paths; test covers the fallback.
- [ ] **frontier-architect/scripts/plan_doctor.py**: resolve header drift (done), classify the 6 unknown plans, drop or restore the stale `debug_observation_connector_adoption_plan` ledger entry.
- [ ] **frontier-architect/scripts/plan_digest.py**: `digest --backfill` folds `learning_proposal_*.md` into `.frontier/LEARN_QUEUE.md` idempotently, then archives them; split a helper module first if the file nears 350 L.
- [ ] **ARCHITECTURE.md**: generated block (counts, file sizes, subcommand list) plus a `ci` step that fails when stale.
- [ ] **system-diagnostics/scripts/commit_hint.py**: wire `regress-audit` exit code (0/1/2) into the commit-hint gate.
- [ ] **.frontier/handoff.json**: SPIKE Spec + verdict only; ship or drop per verdict.

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Ledger path points at moved plan | resolves via archive fallback, state `completed` |
| Learning proposals folded twice | second run adds nothing |
| ARCHITECTURE block hand-edited | ci fails naming the stale block |
| regress-audit unavailable | commit-hint unchanged, tagged `UNAVAILABLE` |
| Handoff spike fails | task closed as dropped, no code shipped |
