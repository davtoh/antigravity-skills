# Sweep Findings Remediation Plan (CLI, Ledger & Doc Sync)

**Target Repo:** skills monorepo (`feature/tools-and-planning-4`)
**Status:** Proposed (awaiting approval before implementation)
**Scope:** Remediate the 7 remaining medium/low findings carried over from the `strengthening-5` regress-audit sweep on `feature/tools-and-planning-4`.

## Priority Assessment

Not all 7 findings carry equal risk. They split into three buckets:

1. **Real runtime / ledger bugs (3 — fix in Milestone 1):**
   - `system-diagnostics/scripts/static_auditor.py`: `--no-typecheck` is effectively a no-op because `default` is `False` (via `store_true`/`store_false`), so `do_all` evaluates `True` when no other stage flag is set and still runs `ruff`/`mypy`.
   - `system-diagnostics/scripts/brief.py`: `brief --compact --json` short-circuits on `--compact` and silently prints plain text instead of JSON.
   - `frontier-architect/scripts/plan_cli_helpers.py`: `export_after_command()` omits `plan-doctor --fix`/`--undo` and `reconcile --apply`, leaving `.TODO/ledger/` stale after state repairs.
2. **Broken workflow docs (2 — fix in Milestone 2):**
   - `frontier-architect/references/cli-cheatsheet.md`: broken section anchor `#python-interpreter-py` (heading renamed to `## Python interpreter and script paths`).
   - `frontier-architect/references/retrospective-recipe.md`: Step 2.7 regress-audit nudge filters `git diff ... -- skills/`, which returns empty in standalone root-level skills clones.
3. **Lower-severity doc & inventory drifts (2 — fix in Milestone 2):**
   - `system-diagnostics/SKILL.md`, `system-diagnostics/references/cli-reference.md`, `system-diagnostics/scripts/expose_cli.py`, `system-diagnostics/evals/evals.json`, `frontier-architect/references/audit-recipe.md`: unwired `pyright`/`dart analyze` mentions, inverted `--no-typecheck` wording, `brief --compact` grouped with `--json`, `expose` shell-rc wording vs `--add-path`, `audit-brief` double parenthetical, and stale 36-script tree.
   - `ARCHITECTURE.md`: stale hand-written sections (Sections 1, 3, 6, 8, 9) contradicting the generated `arch-block`.

> **Note:** Milestone 2 is *Deferred to Next Turn / Milestone* until Milestone 1 is executed and verified.

---

## Milestone 1: CLI & Ledger Runtime Fixes

- [ ] **system-diagnostics/scripts/static_auditor.py**: Fix `--no-typecheck` no-op bug by defaulting `typecheck` to `None` (`set_defaults(typecheck=None)`), computing `do_all = not (callable_smoke or smells or typecheck is True or only)` and `tc_on = (do_all and typecheck is not False) or typecheck is True or only in ("ruff", "mypy")`, and updating `--no-typecheck` help text to remove false `(default)`.
- [ ] **system-diagnostics/tests/test_static_auditor.py**: Add unit test verifying `diagnose.py audit --no-typecheck` skips `run_static_typecheckers` while default `diagnose.py audit` runs it.
- [ ] **system-diagnostics/scripts/brief.py**: When `--compact` is combined with `--json`, emit structured JSON (`{"compact": text}`) instead of silently ignoring `--json`.
- [ ] **system-diagnostics/tests/test_audit_brief.py**: Add unit test verifying `brief --compact --json` emits valid JSON containing the compact digest.
- [ ] **frontier-architect/scripts/plan_cli_helpers.py**: Extend `export_after_command()` to also call `plan_ledger_export.refresh_all(root)` after `plan-doctor --fix`/`--undo` and `reconcile --apply` so `.TODO/ledger/` does not drift.
- [ ] **frontier-architect/tests/test_plan_ledger_export.py**: Add unit test verifying `plan-doctor --fix` triggers portable ledger re-export.

Verifier: `python system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_static_auditor.py system-diagnostics/tests/test_audit_brief.py frontier-architect/tests/test_plan_ledger_export.py`

---

## Milestone 2: Doc, Cross-Reference & Architecture Sync *(Deferred to Next Turn / Milestone)*

- [ ] **frontier-architect/references/cli-cheatsheet.md**: Fix broken anchor `./claude-adapter.md#python-interpreter-py` -> `./claude-adapter.md#python-interpreter-and-script-paths` (L5).
- [ ] **frontier-architect/references/retrospective-recipe.md**: Update Step 2.7 regress-audit nudge (L30) so it matches both monorepo `skills/` paths and standalone root-level skill directories (`*/SKILL.md`, `*/scripts/`, `*/references/`).
- [ ] **frontier-architect/references/audit-recipe.md**: Clean up Step 1 (L11) double parenthetical around `audit-brief`, add `[--skip-audit]`, and scope `diagnose.py brief --run-probes` clearly as the manual fallback.
- [ ] **system-diagnostics/SKILL.md**: Remove unwired `pyright` from the `audit` row (L30) while keeping `SKILL.md` within `test_token_baseline.py` byte/line caps.
- [ ] **system-diagnostics/references/cli-reference.md**: Split `brief --compact` onto its own synopsis line (L228), fix `--no-typecheck` default wording (L92), remove unwired `pyright`/`dart analyze` (L325), align `expose` shell-rc wording (L334) to clarify `"never edits repo files or shell rc files by default (only --add-path updates PATH/shell profile)"`, and replace the stale 36-script tree (L250-L286) with a concise layer summary pointing to `ARCHITECTURE.md`'s generated `arch-block` (preserving existing section headings for `test_observation_docs.py`).
- [ ] **system-diagnostics/scripts/expose_cli.py**: Clarify module docstring (L4) to note shell rc files are untouched unless `--add-path` is explicitly passed.
- [ ] **system-diagnostics/evals/evals.json**: Align eval #32 wording with the clarified `expose` default-safety contract if needed, keeping `system-diagnostics/tests/test_skill_evals.py` L127 in sync.
- [ ] **ARCHITECTURE.md**: Refresh stale hand-written counts/sizes in Sections 1 (L28-L31), 3 (L53, L56-L63), 6 (L104), 8 (L138), and 9 (L141) to remove contradictions with the generated `arch-block`, then verify with `arch_block.py --check`.
- [ ] **CHANGELOG.md**: Record milestone completion via `'python "system-diagnostics/scripts/diagnose.py" changelog add'`.

Verifier: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

---

## Scenario Combinations Matrix

| Scenario / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- |
| `diagnose.py audit --path <target>` (default) | Runs `ruff`/`mypy` + smells + callable smoke + modularity budgets | `test_static_auditor.py` |
| `diagnose.py audit --path <target> --no-typecheck` | Skips `run_static_typecheckers`; still runs smells, callable smoke, and budgets | `test_static_auditor.py` |
| `diagnose.py brief --compact` | Prints plain-text compact digest under byte cap | `test_audit_brief.py` |
| `diagnose.py brief --compact --json` | Prints valid JSON `{"compact": "<digest>"}` | `test_audit_brief.py` |
| `plan_engine.py plan-doctor --fix` / `reconcile --apply` | Triggers `plan_ledger_export.refresh_all(root)` so `.TODO/ledger/` stays in sync | `test_plan_ledger_export.py` |
| `retrospective-recipe.md` Step 2.7 in monorepo (`skills/...`) vs standalone root clone (`*/SKILL.md`, etc.) | Matches changed skill files in both layouts and emits the `regress-audit` nudge | Manual check / `diagnose.py ci --root . --fast` |
| `expose` default vs `expose --add-path` docs & eval #32 | Accurately states shell rc files are untouched unless `--add-path` is passed | `test_skill_evals.py` |
| `cli-reference.md` headings & `SKILL.md` size cap | Preserves exact headings expected by `test_observation_docs.py` and stays within `test_token_baseline.py` caps | `diagnose.py ci --root . --fast` |
| `ARCHITECTURE.md` generated block & hand-written sections | No contradictions with generated `arch-block`; `arch_block.py --check` exits `0` | `python system-diagnostics/scripts/arch_block.py --check` |
