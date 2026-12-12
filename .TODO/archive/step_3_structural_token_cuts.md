# Step 3: Structural Token Cuts (gated on trigger evals)

> Parent: `skills_efficiency_and_integration_master_roadmap` Milestone 3. Only this slice is active.
> Note: the "target repo warning" for `references/cli-reference.md` is a false positive; `system-diagnostics/references/cli-reference.md` exists (20071 B).

## Architectural Pre-Flight

- **Invariants:** observable skill behavior unchanged; Gemini vocabulary still mapped exactly once; `test_adapter_gating` (x3), `test_claude_paths`, `test_eval_cases`, `test_token_baseline` stay green; files <= 350 L; stdlib only; POSIX paths, UTF-8 LF.
- **Baseline (M1/M2 fixtures):** SKILL.md bytes app-debugger 12692, frontier-architect 11974, refactor-monolith 16744, system-diagnostics 17956. Description chars app-debugger 735, frontier-architect 623, refactor-monolith 971, system-diagnostics 585. Adapter sizes: app-debugger 2931, frontier-architect 4345, refactor-monolith 2507, system-diagnostics 2445.
- **Key design risk (adapter consolidation):** each skill installs as its own folder (`~/.claude/skills/<name>/`), so a shared adapter living only in `system-diagnostics/` is not loadable from a sibling skill in isolation. Design: canonical shared map (path map, vendor flags, generic tool map) in `system-diagnostics/references/claude-adapter.md`; the other three skills keep a short `references/claude-adapter.md` with only their gate-specific delta plus a one-line pointer; `skill_packager.py` copies the shared file into each packaged skill as `references/claude-adapter-shared.md`. Savings come from deduplicating generic rows, not from deleting per-skill gate mappings.
- **Edge cases:** the adapter gating tests require every Gemini token used to appear in that skill's own adapter, so either generic tokens stay in each adapter or the tests accept the shared file when the pointer line is present (decide in Slice D). Description trims must keep trigger keywords covered by `evals/trigger_eval.json` positives. Moved command tables must keep every `diagnose.py` subcommand discoverable by name from SKILL.md (one-line index).
- **Trigger gate:** recall/precision is model-judged (`UNVERIFIED` offline). Offline proxy: every positive eval query keeps >= 1 distinctive keyword in the trimmed description; revert any trim that drops one.
- **Verifier:** `python system-diagnostics/scripts/diagnose.py ci --root . --fast` plus a `package-skill` dry run per skill.

## Milestone 3: Structural Token Cuts (slices run one per turn)

**Verifier**: `python system-diagnostics/scripts/diagnose.py ci --root . --fast`

- [x] **system-diagnostics/SKILL.md**: 17956 B to <= 12000 B; move long per-command bullets into `references/cli-reference.md`, keep a one-line-per-subcommand index and the Windows resilience section.
- [x] **refactor-monolith/SKILL.md**: 16744 B to <= 12000 B via its references; description 971 to <= 700 chars keeping trigger keywords; rerun trigger integrity check.
- [x] **app-debugger/SKILL.md**: description 735 to <= 700 chars only if keyword coverage holds.
- [x] **system-diagnostics/references/claude-adapter.md**: canonical shared map; the other three adapters shrink to gate-specific delta plus pointer.
- [x] **system-diagnostics/scripts/skill_packager.py**: materialize the shared adapter into each packaged skill; test that a packaged standalone skill still resolves it; update `test_adapter_gating` x3 and `test_token_baseline` load sets.

## Scenario Combinations Matrix

| Scenario | Expected |
| :--- | :--- |
| Trimmed description loses a positive-eval keyword | gate fails, trim reverted |
| Packaged skill outside the monorepo | contains shared adapter, pointer resolves |
| Gemini run | never reads adapters; SKILL.md vocabulary unchanged |
| Subcommand dropped from SKILL.md index | test fails naming it |
| SKILL.md still > 12000 B | baseline test reports goal not met |
