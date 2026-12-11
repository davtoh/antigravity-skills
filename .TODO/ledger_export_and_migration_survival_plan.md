# Ledger Export and Migration Survival

> **Status:** NOT STARTED
> Goal: everything `.frontier/` knows about finished work (retrospectives, SPIKE verdicts, learn queue, milestone completion) survives in tracked files, so a fresh clone or a new machine reconstructs it, including after rebases and squash merges.

## Architectural Pre-Flight

- **Assumption:** "last 8 commits" means the 8 most recent plan-work commits on this branch (`feat(<slug>): [M<i>/<n>]` subjects, `6538832` back to `9cae7b6`); backfill must rebuild their ledger data from tracked files and commit messages alone.
- **Invariants:** `.frontier/` stays untracked and local; the tracked export is the portable copy. Existing CLIs keep their output; hooks only add a write. Existing ledgers are never overwritten by an import.
- **Carrier (decided):** JSON export `.TODO/ledger/<slug>.json` is the source of truth; the plan's `## Outcome` section is rendered from it between markers (same pattern as `arch_block.py`). `.TODO/` is already whitelisted in `.gitignore`.
- **Export content:** retrospectives, SPIKE spec + verdict, folded learn items, milestone completion keyed `slug#<n>`. Stripped: timestamps, `pending:` markers, absolute paths, raw SHAs. Deterministic (sorted keys, LF, trailing newline) so diffs stay small.
- **Commit SHAs:** never stored (a commit cannot contain its own SHA; rebase and squash rewrite them). Identity is `slug#<n>` plus a `Plan-Milestone: <slug>#<n>` trailer emitted by `advance` and `commit-hint`. SHA is resolved on read with `git log --grep`; no match shows `unresolved`. Squash merges keep the trailer only when the body is kept (**UNVERIFIED** for this repo's merge settings; M3 checks it).
- **Triggers:** every ledger write re-exports (`advance`, `retrospective`, `spike verdict`, `digest --backfill`). Restore: `status`/`next` hydrate a missing ledger from the export.
- **Edge cases:** export dir missing or malformed JSON (warn, skip, never crash); two machines advance one plan (last writer wins per `slug#<n>`, conflict is a normal git merge on a small file); `plan_status`/`discover` must not treat `.TODO/ledger/*.json` as plans; files <= 350 L, new module `plan_ledger_export.py` split from `plan_state.py`.
- **Verifier:** `python system-diagnostics/scripts/diagnose.py ci --root . --fast`.

## Milestone 1: Export contract and writer

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [x] **frontier-architect/references/ledger-export-contract.md**: schema v1 (fields kept and stripped, key rules, determinism).
- [x] **frontier-architect/scripts/plan_ledger_export.py**: `export_plan(root, slug)` writes `.TODO/ledger/<slug>.json` deterministically; no-op when unchanged.
- [x] **frontier-architect/scripts/plan_cli_helpers.py**: hook export after `advance`, `retrospective`, `spike verdict` and `digest --backfill`.
- [x] **frontier-architect/scripts/plan_status.py**: `discover`/`collect_rows` skip `.TODO/ledger/`.
- [x] **frontier-architect/tests/test_plan_ledger_export.py**: determinism, stripped fields, unchanged-write no-op, malformed input.

## Milestone 2: Restore and SHA resolution *(Active)*

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [ ] **frontier-architect/scripts/plan_ledger_export.py**: `hydrate_missing(root)` rebuilds a missing `.frontier/plans/<slug>/` ledger from the export; never overwrites an existing one.
- [ ] **frontier-architect/scripts/plan_engine.py**: call hydrate at the start of `status`, `next` and `plan-status`.
- [ ] **frontier-architect/scripts/plan_commit_resolve.py**: `Plan-Milestone: <slug>#<n>` trailer in the `advance` block; `resolve_sha(slug, n)` via `git log --grep`, `unresolved` when absent.
- [ ] **system-diagnostics/scripts/commit_hint.py**: emit the same trailer when a plan is referenced.
- [ ] **frontier-architect/tests/test_plan_ledger_restore.py**: hydrate, no-overwrite, SHA after a rebase (temp git repo), squash without trailer shows `unresolved`.

## Milestone 3: Backfill, rendered Outcome and gate *(Deferred to Next Turn / Milestone)*

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [ ] **frontier-architect/scripts/plan_ledger_export.py**: `backfill_from_git(root, n=8)` rebuilds `slug#<n>` completion for the last 8 plan commits from subjects and plan files; marks source `git-subject`.
- [ ] **frontier-architect/scripts/plan_ledger_export.py**: render the `## Outcome` section from the export between markers; replaces the hand-written section of `step_6_hygiene_and_integration.md`.
- [ ] **system-diagnostics/scripts/mini_ci_detect.py**: `ci` step fails when an export or its rendered Outcome is stale.
- [ ] **frontier-architect/tests/test_plan_ledger_migration.py**: clone to a temp dir, delete `.frontier/`, run `status`, assert the same states and learn queue as the source.
- [ ] **ARCHITECTURE.md**: document the mechanism and the squash-trailer check result.

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Fresh clone, no `.frontier/` | `status` hydrates from `.TODO/ledger/`, states match the source machine |
| Local ledger exists, export differs | local kept, warning names the difference |
| Commit rebased or amended | `Plan-Milestone` trailer resolves the new SHA |
| Squash merge drops the trailer | `unresolved`, never a wrong SHA |
| Export JSON malformed | warn and skip, `status` still works |
| Export unchanged after a write | file bytes identical, no diff |
| Two machines retro the same milestone | normal git merge; later entry wins per `slug#<n>` |
| `.TODO/ledger/` present | not listed as a plan by `discover` or `plan-status` |
| Backfill with fewer than 8 plan commits | backfills what exists, exit 0 |
