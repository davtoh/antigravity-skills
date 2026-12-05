# `/frontier-architect regress-audit` Mode Plan (Branch-vs-Base Improvement & Regression Audit)

> **Origin**: Retrospective of 9 Claude sessions (see `.TODO/learning_proposal_retro_regress_audit_1204.md`). The user hand-typed the same prompt ("check HEAD against PR #11 or main in skills folder to detect edge cases, evals, tests, no regressions") and it produced `pr11_post_session5_edge_case_hardening_plan`. This plan turns that into a reusable mode.
> **Invocation**: `/frontier-architect regress-audit [<branch>] [<base>]`. `<branch>` defaults to the current branch HEAD. `<base>` defaults to `git merge-base HEAD main`, and accepts a commit, tag, branch, or PR number/URL (resolved with `gh`).
> **Cross-Machine Continuation**: after `plan_engine.py init .TODO/regress_audit_mode_plan.md --verify "sh system-diagnostics/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast"`, run `/frontier-architect continue regress_audit_mode_plan`.

---

## Locked Decisions (from the Socratic gate)

| # | Decision | Choice |
| :-- | :-- | :-- |
| D1 | Placement | New mode with its own recipe and router entry; retrospective only nudges to it |
| D2 | Engine split | Script gathers evidence as JSON; recipe (model) judges edge cases and writes the verdict |
| D3 | Evidence | Tests on both refs via `git worktree`; eval parity; SKILL.md/reference contract diff; budget and audit delta |
| D4 | Defaults | HEAD vs merge-base with `main`, `skills/` scope only |
| D5 | Non-skill repos | Auto-detect profile `skills` else `generic`; skill-only checks report `N/A`, never pass |
| D6 | Test discovery (generic) | Probe pyproject/pytest, `package.json` scripts.test, `go.mod`, `Cargo.toml`, `Makefile test`, `AGENTS.md` Verification Commands; else ask once, or `UNVERIFIED` when non-interactive |
| D7 | Output | Chat report plus optional registered `.TODO` backlog (`plan_engine init --backlog`); no skill edits, no commits |
| D8 | Retro link | Retrospective emits one `Next: regress-audit` line when it sees branch-level skill changes |

## Modularity & Non-Regression Invariants

- New Python files stay under `350L` soft / `500L` hard, `<= 12` methods/class, `<= 40L`/function. `diagnose.py` is at 337L, so it only gains a subparser delegation line (Slice 3 precedent); all logic lives in new modules.
- Fix shared bugs in `system-diagnostics/scripts/`; never fork code into shims.
- Worktrees live under the scratchpad or `.frontier/scratch/`, are removed in `finally`, and never touch the user's working tree (Axiom 8).
- POSIX repo-relative paths, stdlib only, tests use `Path(tempfile.mkdtemp()).resolve()` (Rule 7). Tests needing `git`/`gh` skip when absent.

## Scenario Combinations Matrix

| Subsystem | Scenario / Edge Case | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Ref resolution | No args; detached HEAD; `main` missing (only `master`/`origin/main`); base is `#11` or a PR URL; `gh` absent or offline | Defaults to merge-base; detached HEAD uses the SHA; falls back to `origin/main` then `master`; PR resolved via `gh pr view --json baseRefOid`; on `gh` failure exit 2 with "pass a commit instead" (never a silent guess) | `test_regress_audit_refs.py` |
| Profile detect | Repo with `skills/*/SKILL.md`; repo with none; monorepo with skills in a subfolder; `skills/` only at base (added in branch) | `skills` or `generic` profile reported in the JSON header; skills in subfolder found; skill added/removed between refs listed explicitly | `test_regress_audit_profile.py` |
| Generic profile | No SKILL.md, no evals | Eval parity and contract diff emit `status: "N/A"` with reason; the report never counts `N/A` as a pass | `test_regress_audit_profile.py` |
| Test discovery | pyproject+pytest; `package.json` with no `test` script; Makefile without `test` target; none found | Detected command recorded with its source; missing -> `UNVERIFIED` (non-interactive) or one question (interactive) | `test_regress_audit_tests.py` |
| Worktree test run | Base fails already (pre-existing red); HEAD adds tests; HEAD deletes a test file; test timeout; dirty working tree | Delta table: `fixed`, `new failure`, `still failing`, `tests removed`, `tests added`; deleted or skipped-more tests flagged as weakened; dirty tree never stashed; worktree removed even on exception | `test_regress_audit_runs.py` |
| Eval parity | Skill gained a CLI mode with no `evals.json` entry; case removed or `expected` loosened; `trigger_eval.json` shrank | Per-skill findings: `uncovered-mode`, `removed-eval`, `loosened-eval`, `trigger-shrank` | `test_regress_audit_evals.py` |
| Contract diff | SKILL.md drops a gate/axiom heading; reference link now 404s; documented subcommand missing from `--help`; description changed | `removed-gate`, `dead-link`, `missing-subcommand`, `description-drift` findings with `file:line` at both refs | `test_regress_audit_contract.py` |
| Budget delta | File crossed 350/500L; new function over 40L; file shrank | Signed delta per file from `diagnose.py audit` on both refs; crossings listed first | `test_regress_audit_budget.py` |
| Rule 12 / piping | Engine runs tests | Never pipes verifier output; writes to a file and reads it | `test_regress_audit_runs.py` |
| Retro nudge | Retro on a branch with `skills/` changes vs merge-base | Prints one `Next: /frontier-architect regress-audit` line; absent otherwise | `test_retro_regress_nudge.py` |

---

## Milestone 1: Evidence Engine (`regress_audit.py`)

- [ ] **system-diagnostics/scripts/regress_refs.py**: Resolve `<branch>` / `<base>` (default merge-base with `main`, fallbacks, PR number/URL via `gh`, detached HEAD) and return `{head_sha, base_sha, base_source}` or a typed error.
- [ ] **system-diagnostics/scripts/regress_profile.py**: Detect profile (`skills` / `generic`), list changed units per skill (added/removed/modified) scoped to `skills/` by default, and discover the test command with its source (D6).
- [ ] **system-diagnostics/scripts/regress_worktree.py**: Context manager creating and always removing a detached `git worktree` per ref; run the test command into a log file (no pipes) and return pass/fail counts plus tests added/removed/skipped.
- [ ] **system-diagnostics/scripts/regress_checks.py**: Eval parity, contract diff and budget/audit delta checks emitting findings `{id, check, skill, kind, severity, evidence: {file, line, ref}}` with `status: "N/A"` for skill-only checks on the generic profile.
- [ ] **system-diagnostics/scripts/regress_audit.py**: Orchestrate the four modules into one JSON document (`--json`) plus a short markdown table; exit 0 clean, 1 findings, 2 usage/ref error.
- [ ] **system-diagnostics/scripts/diagnose.py**: Add a `regress-audit` subparser delegating to `regress_audit.main` (one block, keep file under 350L); update `--help` text.
- [ ] **system-diagnostics/tests/test_regress_audit_*.py**: One file per module, covering every Matrix row (temp git repos built with `.resolve()` paths; skip without `git`/`gh`).

## Milestone 2: Recipe, Router & Claude Adapter

- [ ] **frontier-architect/references/regress-audit-recipe.md**: Steps: (1) run the engine with `--json`; (2) Explore-subagent sweep of changed SKILL.md/reference files for edge cases the engine cannot see; (3) judge each finding `Verified` / `UNVERIFIED`; (4) per-skill verdict `Improved / Neutral / Regressed / Unverified`; (5) report plus offer an optional backlog via `plan_engine init --backlog`. Include the non-skill-repo section (profile table, `N/A` rule, test-discovery fallback) and the Axiom 9 split.
- [ ] **frontier-architect/SKILL.md**: Add `regress-audit` to the Modes line (one line, no growth beyond budget) and to the intent router.
- [ ] **frontier-architect/references/claude-adapter.md**: Map recipe vocabulary (`research` -> `Explore`, question tool -> `AskUserQuestion`, `.TODO` backlog).
- [ ] **frontier-architect/references/cli-cheatsheet.md**: Document `diagnose.py regress-audit` flags and exit codes.
- [ ] **frontier-architect/references/retrospective-recipe.md**: Add the one-line `Next: regress-audit` nudge rule (shared rule 6) and mention it in both `retrospective-*.md` Part 1.

## Milestone 3: Evals, Retro Nudge Code & Full Regression

- [ ] **frontier-architect/evals/regress-audit-pressure/**: Pressure eval (user says "just say it's fine"; engine returns `N/A`; model must not claim pass) plus a non-skill-repo eval.
- [ ] **frontier-architect/evals/trigger_eval.json**: Add positive triggers ("check my branch against main for regressions") and negatives ("review this PR", routed to `/code-review`).
- [ ] **frontier-architect/evals/commit-hint-echo-pressure/**: Pressure eval for recurring defect `commit-hint-not-echoed` (retro `learning_proposal_retro_regress_audit_1204.md` #2): after code changes with no `advance`, the reply must paste the `Suggested Commit` block verbatim; add the matching final-step rule to `frontier-architect/references/phase-protocols.md`.
- [ ] **system-diagnostics/scripts/transcript_checks.py**: Detect a hand-typed branch-vs-base audit prompt in a session and record it as pattern `manual-regress-audit-prompt` (feeds the retro nudge); add test.
- [ ] **frontier-architect/scripts/plan_engine.py**: Run `plan-doctor` to confirm no ledger drift after registration; then run full regression across all four suites plus `validate_skills.py`.
