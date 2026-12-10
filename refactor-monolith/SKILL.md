---
name: refactor-monolith
description: >-
  Audit, plan, and safely execute zero-regression decomposition of oversized files (God Files over 350-500 lines), God Classes (over 10-12 methods) or monolithic codebases in Python, JS/TS, CSS/SCSS, Dart/Flutter, Go, Rust and C#. Enforces modularity budgets, contract snapshots (DOM IDs, routes, globals) and .refactor/ state for '/refactor-monolith continue'. Use whenever the user wants to split large files, refactor a monolith, modularize, continue a migration, reduce class/method count, audit modularity, apply SRP, or decompose legacy code without breaking imports, DOM or tests. Do NOT use for bug diagnosis (app-debugger) or greenfield design (frontier-architect).
compatibility: >-
  Delegates shared scanners (css_inspector.py, surface_scanners.py) to system-diagnostics/scripts/ SSOT in monorepo; run diagnose.py package-skill for standalone .skill distribution.
---

# Refactor Monolith: Adaptive Decomposition, Parity & Modularity Engine

> **Running under Claude Code?** Read [`references/claude-adapter.md`](./references/claude-adapter.md) first. Gemini terms below map as `ask_question`→`AskUserQuestion`, `WaitMsBeforeAsync`→`Bash` `timeout`, `manage_task`→background `Bash`/`TaskStop` (never poll), `python skills/refactor-monolith/...`→`sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/<x>.py" ...` (`<skill_dir>` = folder of this file).

**Refactor Monolith** provides a deterministic, 100% self-contained workflow for auditing codebase modularity, decomposing oversized "God Files" and "God Classes", and guaranteeing **zero behavioral regressions** ($\Delta\text{Behavior} \equiv 0$) across backend routes, services, and frontend DOM interactions.

---

## 1. Quantitative Modularity Budgets

| Code Element | Healthy Target | Soft Warning (Refactor Trigger) | Hard Ceiling (Mandatory Split) | Remediation Strategy |
| :--- | :--- | :--- | :--- | :--- |
| **Source File** | 150 – 300 SLOC | **350 SLOC** | **500 SLOC** | Extract domain submodules (`routers/`, `services/`, `repositories/`, `components/`). |
| **Class / Struct / Group** | 50 – 180 lines | **10 methods** (or 200 lines) | **12 methods** (or 300 lines) | Decompose into focused collaborator classes, domain services, or cohesive mixins. |
| **Function / Method / Rule** | 10 – 25 lines | **30 lines** | **40 lines** | Extract pure helper functions; replace deep nesting with guard clauses or strategy tables. |
| **Route / Controller** | 5 – 15 lines | **15 lines** | **25 lines** | Keep handlers thin: parse request, call a domain service, and return the response. |

- **SLOC-First**: budgets count source lines (no blanks, docstrings, comments). **350** is a heuristic trigger: a cohesive ~350–450L file with no clean SRP split stays intact. **500** requires structural decomposition, never cosmetic compression.

---

## 2. Standardized `.refactor/` Workspace Architecture

Persistent refactoring metadata lives in `<workspace>/.refactor/` (`state.json`, `plan.md`, `baseline.json`, `scripts/`, `artifacts/`, and a self-contained `.gitignore`):
- **Zero-Pollution & Anti-Vendoring Mandate**: Never copy skill scripts into `<workspace>/scripts/` (run from `<skill_dir>/scripts/...`), place one-off project helpers in `.refactor/scripts/`, and never modify the target repo's root `.gitignore`.

---

## 3. Fast CLI Quick Reference

Entry points (all via `python "<skill_dir>/scripts/<x>.py"`): `contract_snapshot.py` subcommands `state` (`--show|--init|--checkpoint|--advance|--record-defect`), `plan`, `anchor`, `capture`, `verify --strict`, `format`, `run-tests -- <args>`, `normalize-eol`, `patch`, `inject-scripts`, `inspect`, `inspect-css`, `diagnose`, `verify-ui`, `audit-container`, `generate-smoke-test`; and `code_health_audit.py --path <targets...> [--show-methods|--by-dir|--strict]`. Exact commands and the 36-row Scenario Combinations Matrix: [`references/cli-reference.md`](./references/cli-reference.md); copy-paste command block: [`references/campaign-protocols.md`](./references/campaign-protocols.md).

---

---

## 4. Execution Modes & Turn-Boundary Discipline

- **Mode A (`SINGLE_FILE`)**: one named file/class or <= 2 critical files: cluster, extract behind a backward-compatible facade, verify per slice, finish this turn.
- **Mode B1 (`PROJECT_CAMPAIGN` Init)**: multi-monolith repo: layered DAG (`models/utils -> repositories -> services -> routers/UI -> facade`), `.refactor/plan.md` with `[ ]` boxes, `.refactor/state.json`, Monolith Freeze in `AGENTS.md`; authorize **Phase 1 only** (1-Phase Turn Gate), ~600-1,000 SLOC per phase.
  - **Turn Ceiling Gate (<= 20-25 tool calls / 1-2 monoliths)**: `state --checkpoint`, `diagnose.py changelog add ...` for the commit snippet, then **STOP** advising `/refactor-monolith continue` in a fresh chat.
- **Mode B2 (`CAMPAIGN_RESUME`)**: read `.refactor/state.json` + `plan.md`, take the next pending `[ ]` milestone without asking, execute, verify (Step 5), checkpoint, stop.
- **Mode C (`REGRESSION_RECOVERY`)**: Step 1 is `contract_snapshot.py diagnose --path <dir> [--git-ref] [--url] [--container]`; no ad-hoc CDP scripts; surgical fixes via `patch` / `inject-scripts`.
- Full mode text: [`references/campaign-protocols.md`](./references/campaign-protocols.md).

---

## 5. Phase 0: Project Rules Check, Scope Detection & Baseline Anchor

1. **Existing Campaign**: If `<workspace>/.refactor/state.json` exists, run `state --show` and jump to Mode B2.
2. **Project Memory & Pre-Flight Asset Check**: respect `AGENTS.md` / `.agents/rules/` and any user-specified planner before editing production code; never `pip install` into host environments or block on missing host deps (OpenCV/CUDA); skip vendor/minified assets and check whether a stylesheet is compiled from upstream SCSS before splitting it.
3. **Structural Audit & Golden Baseline**: Run `code_health_audit.py --path <target_dir> --by-dir`, `contract_snapshot.py anchor --path <target_dir>`, and `contract_snapshot.py capture --path <target_dir>` (writes `.refactor/baseline.json`).

---

## 6. The 5-Step Zero-Regression Decomposition Workflow

1. **Step 1 — Zero-Token Structural Audit**: Run `code_health_audit.py --show-methods` or `--split-preview <file>:<line>[:window]`. **Batch Audit Mandate**: Write all cohesive submodules for the active slice first, then audit them together in one call (`code_health_audit.py --path <file1> <file2> ... --show-methods`).
2. **Step 2 — Cohesion Clustering, Surface Map & Facade Design**:
   - Run `contract_snapshot.py inspect --path <target_dir> --show-routes` and `inspect-css --path <css_path>` (`@import` chains, section banners, CRLF, `!important`).
   - On-demand playbooks: [`references/decomposition-patterns.md`](./references/decomposition-patterns.md) (Python DAG routes, Bidirectional Proxy for monkeypatched globals) and [`references/language-playbooks.md`](./references/language-playbooks.md) (TS barrels, vanilla JS `window.<Namespace>` and DOM IDs, ITCSS order, Go, Rust/Dart/C#).
3. **Step 3 — Atomic Slice Extraction**: Keep new modules $< 350$ lines (classes $\le 10–12$ methods, functions $\le 40$ lines); preserve docstrings, rationale comments, and mathematical algorithms verbatim; use `normalize-eol`, `patch`, and `inject-scripts`. **Anti-Mega-Batch Rule**: Never extract $> 1–2$ files/routers without verifying contract parity (`Slice 1 -> Verify -> Slice 2 -> Verify -> Wire Facade`).
4. **Step 4 — Wire Facade & Per-Slice Contract Verification**: Re-export moved symbols in the monolith facade, enforce acyclic DAG (`Facade -> Routers/UI -> Services -> Repositories -> Leaf Utils`), and run `contract_snapshot.py verify --path <target_slice> --strict` (with optional `--format` / `contract_snapshot.py format --files ...`).
5. **Step 5 — 3-Tier Closed-Loop Verification Ladder (Axiom 9)**:
   - **Tier 1 (Static & Tests)**: `contract_snapshot.py run-tests --path <dir> -- discover tests -p "test_*.py"`, `code_health_audit.py --path <target_dir> --strict`, `contract_snapshot.py verify --path <target_dir> --strict`, and `contract_snapshot.py generate-smoke-test --path <target_dir>`.
   - **Tier 2 (Container Sync)**: `contract_snapshot.py audit-container --path <dir> --container <name> --sync-check <files...>`.
   - **Tier 3 (Live Browser CDP)**: `contract_snapshot.py verify-ui --url $APP_URL` (if offline, report honestly under Axiom 9: `"Tier 1: VERIFIED | Tier 2: SKIPPED | Tier 3: SKIPPED (Server offline / URL unset)"`).

---

## 7. Two-Tier Execution & Reactive Turn-Yield Protocol

Fast slice runs (<= 5 s) wait in-turn; when a command backgrounds, **do NOT** poll or sleep: give a 1-sentence handoff and end the turn (Reactive Turn-Yield). Details: [`references/campaign-protocols.md`](./references/campaign-protocols.md).

---

## 8. Asymmetric Defect Protocol, Quarantine & Targeted Slicing

Enforce the **Refactoring Invariant** ($\Delta(\text{Observable Behavior}) \equiv 0$) and **behavior preservation**: never fix production business-logic bugs inline during decomposition turns.
1. **Zero-Token Default vs. Opt-In Scan**: `continue` turns skip defect scanning; `--scan-defects` on `plan` / `state --init` writes AST findings to `.diagnostics/defect_catalog.json` and `DEFECT_CATALOG.md`, linked once from `.refactor/plan.md`.
2. **Passive Quarantine**: record in-flight bugs with `state --record-defect --file <f> --symbol <s> --rule <r> --message "<m>"`; at closeout `campaign_manager.py` prints `diagnose.py scaffold-defect` handoff commands for `/app-debugger` and `/frontier-architect`.
3. **Phase-Isolation & Targeted Slicing Rules**: run tests only through `contract_snapshot.py run-tests --path . -- <args>` (hermetic venv, never bare `python`); target only the active slice for `run-tests`/`verify`/`normalize-eol`, reserving repo-wide `verify` for closeout; quarantine environment or out-of-phase failures (`--rule ENVIRONMENT_DEP`) without expanding scope; wrap relocated deprecated-script facades in `try...except ImportError` or lazy `__getattr__`. Full rules: [`references/campaign-protocols.md`](./references/campaign-protocols.md).

---

## 9. Strict No-Staging Invariant & Working Tree Discipline

- **Never run `git add`, `git rm`, `git checkout --`, `git reset`, or `git clean`** during a refactoring turn (delete superseded monoliths via `Remove-Item` / `os.remove`; leave all changes unstaged for `git diff`).
- Run `git status --short` before closeout and reuse the `diagnose.py changelog add` commit snippet.

---

## 10. Anti-Thrash Stop-Loss, Hot/Cold Split & Anti-Code-Golfing

1. **Performance Guard (Hot/Cold Split)**: warn before splitting tight per-frame/NumPy/DSP hot loops sharing buffers; keep the hot kernel cohesive and extract only cold helpers (CLI, config, I/O, telemetry).
2. **Anti-Thrash Stop-Loss & Best-Working-Version Bailout**: after 2 failed verification attempts (or `Parser: fallback` / unknown DSLs resisting extraction), halt, advise reverting to the best working version, and escalate via `/plan` or `/grill-me` unless told to continue.
3. **Anti-Code-Golfing**: never squash lines, strip comments or merge declarations to beat budgets.

---

## 11. Pre-Run Verification, References & In-Flight Tool Elevation

```bash
python "<skill_dir>/scripts/code_health_audit.py" --path "<skill_dir>" --strict
python -m unittest discover -s "<skill_dir>/tests"
```
- **References**: [`references/cli-reference.md`](./references/cli-reference.md), [`references/decomposition-patterns.md`](./references/decomposition-patterns.md), [`references/language-playbooks.md`](./references/language-playbooks.md).
- **In-Flight Tool Elevation Protocol**: Fix skill script bugs directly in `<skill_dir>/scripts/` (or `system-diagnostics/scripts/` SSOT), never run git commands against `<skill_dir>` from the project workspace, add a unit test in `<skill_dir>/tests/`, and verify all skill tests pass before resuming.
