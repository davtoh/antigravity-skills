# PR #11 Regress-Audit Backlog (9fc022c vs d278abb)

- **Audited Refs:** `9fc022c` (`HEAD`) vs `d278abb` (`HEAD~1`) on `feature/skill-normalizations-strengthening-4`
- **Profile:** `skills`
- **Verdicts:** `system-diagnostics`: Regressed · `frontier-architect`: Improved · `app-debugger`: Neutral · `refactor-monolith`: Neutral

### High / Error & Engine Fixes

- [x] **system-diagnostics/scripts/runs_cli.py**: Register `--root` and `--json` on `list`/`status`/`tail` subparsers (or a shared parent parser) so `diagnose.py runs list --root <repo>` parses cleanly (fixes `DOC-01` exit 2).
- [x] **system-diagnostics/scripts/diagnose.py**: Trim `main()` from 41 lines to <= 40 lines to satisfy the hard function budget (fixes `RA-NEW-LONG-FUNCTION-b6697f`).
- [x] **system-diagnostics/evals/evals.json**: Add eval coverage referencing the new `regress-audit` CLI mode (fixes `RA-UNCOVERED-MODE-ec6b9e`).
- [x] **system-diagnostics/scripts/regress_worktree.py**: Detect test relocations/splits across files so moved tests do not trigger false-positive `weakened-tests` findings (`RA-WEAKENED-TESTS-8e1b3f`), and sum `unittest` suite counts across multi-suite `ci` runs in `parse_counts` instead of keeping only the last suite.

### Doc-to-Script Parity & Broken Reference Fixes

- [x] **frontier-architect/references/phase-protocols.md**: Fix broken relative links `./references/*.md` on lines 15, 21, 22, and 45 to `./<file>.md` (`DOC-04`).
- [x] **system-diagnostics/references/run-state-and-guards.md**: Align prose with actual behavior for `audit --only` output stream (`stdout` vs `stderr`, `DOC-02`) and `DIAGNOSE_QUIET=1` summary/timeout status semantics (or update `diagnose.py`/`run_state.py` to match, `DOC-03`).
- [x] **frontier-architect/references/claude-adapter.md**: Include `.TODO/<slug>.md` in the `plan_engine.py init --backlog` example on line 25 (`DOC-05`).
- [x] **frontier-architect/references/cli-cheatsheet.md**: Document `--add-path` on `expose --install` and qualify the "never edits shell rc files" claim (`DOC-06`).
- [x] **frontier-architect/references/regress-audit-recipe.md**: Align severity names (`high`/`medium`/`low`/`info` vs `error`) and exit-0-on-info-only behavior with `regress_audit.py` (`DOC-07`).
- [x] **frontier-architect/references/retrospective-recipe.md**: Add required `--date`, `--scope`, and `--cids` flags to the `plan_engine.py retro-history record` example across `retrospective-recipe.md`, `retrospective-claude.md`, `retrospective-gemini.md`, and add `retro-history` to `cli-cheatsheet.md` (`DOC-08`).

### Minor Edge-Case Polish

- [x] **frontier-architect/SKILL.md**: Clarify bare `status` vs `plan-status` (`plans`/`portfolio`) wording on line 36 (`DOC-09`).
- [x] **system-diagnostics/references/observation_contract.schema.json**: Allow `["object", "null"]` for `record.properties.rect` and `record.properties.window` to match `observation_store.py`/`observation_fields.py` (`DOC-10`).
- [x] **frontier-architect/scripts/spike_engine.py**: Call `plan_state.get_frontier_dir(root)` on `spike init` so `.frontier/.gitignore` is created even if no prior `plan_engine` command ran (`DOC-11`).

## Milestone 1: Work through the backlog

- [x] **.TODO/pr11_regress_audit_backlog.md**: Land every backlog item above and record evidence.

Verifier: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`
