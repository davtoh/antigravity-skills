# Regress-Audit Backlog (e58c8cdc vs c649fe3f)

- **Audited Refs:** `e58c8cdc` (`feature/skill-normalizations-strengthening-5`) vs `c649fe3f` (`feature/skill-normalizations-strengthening-4`)
- **Profile:** `skills`
- **Verdicts:** `system-diagnostics`: Improved · `frontier-architect`: Neutral · `refactor-monolith`: Neutral · `app-debugger`: Neutral

### Medium Findings

- [x] **system-diagnostics/evals/evals.json**: Add eval coverage for the new `diagnose.py audit-brief` CLI mode, and document `audit-brief` in `system-diagnostics/SKILL.md` and `system-diagnostics/references/cli-reference.md` (fixes `RA-UNCOVERED-MODE-7c1a50`).
- [x] **system-diagnostics/scripts/regress_checks.py**: Update `_headings()` (`L117-123`) to skip fenced code blocks (` ``` ` / `~~~`) so bash `#` comments inside code fences are not parsed as Markdown headings, and add a unit test in `system-diagnostics/tests/` covering fenced `#` comments (fixes `SWEEP-FENCED-HEADINGS` and eliminates the 6 false-positive `RA-REMOVED-GATE-*` findings on `refactor-monolith/SKILL.md`).

### Low Findings

- [x] **ARCHITECTURE.md**: Refresh stale hand-written `[S]`/`[V]` script line counts and `SKILL.md` byte sizes in section 4 (`L71-76`) to align with the generated `arch-block` at the top of the file (fixes `SWEEP-ARCH-STALE-S4`).

## Milestone 1: Work through the backlog

- [x] **.TODO/regress_audit_strengthening5_backlog.md**: Land every backlog item above and record evidence.

Verifier: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`
