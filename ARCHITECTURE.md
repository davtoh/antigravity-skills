# Current Architecture Map: Antigravity Skills Monorepo

**Snapshot:** branch `feature/add-debug-connectors` @ `7817b06` (built on `main` @ `6f02826`, which already contains the Claude hardening of `frontier-architect`, PR #5), 2026-11-26.
**Purpose:** let an agent (Claude or Gemini) learn every skill, script and capability in one read, and see what is broken, enhanced or missing for Claude. Read this instead of sweeping the repo.
**Evidence labels:** **[V]** = checked directly while writing this file; **[S]** = reported by read-only survey agents, not re-checked line by line. Refresh with the commands in section 10.

<!-- BEGIN GENERATED: arch-block (python system-diagnostics/scripts/arch_block.py --write) -->

| Skill | Python scripts | Lines |
| :--- | ---: | ---: |
| `system-diagnostics` | 148 | 24119 |
| `frontier-architect` | 52 | 8051 |
| `app-debugger` | 1 | 111 |
| `refactor-monolith` | 19 | 3556 |

Largest scripts (budget: 350 warn, 500 hard): `frontier-architect/scripts/plan_engine.py` 349, `system-diagnostics/scripts/observation_store.py` 345, `system-diagnostics/scripts/regress_audit.py` 345, `system-diagnostics/scripts/shadow_prober.py` 342, `refactor-monolith/scripts/auxiliary_tool_bridge.py` 341, `frontier-architect/scripts/plan_cli_helpers.py` 337.

`diagnose.py` subcommands (28): `all`, `arch-map`, `audit`, `audit-brief`, `brief`, `changelog`, `ci`, `commit-hint`, `container`, `debug-retro`, `dismiss-defect`, `expose`, `leak-scan`, `observations`, `package-skill`, `perf`, `probe`, `regress-audit`, `resolve-defect`, `run`, `runs`, `scaffold-defect`, `scan`, `surface`, `tests`, `traces`, `transcript-audit`, `ui`.

<!-- END GENERATED: arch-block -->

---

## 1. Topology and rules

| Skill | Role | Real engine code | Depends on |
| :--- | :--- | :--- | :--- |
| `system-diagnostics` | **SSOT** diagnostic front door (`diagnose.py`) | Python scripts plus JS/HUD assets (counts: `arch-block`) [V] | none |
| `frontier-architect` | Architecture, plan-first execution, plan ledger (`plan_engine.py`) | Python scripts (counts: `arch-block`) [V] | thin shims to system-diagnostics (`cdp_inspect.py`, `docker_audit.py`) |
| `app-debugger` | Symptom-to-root-cause debugging | `run_diagnose.py` (111 lines, resolver only) [V] | system-diagnostics via subprocess |
| `refactor-monolith` | Zero-drift monolith decomposition | 19 Python scripts, 3.6k lines (see `arch-block`) [V] | thin shims (`css_inspector.py`, `surface_scanners.py`) to system-diagnostics |

- **SSOT rule:** fix shared diagnostic bugs only in `system-diagnostics/scripts/` and its tests; never fork code into a shim. Shims are ~50 lines and load the SSOT module via `importlib`. [S]
- **Budgets:** files 150-300 lines target, 350 warn, 500 hard; functions <= 40 lines; classes <= 10-12 methods (`AGENTS.md`).
- `.TODO/` holds 11 committed plans (~75 KB); **do not load them by default**. Use `python "<skill_dir>/scripts/plan_engine.py" status|next`. [V: `discover`]
- `HARDENING_PLAYBOOK.md` is the process for making a skill work on both runtimes; `frontier-architect-workspace/` is a gitignored eval workspace.

## 2. How scripts are found (path resolution)

Run scripts relative to the skill folder, never `python skills/...`. Skills are usually installed as symlinks `~/.claude/skills/<name> -> <repo>/<name>` [V].

| Caller | Candidate order for the diagnostics engine |
| :--- | :--- |
| `frontier-architect/scripts/cdp_inspect.py`, `docker_audit.py` | `SYSTEM_DIAGNOSTICS_DIR` -> `../../system-diagnostics` -> `../system-diagnostics` -> `cwd/.claude/skills` -> `~/.claude/skills` -> `~/.gemini/config/skills` [S] |
| `refactor-monolith/scripts/css_inspector.py`, `surface_scanners.py` | `SYSTEM_DIAGNOSTICS_DIR` -> `../../system-diagnostics` -> `cwd/.claude/skills` -> `~/.claude/skills` -> `~/.gemini/config/skills` [V] |
| `app-debugger/scripts/run_diagnose.py` | `DIAGNOSE_CLI_PATH` -> `SYSTEM_DIAGNOSTICS_DIR` -> sibling `../../system-diagnostics` -> cwd and 3 parents (`skills/`, `.claude/skills`, `.gemini/...`) -> `~/.claude/skills` -> `~/.gemini/...` [V] |
| `refactor-monolith/scripts/auxiliary_tool_bridge.py` | `.claude/skills` and `.gemini` paths, through `tool_discovery.py` [V] |

A normal side-by-side install is found through the sibling folder first.

## 3. system-diagnostics (the SSOT engine)

`SKILL.md` 13.3 KB (over the 12 KB router target) [V]; commands live in `references/cli-reference.md`; the observation workflow lives in `references/observations.md` (pointer line only in `SKILL.md`).

**Layers** (live counts and largest scripts are in the generated `arch-block` above):
- **CLI front doors:** `diagnose.py`, `diagnose_cli.py`, `trace_cli.py`, `runtime_runner.py`, `expose_cli.py`.
- **Browser / CDP:** `cdp_inspect.py`, `cdp_transport.py`, `cdp_runtime.py`, `cdp_viewport.py`, `audit_layout.js`, `audit_layout_extra.js`, `css_inspector.py`.
- **Docker:** `docker_audit.py`.
- **Surface / AST scanners:** `surface_scanners.py`, `surface_verifier.py`, `surface_contracts.py`, `surface_layout_checks.py`, `arch_mapper.py`, `arch_block.py`, `cross_module_rules.py`, `ast_guard_rules.py`, `signature_drift_rules.py`, `router_di_rules.py`, `ast_walk.py` (cached tree walk the rules share).
- **Defects, audit, probes, CI & leak guard:** `shadow_prober.py`, `defect_catalog.py`, `scaffold_templates.py` (*defect* templates, not connector templates), `static_auditor.py`, `audit_stages.py`, `git_files.py` (leaves out what git ignores; outside a repository only the fixed folder list applies), `audit_brief.py`, `function_length.py` (the one function-length counter, shared with `regress_checks.py`), `probe_runner.py`, `probes/camera_hardware.py`, `mini_ci*.py`, `line_endings.py` (Checks-tier step), `regress_*.py`, `leak_*.py`.
- **Observation connector (M1-M5+):** `observation_store.py` (`.diagnostics/observations.jsonl` + `observation_catalog.json`, `OBS-001` and `OBS-<KIND>-<6HEX>` ids), `observation_cli.py` + `observation_cli_remote.py`, `observation_correlate.py`, `observation_routes.py` (wire contract v1; a list answer holds 20 rows by default and 200 at most, and `total` is how many match), `observation_token.py` (`FRONTIER_OBS_REQUIRE_TOKEN=1`), `observation_open.py` (`FRONTIER_OBS_ALLOW_OPEN=1`: show a shot in its folder or default app), `observation_pull.py`, `observation_merge.py`, `observation_identity.py` (`uid`, cross-store matching, link remapping), `observation_site.py` (`site`: two known sites never merge), `observation_projects.py` + `observation_cli_projects.py` (project of a site or entry, rules in `.diagnostics/observation_projects.json`, list filters), `observation_transfer.py` + `observation_import_apply.py` + `observation_cli_transfer.py` (export a project, page or IDs; import with a preview per project), `observation_backup.py` + `observation_cli_backup.py` (`backup` and `restore` of the whole store with hashes, never the token), `observation_revisions.py` (wording history), `observation_choice.py`, `observation_verify.py` (`verify-connector`), `observation_relink.py` (`relink`: new ids for stored commits that a rebase replaced; lists unless `--apply`, has `--undo`), `observation_assets.py` (`HUD_FILES` load order) + `assets/hud_*.js`, `observation_extension.py` + `extension/` (`observations extension`: the HUD as an unpacked browser extension for strict pages), `connector_templates_obs.py`, `connector_bridge_common.py`, `brief.py` + `brief_sections.py`, `probe_history.py`. Docs: `references/observations.md`, `observation-connector-contract.md`, `observation_contract.schema.json`.
- **Runtime traces and connectors:** `trace_recorder.py` (`.diagnostics/trace_catalog.json` + daily `traces/trace_YYYYMMDD.jsonl`, `TRC-<type>-<hash>` fingerprints), `trace_middleware.py`, `connector_scaffolder.py` (writes `diagnostic_bridge.py` for fastapi/flask/generic), `bootstrap/sitecustomize.py`.
- **Changelog, transcripts, PR text:** `changelog_manager.py`, `changelog_archive.py`, `pr_description.py`, `transcript_auditor.py`, `transcript_checks.py`, `transcript_claude_shell.py` (tracked files a shell command wrote), `retro_commit_check.py`, `debug_retro.py`, `skill_packager.py`.

**`diagnose.py` subcommands** (full list in `arch-block`; the ones with modes or flags worth knowing) [V]: `all`, `arch-map`, `audit`, `audit-brief`, `brief [--run-probes] [--pull URL]`, `changelog {add,migrate,show,status,pr-description}`, `ci [--checks|--fast|--linux|--init] [--base REF]`, `commit-hint`, `container`, `debug-retro`, `dismiss-defect`, `expose`, `leak-scan`, `observations {list,show,add,triage,resolve,confirm,dismiss,pull,verify-connector,capture,request-capture,extension,install,attach-perf,relink}` (aliases `obs`, `observe`), `package-skill`, `probe {list,run,new,save}`, `regress-audit [--due]`, `resolve-defect`, `run`, `runs {list,status,tail}`, `scaffold-defect`, `scan` (alias `defects`), `surface`, `tests`, `traces` (actions `list|resolve`; flags `--scaffold {fastapi,flask,generic} --dest [--with-observations]`), `transcript-audit`, `ui`.

**New on this branch vs `main`** [S]: `changelog pr-description` (`pr_description.py`), multi-viewport audit (`cdp_viewport.py`), extra layout checks (`audit_layout_extra.js`), `SILENT_SHAPE_SKIP` rule (`ast_guard_rules.py`), probe status hardening (`INFRA_UNAVAILABLE`, empty-CDP-sweep downgrade), `App.navigate` target checks, TDD-failure handling in transcript audit. The branch does **not** touch `trace_*`, `connector_scaffolder.py` or `trace_cli.py`, despite its name.

**Observation connector status** [V]: implemented through Milestone 5 (store, HUD, wire routes, pull, verify-connector, brief). Remaining gap: WebSocket frames are not captured (contract v1).

## 4. The other three skills

- **frontier-architect** [V]: router `SKILL.md` 11.7 KB (description 623 chars), 15 references (`claude-adapter.md`, `phase-protocols.md`, `plan-contracts.md`, `reasoning-harness.md`, `spike-protocol.md`, ...). 39 Python scripts (6056 lines; all <350L): `plan_telemetry.py`, `plan_scaffold.py`, `plan_engine.py`, `plan_ledger_export.py`, `plan_state.py`, `plan_digest.py`, `plan_digest_cache.py` (the queue rebuild reuses unchanged plans), `plan_verify.py`, `spike_engine.py`, `retro_history.py`, `plan_cli_helpers.py`, `plan_parser.py`, `plan_doctor.py`, `plan_observations.py` (`advance` observation gate, reads the store linked by `FRONTIER_OBS_STORE` or `.diagnostics/observation_store`), plus helpers/shims. Evals: `evals.json` (37 evals) + 12 case/fixture folders + `trigger_eval.json` (33 cases).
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
- `transcript-audit` and `debug-retro` read the Antigravity layout `<brain>/<cid>/.system_generated/logs/transcript.jsonl` (default `~/.gemini/antigravity/brain`, env `AGY_BRAIN_DIR`) and match the `run_command` tool name [V]. With `--vendor claude` (or auto-detection) they also read Claude Code session logs under `~/.claude/projects/` (`transcript_claude.py`, `transcript_claude_checks.py`). Calibrated on real sessions (Retro M5): user *questions* and text inside `<pasted_content>` are not corrections, typed answers to a question and messages sent while the agent works are read too (`transcript_user_text.py`; a chosen option is not), cues do not match inside hyphenated words (`no-brain`), CDP fallback markers count only for real `diagnose.py`/`cdp_inspect.py` runs, and `fails` is a floor (a `| head`/`| tail` pipe hides the exit code; the row reports `masked_failures` as an informational note).
- **Fixed:** `package-skill` now finds Claude's `skill-creator` (`~/.claude/skills/...`, incl. `synced/*/skill-creator`), runs it with its root on `PYTHONPATH`, and falls back to the built-in zip (same layout) if it fails; the global probe dir searches `~/.claude/skills/...` first. Scaffolded `diagnostic_bridge.py` already searched `.claude` first.
- `scaffold_templates.py:69-71` prints `python skills/system-diagnostics/scripts/diagnose.py ...` hints that only work from this repo's root [S].

**This branch introduced no Claude regression** that I found: its new files are platform-neutral and the test failures below are the same as before the branch. [V for tests]

## 6. Tests, evals and status (re-measured 2026-12-22) [V]

| Suite | Test methods | Result | Notes |
| :--- | :--- | :--- | :--- |
| `frontier-architect/tests` | 419 (40 files) | **OK** | includes adapter gating, regression guards, Claude install layout, audit-mode evals, ledger export/restore |
| `system-diagnostics/tests` | 1554 (155 files) | **OK** | includes leak-scan/rewrite, regress-audit, observations, HUD, mini-CI, transcript audit |
| `refactor-monolith/tests` | 187 (16 files) | **OK** | `test_discover_virtualenv` fixed via resolved temp dirs |
| `app-debugger/tests` | 47 (5 files) | **OK** | `test_resolve_python_*venv` fixed via resolved temp dirs |

**Rule learned:** in tests, always `Path(tempfile...).resolve()` and compare paths with `.resolve()` on both sides. macOS `/var` is a symlink to `/private/var`; `unittest` and the engines return real paths. Resolving is a no-op on Windows, so the same tests pass on Gemini/Antigravity and Claude.

Scripts no test references by name [S, M1 name scan 2026-12-10]: `changelog_archive`, `connector_bridge_common`, `connector_templates_obs`, `observation_cli_remote`, `observation_fields`, `observation_queries`, `router_di_rules`, `runtime_runner`, `scaffold_templates`, `signature_drift_rules`, `surface_layout_checks` (some may be covered indirectly).

## 7. Universal Debug Observation Connector (implemented; adoption pending)

Plan: `.TODO/archive/universal_debug_observation_connector_plan.md` (master roadmap, 6 milestones). **Status:** M1-M5 shipped; M6 shipped as 6A (docs, app-debugger integration) and 6B (audit mode, this file, `AGENTS.md`, adoption plan). Goal: a user captures findings and ideas with a DevTools-style HUD, then says "audit this app" and the agent connects, shows everything pending and continues the audit workflow.

| Milestone | Delivers | Status |
| :--- | :--- | :--- |
| 1 | Observation store, correlation reader, `diagnose.py observations` | done |
| 2 | HUD assets (Pick Element, Record/Stop, Soft Pause) after a SPIKE | done |
| 3 | Wire routes in generated bridges, `recording_id` stamping, `--with-observations`, published contract + JSON Schema | done |
| 4 | `observations pull --url`, `observations verify-connector` | done |
| 5 | `diagnose.py brief [--run-probes] [--pull URL]`, probe history | done |
| 6 | `/frontier-architect audit` (`references/audit-recipe.md`, `connector-integration.md`), `references/observations.md`, app-debugger Step 2/4 hooks, eval 29 + `audit-mode-pressure`, adoption plan | done (see plan for sign-off) |

The HTTP **wire contract v1** (routes under `/api/diagnostics`, env `FRONTIER_DEBUG_OBSERVATIONS=1`, loopback only, `X-Diagnostics-Contract`) is the standard an app implements in any language; Python apps may use the scaffold. The app-side half was the connector adoption plan (no longer in this repo), shipped into `intelligent-tracker` PR #13; its header carries a ready-to-paste prompt so an agent (Claude or Gemini) can reconcile it with the project. The skill repo's contract wins on conflicts.

**Also shipped:** `.TODO/archive/retrospective_claude_support_plan.md` closed the Claude gap in section 5 (vendor flag, Claude session-log reader, session ledger `.frontier/sessions.jsonl`, separate recipes). Its **Capture Protocol** is usable now.

## 7b. Portable plan ledger (export and migration survival)

Plans: `.TODO/ledger_export_and_migration_survival_plan.md`, slimmed in `.TODO/shared_results_and_adaptive_retro_plan.md` M4. `.frontier/` is git-ignored, so results used to die with the machine. `.TODO/ledger/<slug>.json` (`plan_ledger_export.py`) keeps a plan's retrospectives and parent link, only when one exists; `_global.json` (`plan_shared_results.py`) keeps SPIKE verdicts, retro history and recurring issues. Titles, status and milestones stay in the plan `.md`. Schema v2, strip and merge rules: `frontier-architect/references/ledger-export-contract.md`.
- **Restore:** every `plan_engine` command except `discover`/`lookup`/`verify` calls `restore_shared`: plan state from the `.md`, the rest from the ledger files. Export and restore are unions; local entries are never removed. Malformed files are reported, never overwritten.
- **SHAs:** not exported. `plan_commit_resolve.resolve_sha` re-derives them from the `type(<plan>): [M<i>/<n>]` subject, then the `Plan-Milestone: <slug>#<n>` trailer (rebase/amend safe; the short message alone is enough).
- **Squash-trailer check (run 2026-12-11, local `git merge --squash` + commit from `SQUASH_MSG`):** git indents the squashed body by 4 spaces, so `--grep='^Plan-Milestone: ...'` does **not** match and the result is `unresolved`, never a wrong SHA. GitHub's squash-merge body was **not** tested (UNVERIFIED).
- **Backfill:** `plan_ledger_export.py --backfill N` infers `slug#<i>` completion from the last N `[M<i>/<n>]` commit subjects plus the plan file's milestone headings (source `git-subject`); scopes with no plan in `.TODO/` are skipped.
- **Rendered Outcome:** a plan's `## Outcome` body between `BEGIN/END GENERATED: outcome` markers is rendered from its own milestones plus its exported retros (`--write`); used by `step_6_hygiene_and_integration.md`.
- **Gate:** `diagnose.py ci` (skills monorepo) runs `plan_ledger_export.py --check`, which fails when an export misses local results, adds nothing to its plan, is malformed, or a rendered Outcome is stale. Each STALE line of a plan export says which side is behind and names its command (`plan_ledger_marks.py`): `--write` for the export, `--close-gap` when the local ledger misses a `[fixed]` mark.
- **Tests:** `frontier-architect/tests/test_plan_ledger_{export,restore,migration}.py` (migration clones a repo without `.frontier/`, compares milestones, retros, SPIKE verdicts and issue counts, and merges two machines).

## 8. Documentation that is stale or inconsistent [S]
- `README.md`: Antigravity-only branding, `python skills/...` commands, test commands only for two skills.
- `AGENTS.md`: verification block lists the app-debugger suite as of M6B.
- `frontier-architect/tests/README.md`: scenario and assertion counts were refreshed to 30 / 134; the "115+" test count and some listed test files are still stale. It also lists test files that do not exist and a `skills/skill-creator` path that is not in this tree.
- Playbook targets not yet met [V]: `system-diagnostics/SKILL.md` 13.3 KB and `app-debugger/SKILL.md` 12.7 KB (both slightly over the 12 KB router target; `refactor-monolith/SKILL.md` is now 11.9 KB and `frontier-architect/SKILL.md` is 12.0 KB).

## 9. Open risks for agents
1. Files approaching the 350-line soft budget: see the `Largest scripts` line in the generated `arch-block` at the top of this file (currently all under 350 lines). Do not push files over 350 lines; split first.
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
