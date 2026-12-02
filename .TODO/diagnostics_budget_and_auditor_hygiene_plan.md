# Implementation Plan: Diagnostics Budget & Auditor Hygiene (P3 Follow-Up)

> **Scope**: Reconcile `static_auditor.py` physical-line counting with `arch_mapper.py`, bring all `system-diagnostics/scripts/` modules below the 350-line soft ceiling, and harden `transcript_auditor.py` / `transcript_claude.py` / `observation_cli.py` edge cases identified in the Dec 01 retrospective (`learning_proposal_retro_dec01_v2.md`).
> **Verification Command**: `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`

---

## Scenario Combinations Matrix

| Area | Edge Case / Combination | Expected Behavior |
|---|---|---|
| `static_auditor.py` line budget | File with >= 350 physical lines but < 350 non-blank/non-comment lines | Flagged consistently with `arch_mapper.py` & `security_and_standards.md` |
| Over-350L script splits | `observation_store.py` (360 L) and `surface_scanners.py` (359 L) | Both <= 345 L while preserving all public imports/exports and `refactor-monolith` shims |
| `transcript_auditor.py` parallel edits | `write_file` + `edit_file` on same Windows path with mixed case/slashes | Normalized path match triggers `parallel_same_file_edits` accurately |
| `transcript_auditor.py` subagent schedule | `schedule` while non-`research` subagent is pending | Tracked uniformly across subagent `TypeName`s; script stays < 350 L |
| `transcript_claude.py` foreground reply | Foreground `invoke_subagent` output containing `"background"` in first 300 chars | Does NOT falsely set `bg_launch` |
| `observation_cli.py` batch missing ID | `obs show` vs `obs resolve` with one missing ID in a multi-ID batch | Consistent error reporting / exit behavior across batch subcommands |

---

## Milestone 1: Modularity Budget Parity & Script Splits *(Active)*

- [x] **system-diagnostics/scripts/static_auditor.py**: Align line-budget counting (`audit_modularity_budgets`) with physical lines (`arch_mapper.py`) and update affected unit tests.
- [x] **system-diagnostics/scripts/observation_store.py**: Extract helper logic into a focused sibling module (`observation_queries.py` or `observation_fields.py`) so `observation_store.py` stays `< 350` lines with zero API break.
- [x] **system-diagnostics/scripts/surface_scanners.py**: Trim/extract helper routines so `surface_scanners.py` stays `< 350` lines and `refactor-monolith/scripts/surface_scanners.py` SSOT shim tests remain green.
- [x] **system-diagnostics/scripts/mini_ci.py**: Remove unused `discover_skill_test_dirs` import (`line 22`) and add regression assertions in `system-diagnostics/tests/`.

---

## Milestone 2: Transcript Auditor & Observation CLI Hardening *(Deferred to Next Turn / Milestone)*

- [ ] **system-diagnostics/scripts/transcript_auditor.py**: Include `write_file` + normalized Windows paths in `parallel_same_file_edits`, and track all subagent types in `schedule_while_subagent` (staying `< 350` lines).
- [ ] **system-diagnostics/scripts/transcript_claude.py**: Remove `"background" in text[:300]` substring heuristic (`line 114`) so foreground subagents mentioning `"background"` do not trigger false `bg_launch` flags.
- [ ] **system-diagnostics/scripts/observation_cli.py**: Make multi-ID batch error handling consistent between `_show` and `_transition`.
- [ ] **system-diagnostics/tests/**: Add unit tests covering parallel `write_file`+`edit_file` Windows path normalization, non-`research` subagent schedule flags, Claude foreground `"background"` text, and batch `obs show` missing IDs.
