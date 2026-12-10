# Regress-Audit Backlog (ca60b88b vs 9fc022c2)

- **Audited Refs:** `ca60b88b` (`HEAD`) vs `9fc022c2` (`merge-base:main`) on `feature/skill-normalizations-strengthening-4`
- **Profile:** `skills`
- **Verdicts:** `system-diagnostics`: Improved · `frontier-architect`: Neutral · `app-debugger`: Neutral · `refactor-monolith`: Neutral

### Medium Findings

- [x] **frontier-architect/evals/evals.json**: Add eval coverage referencing the new `plan_engine.py retro-history corrective` CLI subcommand (fixes `RA-UNCOVERED-MODE-71ad25`).
- [x] **frontier-architect/tests/test_retro_history.py**: Split or trim `test_aliases_m1_stop_gate_and_retro_issues_lifecycle()` from 46 lines to <= 40 lines to satisfy the hard function budget (fixes `RA-NEW-LONG-FUNCTION-37c260`).
- [x] **system-diagnostics/tests/test_defect_catalog.py**: Split or trim file from 352 lines to <= 350 lines to stay within the soft file budget (fixes `RA-CROSSED-350-5072ee`).
- [x] **app-debugger/SKILL.md**: Replace nonexistent `scaffold-connector --with-observations` with `traces --scaffold <fastapi|flask|generic> --dest <dir> --with-observations` at `app-debugger/SKILL.md:47` and `app-debugger/references/environment-and-reporting.md:17` (fixes `SWEEP-CLI-01`).

### Low Findings

- [x] **frontier-architect/references/cli-cheatsheet.md**: Document `retro-history issues|corrective|close` and `--metrics` in `cli-cheatsheet.md`, and align `retrospective-claude.md` and `retrospective-gemini.md` with `retrospective-recipe.md` and `.frontier/retro_issues.json` (fixes `SWEEP-DOC-02`).
- [x] **app-debugger/references/environment-and-reporting.md**: Add `--baseline-commit <sha>` to the Step 4.3 `debug-retro` closeout template on line 54 to match line 16 and `app-debugger/SKILL.md:86` (fixes `SWEEP-DOC-03`).

## Milestone 1: Work through the backlog

- [x] **.TODO/regress_audit_strengthening4_backlog.md**: Land every backlog item above and record evidence.

Verifier: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`
