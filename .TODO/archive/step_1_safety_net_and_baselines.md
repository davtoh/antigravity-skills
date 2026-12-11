# Step 1: Safety Net and Baselines (no behavior change)

> Parent: `skills_efficiency_and_integration_master_roadmap` Milestone 1. Only this slice is active.
> Note: the "target repo warning" about `evals/trigger_eval.json` is a false positive; the files live at `<skill>/evals/trigger_eval.json` (4 exist, 18/33/24/32 cases, schema `{query, should_trigger}`).

## Architectural Pre-Flight

- **Invariants:** no skill file changes except `ARCHITECTURE.md`; only new tests and fixtures; stdlib only; files <= 350 L, functions <= 40 L; paths via `pathlib`, UTF-8 LF.
- **Baseline today:** SKILL.md bytes: app-debugger 12692, frontier-architect 11974, refactor-monolith 16744, system-diagnostics 17956 (total 59366).
- **Edge cases:** CRLF vs LF byte counts (read bytes, normalize `\r\n`); missing frontmatter description; load sets must tolerate a missing reference file by failing with a clear message; shrink is reported, not failed.
- **Trigger scorer:** trigger activation is model-judged, so an offline stdlib scorer can only check eval-file integrity (schema, balance of should/should-not, duplicate queries) and record case counts. Recall/precision itself is `UNVERIFIED` offline; record the manual protocol in `trigger_baseline.json`.
- **Verifier:** `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 1: Baselines, integrity checks and doc patches

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [x] **system-diagnostics/tests/fixtures/token_baseline.json**: record per-skill SKILL.md bytes, description length, and the audit / retro / continue load sets (file lists plus total bytes).
- [x] **system-diagnostics/tests/test_token_baseline.py**: fail on growth beyond baseline, print shrink; skip-free, stdlib only.
- [x] **system-diagnostics/tests/fixtures/trigger_baseline.json** + scorer in `test_token_baseline.py` (or `test_trigger_eval_integrity.py` if >350 L): per-skill case counts, positive/negative split; recall/precision marked `UNVERIFIED` with manual protocol.
- [x] **ARCHITECTURE.md**: patch the false "no `trigger_eval.json`" claim for app-debugger, the stale untested-script claim, and the suite-count table with measured counts.
- [x] **master plan M4 section**: write the script-vs-test name scan result of truly untested scripts.

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Unchanged tree | baseline test passes |
| SKILL.md grows 1 byte | test fails naming the file |
| SKILL.md shrinks | passes, prints shrink note |
| Eval file has duplicate query | integrity check fails |
| Reference in a load set missing | clear failure message |
