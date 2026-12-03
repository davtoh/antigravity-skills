# Implementation Plan: Formalized SPIKE Lifecycle & Portfolio Tracking

> **Status:** Active
> **Source:** Retrospective `learning_proposal_retro_dec02_v4.md` + user decision `A6` (formalize SPIKEs similarly to `.TODO/` plans so investigations are tracked, executed, and promoted or closed instead of left orphaned).
> **Scope:** `frontier-architect/` and `system-diagnostics/` inside `skills/`.

## Scenario Combinations Matrix

| Scenario | Preconditions | Expected Behavior | Verifier |
|---|---|---|---|
| `plan_engine.py spike init <slug> --sra "..."` | Clean or active workspace | Creates `.frontier/spikes/<slug>/state.json` and `SPIKE_SPEC.md` (`status: active`) without touching `.TODO/` plans | `frontier-architect/tests/test_spike_engine.py` |
| `plan_engine.py spike verdict <slug> --result pass\|fail\|inconclusive` | Existing active SPIKE | Writes `SPIKE_VERDICT.md`, updates `state.json` (`status: closed`), appends outcome metrics | `frontier-architect/tests/test_spike_engine.py` |
| `plan_engine.py spike promote <slug>` | SPIKE with `verdict: pass` | Scaffolds `.TODO/<slug>_plan.md` pre-linked to SPIKE evidence, marks SPIKE `promoted`, blocks on `verdict: fail` unless `--force` | `frontier-architect/tests/test_spike_engine.py` |
| `plan_engine.py plan-status` & `diagnose.py brief` | Workspace has active/stale SPIKEs | Surfaces `SPIKES: active/closed/promoted` counts and warns on open SPIKEs past timebox/staleness threshold | `frontier-architect/tests/test_plan_status.py` |
| `plan_engine.py spike status [--json]` | Mixed SPIKE states | Deterministic read-only summary + JSON output (exit 0) | `frontier-architect/tests/test_spike_engine.py` |

## Milestone 1: Core `spike_engine.py` & `.frontier/spikes/` Ledger *(Active)*
- [x] **frontier-architect/scripts/spike_engine.py**: Implement zero-dependency SPIKE lifecycle manager (`init`, `list`, `status`, `verdict`) backed by `.frontier/spikes/<slug>/state.json`, `SPIKE_SPEC.md` (6-line `spike-protocol.md` §5 template), and `SPIKE_VERDICT.md` (`<= 300` lines, pure stdlib, UTF-8 LF).
- [x] **frontier-architect/scripts/plan_engine.py**: Register `spike` subparser (`register_spike_parser`, `cmd_spike`) while keeping `plan_engine.py` `<= 350` lines (delegate helpers cleanly).
- [x] **frontier-architect/tests/test_spike_engine.py**: Add unit tests (isolated `TemporaryDirectory().resolve()`) covering `init`, `list`, `status --json`, `verdict` (`pass`/`fail`/`inconclusive`), idempotent duplicate slug rejection, and stale detection.

**Verifier (Milestone 1):** `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"` and `sh system-diagnostics/scripts/py.sh system-diagnostics/scripts/diagnose.py audit --path frontier-architect/scripts/spike_engine.py frontier-architect/scripts/plan_engine.py --max-lines 350 --max-fn-lines 40`

## Milestone 2: Plan Promotion & Portfolio Visibility *(Deferred to Next Turn / Milestone)*
- [ ] **frontier-architect/scripts/spike_engine.py**: Add `spike promote <slug>` to scaffold a starter `.TODO/<slug>_plan.md` from a `pass` SPIKE (recording `promoted_plan` in `state.json` and warning/blocking if verdict is `fail` without `--force`).
- [ ] **frontier-architect/scripts/plan_status.py & system-diagnostics/scripts/brief_sections.py**: Surface active/stale SPIKEs in `plan_engine.py plan-status` and `diagnose.py brief` (`brief.py`) so unclosed SPIKEs never slip through the cracks.
- [ ] **frontier-architect/scripts/plan_digest.py**: Include open/closed SPIKE summary counts in `.frontier/LEARN_QUEUE.md`.
- [ ] **frontier-architect/tests/**: Add integration tests for `spike promote`, `plan-status` SPIKE summary, and `diagnose.py brief` SPIKE surfacing.

**Verifier (Milestone 2):** `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"` and `sh system-diagnostics/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*.py"`

## Milestone 3: Protocol Docs, `expose_cli.py` Evaluation & Full Regression *(Deferred to Next Turn / Milestone)*
- [ ] **frontier-architect/references/spike-protocol.md & SKILL.md**: Update Phase 4 and §5 to require `plan_engine.py spike init` / `verdict` / `promote` rather than untracked scratch notes.
- [ ] **frontier-architect/references/cli-cheatsheet.md & AGENTS.md**: Document `plan_engine.py spike` commands and evaluate `spike-status` against the 4-gate `expose_cli.py` allowlist policy.
- [ ] **Full Regression & Budget Audit**: Run `diagnose.py ci --root . --fast` and `diagnose.py audit` across all modified files.

**Verifier (Milestone 3):** `sh system-diagnostics/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
