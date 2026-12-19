# Current Architecture Map: Antigravity Skills Monorepo

**Snapshot:** branch `feature/add-debug-connectors` @ `7817b06` (built on `main` @ `6f02826`, which already contains the Claude hardening of `frontier-architect`, PR #5), 2026-11-26.
**Purpose:** let an agent (Claude or Gemini) learn every skill, script and capability in one read, and see what is broken, enhanced or missing for Claude. Read this instead of sweeping the repo.
**Evidence labels:** **[V]** = checked directly while writing this file; **[S]** = reported by read-only survey agents, not re-checked line by line. Refresh with the commands in section 10.

<!-- BEGIN GENERATED: arch-block (python system-diagnostics/scripts/arch_block.py --write) -->

| Skill | Python scripts | Lines |
| :--- | ---: | ---: |
| `system-diagnostics` | 113 | 18218 |
| `frontier-architect` | 39 | 6056 |
| `app-debugger` | 1 | 111 |
| `refactor-monolith` | 19 | 3556 |

Largest scripts (budget: 350 warn, 500 hard): `system-diagnostics/scripts/cross_module_rules.py` 342, `refactor-monolith/scripts/auxiliary_tool_bridge.py` 341, `system-diagnostics/scripts/observation_store.py` 340, `frontier-architect/scripts/plan_engine.py` 336, `refactor-monolith/scripts/language_analyzers.py` 335, `system-diagnostics/scripts/arch_mapper.py` 335.

`diagnose.py` subcommands (27): `all`, `arch-map`, `audit`, `audit-brief`, `brief`, `changelog`, `ci`, `commit-hint`, `container`, `debug-retro`, `dismiss-defect`, `expose`, `leak-scan`, `observations`, `package-skill`, `probe`, `regress-audit`, `resolve-defect`, `run`, `runs`, `scaffold-defect`, `scan`, `surface`, `tests`, `traces`, `transcript-audit`, `ui`.

<!-- END GENERATED: arch-block -->

---

## 1. Topology and rules

| Skill | Role | Real engine code | Depends on |
| :--- | :--- | :--- | :--- |
| `system-diagnostics` | **SSOT** diagnostic front door (`diagnose.py`) | 33 Python + 2 JS scripts, ~7.4k lines [V] | none |
| `frontier-architect` | Architecture, plan-first execution, plan ledger (`plan_engine.py`) | `plan_*` family (10 files) | thin shims to system-diagnostics (`cdp_inspect.py`, `docker_audit.py`) |
| `app-debugger` | Symptom-to-root-cause debugging | `run_diagnose.py` (resolver only) | system-diagnostics via subprocess |
| `refactor-monolith` | Zero-drift monolith decomposition | 13 engine scripts | thin shims (`css_inspector.py`, `surface_scanners.py`) to system-diagnostics |

- **SSOT rule:** fix shared diagnostic bugs only in `system-diagnostics/scripts/` and its tests; never fork code into a shim. Shims are ~50 lines and load the SSOT module via `importlib`. [S]
- **Budgets:** files 150-300 lines target, 350 warn, 500 hard; functions <= 40 lines; classes <= 10-12 methods (`AGENTS.md`).
- `.TODO/` holds 11 committed plans (~75 KB); **do not load them by default**. Use `python "<skill_dir>/scripts/plan_engine.py" status|next`. [V: `discover`]
- `HARDENING_PLAYBOOK.md` is the process for making a skill work on both runtimes; `frontier-architect-workspace/` is a gitignored eval workspace.

## 2. How scripts are found (path resolution)

Run scripts relative to the skill folder, never `python skills/...`. Skills are usually installed as symlinks `~/.claude/skills/<name> -> <repo>/<name>` [V].

| Caller | Candidate order for the diagnostics engine |
| :--- | :--- |
| `frontier-architect/scripts/cdp_inspect.py`, `docker_audit.py` | `SYSTEM_DIAGNOSTICS_DIR` -> `../../system-diagnostics` -> `../system-diagnostics` -> `cwd/.claude/skills` -> `~/.claude/skills` -> `~/.gemini/config/skills` [S] |
| `refactor-monolith/scripts/css_inspector.py`, `surface_scanners.py` | `SYSTEM_DIAGNOSTICS_DIR` -> `../../system-diagnostics` -> `~/.gemini/config/skills` (**no `.claude`**) [S] |
| `app-debugger/scripts/run_diagnose.py` | `DIAGNOSE_CLI_PATH` -> `SYSTEM_DIAGNOSTICS_DIR` -> sibling `../../system-diagnostics` -> cwd and 3 parents (`skills/`, `.gemini/...`) -> `~/.gemini/...` (**no `.claude`**) [S] |
| `refactor-monolith/scripts/auxiliary_tool_bridge.py` | `.gemini` paths only for `diagnose.py` and frontier scripts (lines 32-40) [S] |

Sibling discovery means a normal side-by-side install still works under Claude even where `.claude` is not listed.

## 3. system-diagnostics (the SSOT engine)

`SKILL.md` 15.5 KB (over the 12 KB router target) [V]; commands live in `references/cli-reference.md`; the observation workflow lives in `references/observations.md` (pointer line only in `SKILL.md`).

**Layers** [S] (lines in parentheses):
- **CLI front doors:** `diagnose.py` (309; dispatch dict at lines 283-300), `diagnose_cli.py` (178), `trace_cli.py` (93), `runtime_runner.py` (49).
- **Browser / CDP:** `cdp_inspect.py` (335), `cdp_transport.py` (217), `cdp_runtime.py` (128), `cdp_viewport.py` (87), `audit_layout.js` (313), `audit_layout_extra.js` (102), `css_inspector.py` (161).
- **Docker:** `docker_audit.py` (113).
- **Surface / AST scanners:** `surface_scanners.py` (**359**), `surface_verifier.py` (342), `surface_contracts.py` (329), `surface_layout_checks.py` (81), `arch_mapper.py` (327), `cross_module_rules.py` (323), `ast_guard_rules.py` (65), `signature_drift_rules.py` (117).
- **Defects, audit, probes:** `shadow_prober.py` (349), `defect_catalog.py` (346), `scaffold_templates.py` (198, *defect* templates, not connector templates), `static_auditor.py` (297), `function_length.py` (the one function-length counter, shared with `regress_checks.py`), `probe_runner.py` (293) + `probes/camera_hardware.py`.
- **Observation connector (M1-M5):** `observation_store.py` (257; `.diagnostics/observations.jsonl` + `observation_catalog.json`, `OBS-001` and `OBS-<KIND>-<6HEX>` ids), `observation_cli.py` (182) + `observation_cli_remote.py` (64), `observation_correlate.py` (93), `observation_routes.py` (252; wire contract v1), `observation_token.py` (65; opt-in store token, `FRONTIER_OBS_REQUIRE_TOKEN=1`), `observation_pull.py` (202), `observation_merge.py` (126), `observation_identity.py` (99; `uid`, cross-store matching, link remapping), `observation_revisions.py` (137; wording history, proves which side of a pull is newer), `observation_choice.py` (118; ours, theirs or both when nothing proves it), `observation_verify.py` (134; `verify-connector`), `observation_assets.py` (48; `HUD_FILES` is the load order) + `assets/hud_*.js` (the HUD; `hud_styles.js` = panel CSS/markup, `hud_drawer_actions.js` = drawer buttons, `hud_links.js` = linking observations from the drawer and the dialog), `connector_templates_obs.py` (97), `connector_bridge_common.py` (40), `brief.py` (97) + `brief_sections.py` (146), `probe_history.py` (59; `.diagnostics/probe_last_run.json`). Docs: `references/observations.md`, `observation-connector-contract.md`, `observation_contract.schema.json`.
- **Runtime traces and connectors:** `trace_recorder.py` (282; `.diagnostics/trace_catalog.json` + daily `traces/trace_YYYYMMDD.jsonl`, `TRC-<type>-<hash>` fingerprints), `trace_middleware.py` (63), `connector_scaffolder.py` (150; writes `diagnostic_bridge.py` for fastapi/flask/generic), `bootstrap/sitecustomize.py` (24).
- **Changelog, transcripts, PR text:** `changelog_manager.py` (278), `changelog_archive.py` (144), `pr_description.py` (153), `transcript_auditor.py` (345), `transcript_checks.py` (134), `debug_retro.py` (169), `skill_packager.py` (166).

**`diagnose.py` subcommands (27)** [V]: `all`, `arch-map`, `audit`, `audit-brief`, `brief [--run-probes] [--pull URL]`, `changelog {add,migrate,show,status,pr-description}`, `ci [--checks|--fast|--linux|--init] [--base REF]`, `commit-hint`, `container`, `debug-retro`, `dismiss-defect`, `expose`, `leak-scan`, `observations {list,show,add,triage,resolve,confirm,dismiss,pull,verify-connector,capture,request-capture}` (aliases `obs`, `observe`), `package-skill`, `probe {list,run,new,save}`, `regress-audit`, `resolve-defect`, `run`, `runs {list,status,tail}`, `scaffold-defect`, `scan` (alias `defects`), `surface`, `tests`, `traces` (actions `list|resolve`; flags `--scaffold {fastapi,flask,generic} --dest [--with-observations]`), `transcript-audit`, `ui`.

**New on this branch vs `main`** [S]: `changelog pr-description` (`pr_description.py`), multi-viewport audit (`cdp_viewport.py`), extra layout checks (`audit_layout_extra.js`), `SILENT_SHAPE_SKIP` rule (`ast_guard_rules.py`), probe status hardening (`INFRA_UNAVAILABLE`, empty-CDP-sweep downgrade), `App.navigate` target checks, TDD-failure handling in transcript audit. The branch does **not** touch `trace_*`, `connector_scaffolder.py` or `trace_cli.py`, despite its name.

**Observation connector status** [V]: implemented through Milestone 5 (store, HUD, wire routes, pull, verify-connector, brief). Remaining gap: WebSocket frames are not captured (contract v1).

## 4. The other three skills

- **frontier-architect** [V]: router `SKILL.md` 11.7 KB (description 623 chars), 15 references (`claude-adapter.md`, `phase-protocols.md`, `plan-contracts.md`, `reasoning-harness.md`, `spike-protocol.md`, ...). 39 Python scripts (6056 lines; all <350L): `plan_telemetry.py`, `plan_scaffold.py`, `plan_engine.py`, `plan_ledger_export.py`, `plan_state.py`, `plan_digest.py`, `plan_verify.py`, `spike_engine.py`, `retro_history.py`, `plan_cli_helpers.py`, `plan_parser.py`, `plan_doctor.py`, `plan_observations.py` (`advance` observation gate, reads the store linked by `FRONTIER_OBS_STORE` or `.diagnostics/observation_store`), plus helpers/shims. Evals: `evals.json` (37 evals) + 12 case/fixture folders + `trigger_eval.json` (33 cases).
- **app-debugger** [V]: `SKILL.md` 12.4 KB (description 699 chars), 3 references, 1 Python script `scripts/run_diagnose.py` (111, a resolver, not a shim). Evals: `evals.json` (15) + 2 case folders + `trigger_eval.json` (18 cases).
- **refactor-monolith** [V]: `SKILL.md` 11.7 KB (description 672 chars), 5 references. 19 Python scripts (3556 lines; all <350L): `auxiliary_tool_bridge.py` (341), `language_analyzers.py` (335), `contract_diff_engine.py` (318), `code_health_audit.py` (300), `campaign_manager.py` (295), `contract_cli.py` (289), plus helpers/shims. State lives in `.refactor/`. Evals: `evals.json` (10) + 2 case folders + `trigger_eval.json` (24 cases).

## 5. Claude-readiness matrix

| Skill | Adapter / gating | Un-gated Gemini terms [S] | Verdict for Claude |
| :--- | :--- | :--- | :--- |
| `frontier-architect` | `claude-adapter.md` + `test_adapter_gating.py` + `test_regression_guards.py` | none un-gated | **Enhanced, guarded** |
| `app-debugger` | `references/claude-adapter.md` + one-line SKILL.md banner + `test_adapter_gating.py`, `test_claude_paths.py`, `test_eval_cases.py` | Gemini terms kept, each mapped in the banner and adapter | **Enhanced, guarded** (resolver searches `.claude/skills`) |
| `refactor-monolith` | adapter + banner + the same three guard suites | Gemini terms kept and mapped; `python skills/...` hint in `campaign_manager.py` is an output string only | **Enhanced, guarded** (shims and tool bridge search `.claude/skills` before legacy `.gemini`) |
| `system-diagnostics` | adapter + banner + the same three guard suites | `python skills/system-diagnostics/...` (~60 occurrences) is mapped once in the banner, not rewritten (no extra tokens) | **Enhanced, guarded** (`package-skill`, probes and bridges search `.claude`) |

**Capabilities that do not work under Claude today:**
- `transcript-audit` and `debug-retro` read the Antigravity layout `<brain>/<cid>/.system_generated/logs/transcript.jsonl` (default `~/.gemini/antigravity/brain`, env `AGY_BRAIN_DIR`) and match the `run_command` tool name [V]. With `--vendor claude` (or auto-detection) they also read Claude Code session logs under `~/.claude/projects/` (`transcript_claude.py`, `transcript_claude_checks.py`). Calibrated on real sessions (Retro M5): user *questions* and text inside `<pasted_content>` are not corrections, cues do not match inside hyphenated words (`no-brain`), CDP fallback markers count only for real `diagnose.py`/`cdp_inspect.py` runs, and `fails` is a floor (a `| head`/`| tail` pipe hides the exit code; the row reports `masked_failures` as an informational note).
- **Fixed:** `package-skill` now finds Claude's `skill-creator` (`~/.claude/skills/...`, incl. `synced/*/skill-creator`), runs it with its root on `PYTHONPATH`, and falls back to the built-in zip (same layout) if it fails; the global probe dir searches `~/.claude/skills/...` first. Scaffolded `diagnostic_bridge.py` already searched `.claude` first.
- `scaffold_templates.py:69-71` prints `python skills/system-diagnostics/scripts/diagnose.py ...` hints that only work from this repo's root [S].

**This branch introduced no Claude regression** that I found: its new files are platform-neutral and the test failures below are the same as before the branch. [V for tests]

## 6. Tests, evals and status (re-measured 2026-12-18) [V]

| Suite | Test methods | Result | Notes |
| :--- | :--- | :--- | :--- |
| `frontier-architect/tests` | 375 (35 files) | **OK** | includes adapter gating, regression guards, Claude install layout, audit-mode evals, ledger export/restore |
| `system-diagnostics/tests` | 1310 (135 files) | **OK** | includes leak-scan/rewrite, regress-audit, observations, HUD, mini-CI, transcript audit |
| `refactor-monolith/tests` | 187 (16 files) | **OK** | `test_discover_virtualenv` fixed via resolved temp dirs |
| `app-debugger/tests` | 47 (5 files) | **OK** | `test_resolve_python_*venv` fixed via resolved temp dirs |

**Rule learned:** in tests, always `Path(tempfile...).resolve()` and compare paths with `.resolve()` on both sides. macOS `/var` is a symlink to `/private/var`; `unittest` and the engines return real paths. Resolving is a no-op on Windows, so the same tests pass on Gemini/Antigravity and Claude.

Scripts no test references by name [S, M1 name scan 2026-12-10]: `audit_models`, `changelog_archive`, `connector_bridge_common`, `connector_templates_obs`, `observation_cli_remote`, `observation_fields`, `observation_queries`, `router_di_rules`, `runtime_runner`, `scaffold_templates`, `signature_drift_rules`, `surface_layout_checks` (some may be covered indirectly). `connector_scaffolder` is tested.

## 7. Universal Debug Observation Connector (implemented; adoption pending)

Plan: `.TODO/universal_debug_observation_connector_plan.md` (master roadmap, 6 milestones). **Status:** M1-M5 shipped; M6 shipped as 6A (docs, app-debugger integration) and 6B (audit mode, this file, `AGENTS.md`, adoption plan). Goal: a user captures findings and ideas with a DevTools-style HUD, then says "audit this app" and the agent connects, shows everything pending and continues the audit workflow.

| Milestone | Delivers | Status |
| :--- | :--- | :--- |
| 1 | Observation store, correlation reader, `diagnose.py observations` | done |
| 2 | HUD assets (Pick Element, Record/Stop, Soft Pause) after a SPIKE | done |
| 3 | Wire routes in generated bridges, `recording_id` stamping, `--with-observations`, published contract + JSON Schema | done |
| 4 | `observations pull --url`, `observations verify-connector` | done |
| 5 | `diagnose.py brief [--run-probes] [--pull URL]`, probe history | done |
| 6 | `/frontier-architect audit` (`references/audit-recipe.md`, `connector-integration.md`), `references/observations.md`, app-debugger Step 2/4 hooks, eval 29 + `audit-mode-pressure`, adoption plan | done (see plan for sign-off) |

The HTTP **wire contract v1** (routes under `/api/diagnostics`, env `FRONTIER_DEBUG_OBSERVATIONS=1`, loopback only, `X-Diagnostics-Contract`) is the standard an app implements in any language; Python apps may use the scaffold. The app-side half is `.TODO/debug_observation_connector_adoption_plan.md`, shipped into `intelligent-tracker` PR #13; its header carries a ready-to-paste prompt so an agent (Claude or Gemini) can reconcile it with the project. The skill repo's contract wins on conflicts.

**Also planned:** `.TODO/retrospective_claude_support_plan.md` closes the Claude gap in section 5 (vendor flag, Claude session-log reader, session ledger `.frontier/sessions.jsonl`, separate recipes). Its **Capture Protocol** is usable now.

## 7b. Portable plan ledger (export and migration survival)

Plans: `.TODO/ledger_export_and_migration_survival_plan.md`, slimmed in `.TODO/shared_results_and_adaptive_retro_plan.md` M4. `.frontier/` is git-ignored, so results used to die with the machine. `.TODO/ledger/<slug>.json` (`plan_ledger_export.py`) keeps a plan's retrospectives and parent link, only when one exists; `_global.json` (`plan_shared_results.py`) keeps SPIKE verdicts, retro history and recurring issues. Titles, status and milestones stay in the plan `.md`. Schema v2, strip and merge rules: `frontier-architect/references/ledger-export-contract.md`.
- **Restore:** every `plan_engine` command except `discover`/`lookup`/`verify` calls `restore_shared`: plan state from the `.md`, the rest from the ledger files. Export and restore are unions; local entries are never removed. Malformed files are reported, never overwritten.
- **SHAs:** not exported. `plan_commit_resolve.resolve_sha` re-derives them from the `type(<plan>): [M<i>/<n>]` subject, then the `Plan-Milestone: <slug>#<n>` trailer (rebase/amend safe; the short message alone is enough).
- **Squash-trailer check (run 2026-12-11, local `git merge --squash` + commit from `SQUASH_MSG`):** git indents the squashed body by 4 spaces, so `--grep='^Plan-Milestone: ...'` does **not** match and the result is `unresolved`, never a wrong SHA. GitHub's squash-merge body was **not** tested (UNVERIFIED).
- **Backfill:** `plan_ledger_export.py --backfill N` infers `slug#<i>` completion from the last N `[M<i>/<n>]` commit subjects plus the plan file's milestone headings (source `git-subject`); scopes with no plan in `.TODO/` are skipped.
- **Rendered Outcome:** a plan's `## Outcome` body between `BEGIN/END GENERATED: outcome` markers is rendered from its own milestones plus its exported retros (`--write`); used by `step_6_hygiene_and_integration.md`.
- **Gate:** `diagnose.py ci` (skills monorepo) runs `plan_ledger_export.py --check`, which fails when an export misses local results, adds nothing to its plan, is malformed, or a rendered Outcome is stale. Fix with `plan_ledger_export.py --write --root .`.
- **Tests:** `frontier-architect/tests/test_plan_ledger_{export,restore,migration}.py` (migration clones a repo without `.frontier/`, compares milestones, retros, SPIKE verdicts and issue counts, and merges two machines).

## 8. Documentation that is stale or inconsistent [S]
- `README.md`: Antigravity-only branding, `python skills/...` commands, test commands only for two skills.
- `AGENTS.md`: verification block lists the app-debugger suite as of M6B.
- `frontier-architect/tests/README.md`: scenario and assertion counts were refreshed to 30 / 134; the "115+" test count and some listed test files are still stale. It also lists test files that do not exist and a `skills/skill-creator` path that is not in this tree.
- Playbook targets not yet met: `refactor-monolith` SKILL.md 16.3 KB, `system-diagnostics` 15.5 KB, descriptions over ~700 chars for `refactor-monolith` and `app-debugger`.

## 9. Open risks for agents
1. Files at or over the soft budget: `surface_scanners.py` 359, `plan_digest.py` 351, `shadow_prober.py` 349, `plan_state.py` 348, `defect_catalog.py` 346, `transcript_auditor.py` 345. Do not append to these; split first.
2. All four suites are green, so a full-suite verifier is valid again. Keep it that way: any new test that compares temp paths must resolve them.
3. `connector_scaffolder.py` has no direct tests, yet it is the base for planned work.

## 10. Refreshing this file
```bash
git log --oneline main..HEAD ; git diff --stat main...HEAD
for s in system-diagnostics refactor-monolith frontier-architect app-debugger; do python3 -m unittest discover -s $s/tests -p "test_*.py" 2>&1 | grep -E "^(FAIL:|ERROR:|Ran |OK|FAILED)"; done
wc -l */scripts/*.py | sort -rn | head -25
grep -rnE "ask_question|run_command|view_file|RequestFeedback|appDataDir|\.gemini|python skills/" --include=*.md --include=*.py . | grep -v workspace | wc -l
python3 frontier-architect/scripts/plan_engine.py discover --root .
```
