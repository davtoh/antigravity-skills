# PR #11 Edge-Case Hardening, Modularity & Evals Parity Plan

> **Branch**: `feature/skill-normalizations-strengthening-3` (vs `main`)
> **Scope**: Resolve all High + Medium edge cases identified in the PR #11 audit across `.claude/`, `frontier-architect/`, and `system-diagnostics/`, split 2 over-budget test classes (`<= 12` methods/class), and add `evals.json` / `trigger_eval.json` / `test_skill_evals.py` coverage for all new PR #11 capabilities.
> **Locked Decisions**:
> 1. Full 4-milestone hardening (High + Medium edge cases, regression tests, test-class splits, deterministic evals).
> 2. HUD `traces[]` (`OBS-109`): strict `add_trace`/`remove_trace` wire contract + HUD HTTP `2xx` & returned `traces[]` verification + `observation_contract.schema.json` update.
> 3. Rule 12 hook (`.claude/hooks/block_piped_verifiers.py`): expand matcher to include `pytest` and `diagnose.py tests`, fix all parser bypasses/FPs, keep `sh` + `py.sh` in `.claude/settings.json` with a smoke test.
> 4. Milestone 4 evals: deterministic authoring + `validate_skills.py` / `unittest` validation (live subagent A/B benchmark only on demand).

---

## Modularity & Non-Regression Invariants

- All modified `.py` / `.js` files must pass `python system-diagnostics/scripts/diagnose.py audit --path <modified_files>` (`< 350` lines soft, `< 500` hard; `<= 12` methods/class; `<= 40` lines/function).
- `plan_state.py` (344L), `plan_engine.py` (347L), `plan_scaffold.py` (349L), and `observation_store.py` (331L) are near the 350L threshold: extract helpers into existing sibling modules (`plan_commit_resolve.py`, `observation_fields.py`) rather than growing them over 350L.
- Zero regressions across all 10 skills' `unittest` suites and `.github/scripts/validate_skills.py`.

---

## Scenario Combinations Matrix

| Subsystem | Scenario / Edge Case | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Rule 12 Hook | Quoted script path (`python "frontier-architect/scripts/plan_engine.py" verify x \| tail -5`), trailing `;`/`&&`, `pytest \| head`, `diagnose.py tests \| tail`, `set +o pipefail` | Blocked (exit 2) | `test_block_piped_verifiers_hook.py` |
| Rule 12 Hook | `set -o pipefail && python -m unittest \| tail -5`, `git grep -n "unittest" \| head -20`, multi-line unpiped `unittest` + piped `git log` | Allowed (exit 0) | `test_block_piped_verifiers_hook.py` |
| Rebase SHA Resolution | Local `git rebase` (old SHA still in `.git/objects`), short slug (`auth` vs `OAuth`), dirty working tree with `pending:<base>` | Detects non-ancestor via `merge-base --is-ancestor`; word-bounded slug match; never overwrites `pending:` on dirty tree | `test_plan_commit_resolve.py` |
| SPIKE Ledger | Python 3.10 `"Z"` / naive timestamps, `--timebox-days 0`, `"!!!"` slug, malformed `state.json`, `--json` error paths, bare `spike --json`, `foo_plan` double suffix | No uncaught exceptions; `0` honored; JSON errors emitted under `--json`; invalid slug rejected | `test_spike_engine.py` |
| Plan Drift & Parser | `` `CI/CD` ``, `**UI/UX**`, `**TBD/path**` in plan; `(Deferred to Next Milestone)` heading | No false `TARGET REPO WARNING`; `(Deferred to Next Milestone)` relabeled to `*(Active)*` on advance | `test_plan_drift.py` |
| HUD Inline Save & `copyText` | Drawer inline `data-da="msg"` > 4000 chars or HTTP `400`/`500`; `navigator.clipboard.writeText` rejects | Blocked with live counter; draft preserved on HTTP error; falls back to `execCommand('copy')` | `test_observation_hud_ux.py` |
| HUD Multi-Trace & `jump-rel` | Drawer `open` on 2-trace card; composer remove single trace; `attach-trace` HTTP error or old connector ignoring `add_trace`; `jump-rel` with active search + page filter on closed card; `export`/`import`/`pull` with `traces[]` | All traces preserved on open/export/import/pull; single trace removable; `H.finished` kept on failed/unapplied attach; `jump-rel` clears `query` and `page` filters and focuses card | `test_observation_hud_ux.py`, `test_observation_bridge_routes.py`, `test_observation_merge.py` |
| Session 3 Guards & Brief | Unrelated `list_devices` / `"dshow"` in sibling file; unrelated `safe_mode`/`re.sub` in `imwrite` fn; module-level `imwrite`; `video.duration > 0` / `canplaythrough` gate; escaped quotes in `onerror`; JS regex literal; malformed SPIKE `state.json` in `brief` | True defects still flagged; valid gates/fallbacks not falsely flagged; `brief` skips malformed SPIKE without marking section `UNAVAILABLE` | `test_session3_bug_guards.py`, `test_brief.py` |
| Skill Evals & CI | New PR #11 capabilities (`spike`, `plan-status`, `plan-doctor`, Session 3 guards, Session 4 HUD contract) | All `evals.json`, `trigger_eval.json`, and `test_skill_evals.py` anchors pass `validate_skills.py` + `unittest` | `validate_skills.py`, `test_skill_evals.py` |

---

## Milestone 1: `frontier-architect` & `.claude` Edge-Case Hardening *(Active)*

- [ ] **.claude/hooks/block_piped_verifiers.py**: Segment commands per line/chain (`;`, `&&`, `||`, `\n`), match quoted script paths plus `pytest` and `diagnose.py tests`, reject trailing `;`/`&&` bypasses after `head`/`tail`, require explicit `set -o pipefail` / `set -euo pipefail`, and eliminate `git grep` / multi-line false positives.
- [ ] **system-diagnostics/tests/test_block_piped_verifiers_hook.py**: Expand tests to cover all bypasses, false positives, `pytest`/`diagnose.py tests`, and a `.claude/settings.json` hook-command smoke test.
- [ ] **frontier-architect/scripts/plan_commit_resolve.py**: Replace `cat-file -e` reachability check with `git merge-base --is-ancestor <sha> HEAD`, add word-boundary slug matching + `Step`/`Phase` subject support, and guard `refresh_milestone_shas` against overwriting `pending:` markers on dirty trees.
- [ ] **frontier-architect/scripts/plan_state.py**: Pass dirty-tree flag into `refresh_milestone_shas` and ensure `reconcile_pending_commits` returns `True` whenever `state.json` was mutated (staying `< 350` lines).
- [ ] **frontier-architect/scripts/spike_engine.py**: Fix `is_stale()` for Python 3.10 `"Z"`/naive datetimes and `--timebox-days 0`, validate alphanumeric slug before `slugify`, guard malformed `state.json` in `load_state`, emit JSON errors when `--json` is set, support bare `plan_engine.py spike --json`, and prevent `_plan_plan.md` on `promote`.
- [ ] **frontier-architect/scripts/plan_drift.py**: Tighten `_PATH_RE` to ignore `TBD/` placeholders, ratios (`1/2`), `CI/CD`, `UI/UX`, `pass/fail`, and MIME types.
- [ ] **frontier-architect/scripts/plan_parser.py**: Align `_DEFERRED_TAG_RE` with `Deferred to (Next|Future) (Turn|Milestone)` and skip relabeling already-completed milestones.
- [ ] **frontier-architect/scripts/plan_commit_hint.py**: Strip bare trailing `Active` status token alongside `*(Active)*`, and include drift advisories in `plan_doctor.py --json` output (`frontier-architect/scripts/plan_doctor.py`).
- [ ] **frontier-architect/tests/test_spike_engine.py**: Split `TestSpikeEngine` (17 methods) into focused test classes (`<= 12` methods each) and add regression tests for all `spike_engine`, `plan_commit_resolve`, `plan_drift`, and `plan_parser` edge cases (`frontier-architect/tests/test_plan_commit_resolve.py`, `frontier-architect/tests/test_plan_drift.py`).

### Verifier (Milestone 1)
- `python -m unittest discover -s frontier-architect/tests -p "test_*.py"`
- `python -m unittest system-diagnostics/tests/test_block_piped_verifiers_hook.py`
- `python system-diagnostics/scripts/diagnose.py audit --path .claude/hooks/block_piped_verifiers.py frontier-architect/scripts/plan_commit_resolve.py frontier-architect/scripts/plan_state.py frontier-architect/scripts/spike_engine.py frontier-architect/scripts/plan_drift.py frontier-architect/scripts/plan_parser.py frontier-architect/scripts/plan_commit_hint.py frontier-architect/scripts/plan_doctor.py frontier-architect/tests/test_spike_engine.py`

---

## Milestone 2: `system-diagnostics` Debug HUD & Observation Store Hardening *(Deferred to Next Turn / Milestone)*

- [ ] **system-diagnostics/assets/hud_drawer.js**: Add `MAX_MESSAGE` validation + HTTP `2xx` check on inline `save`; pass `traces: item.traces` on `open`; clear `drawerState.query` and `drawerState.page` in both `jump-rel` branches; verify HTTP `2xx` + returned `traces[]` before clearing `H.finished` on `attach-trace`; guard `showRelPreview` against async races and `link-rel` against duplicates/HTTP errors; surface drawer status feedback when `Link New` is blocked by active edit.
- [ ] **system-diagnostics/assets/hud_drawer_render.js**: Add live char counter to inline drawer editor, render `remove-trace` button for legacy single-trace observations, update `dstatus` count when `page` filter is active, and avoid cross-path hash collisions in `pageKey`.
- [ ] **system-diagnostics/assets/hud_core.js**: Support per-trace chip removal in composer (send `remove_trace` instead of wiping `traces: []`), reject empty/whitespace message during `editingId` saves, and anchor expanded card via `H.anchorPill`.
- [ ] **system-diagnostics/assets/hud_followup.js**: Fall back to `execCommand('copy')` when `navigator.clipboard.writeText` rejects; reset stale `pendingRelated`/prefill when starting a new `Link New` after closing a prior draft.
- [ ] **system-diagnostics/scripts/observation_fields.py**: Add `"traces"` to `MUTABLE_IMPORT_FIELDS` and keep `traces[]` synchronized when legacy `recording_id`/`window`/`timeline` fields are patched.
- [ ] **system-diagnostics/scripts/observation_store.py**: Preserve/normalize `traces[]` in `sanitize_record`/`_new_entry`, keep `traces[]` synced on deduped `recording_id`, and merge `related_ids` on deduped follow-up `POST` (staying `< 350` lines).
- [ ] **system-diagnostics/scripts/observation_routes.py**: Add `linked_plan` to `LIST_FIELDS` and update `system-diagnostics/references/observation_contract.schema.json` + `system-diagnostics/references/observation-connector-contract.md` + `system-diagnostics/scripts/observation_assets.py` docstring for `traces[]`, `add_trace`/`remove_trace`, and `sort`.
- [ ] **system-diagnostics/tests/test_observation_bridge_routes.py**: Split `TestWireContract` (18 methods) into `<= 12`-method classes and add `traces[]` export/import/pull + HUD UX regression coverage in `system-diagnostics/tests/fixtures/hud/ux_session4_driver.js`, `system-diagnostics/tests/test_observation_hud_ux.py`, and `system-diagnostics/tests/test_observation_merge.py`.

### Verifier (Milestone 2)
- `python -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
- `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/assets/hud_drawer.js system-diagnostics/assets/hud_drawer_render.js system-diagnostics/assets/hud_core.js system-diagnostics/assets/hud_followup.js system-diagnostics/scripts/observation_fields.py system-diagnostics/scripts/observation_store.py system-diagnostics/scripts/observation_routes.py system-diagnostics/tests/test_observation_bridge_routes.py`

---

## Milestone 3: `system-diagnostics` Session 3 Bug-Class Guards & Brief Hardening *(Deferred to Next Turn / Milestone)*

- [ ] **system-diagnostics/scripts/ast_guard_rules.py**: Remove generic `"list_devices"` / bare `"dshow"` repo-wide suppression from `WIN_DSHOW_REGISTRY_ONLY_ENUM` (require COM/FFmpeg signals scoped appropriately); trace `cv2.imwrite` path argument sanitization directly instead of skipping on unrelated `safe_*`/`slug`/`re.sub` names and include module-level `imwrite` calls; narrow `SILENT_SHAPE_SKIP` so ordinary `len(...)` skips don't false-positive while catching `with`/`try`-nested shape skips.
- [ ] **system-diagnostics/scripts/js_guard_rules.py**: Handle JS regex literals safely in `_strip_js_comments`; allow `duration > 0` / `loadeddata` / `canplaythrough` gates in `JS_VIDEO_SEEK_BEFORE_READY` and remove brittle 400-char lookahead truncation; handle escaped quotes in `JS_IMG_ONERROR_HIDE` and exempt sibling-fallback reveals.
- [ ] **system-diagnostics/scripts/brief_sections.py**: Guard `spikes` section per-file against non-dict JSON and non-numeric `timebox_days` so one malformed SPIKE never degrades the entire section to `UNAVAILABLE`.
- [ ] **system-diagnostics/tests/test_session3_bug_guards.py**: Add FP/FN regression tests for all 4 Session 3 guard rules and add malformed-SPIKE tests to `system-diagnostics/tests/test_brief.py`.

### Verifier (Milestone 3)
- `python -m unittest system-diagnostics/tests/test_session3_bug_guards.py system-diagnostics/tests/test_js_guard_rules.py system-diagnostics/tests/test_brief.py`
- `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/ast_guard_rules.py system-diagnostics/scripts/js_guard_rules.py system-diagnostics/scripts/brief_sections.py system-diagnostics/tests/test_session3_bug_guards.py`

---

## Milestone 4: `skill-creator` Evals Parity & Full PR #11 Sign-Off *(Deferred to Next Turn / Milestone)*

- [ ] **frontier-architect/evals/evals.json**: Add eval cases covering SPIKE ledger lifecycle (`spike init`/`verdict`/`promote`), portfolio routing (`plan-status`/`plans`/`portfolio` vs `status <slug>`), and drift repair (`plan-doctor` + advisories).
- [ ] **frontier-architect/evals/trigger_eval.json**: Add balanced positive/negative trigger queries for portfolio/drift checks and SPIKE verdict/promotion flows.
- [ ] **frontier-architect/tests/test_skill_evals.py**: Extend `required_anchors` to guard `spike`, `plan-status`, `plan-doctor`, and drift warning anchors.
- [ ] **system-diagnostics/evals/evals.json**: Add eval cases for Session 3 `scan` bug-class guards, `brief` SPIKEs section, and Session 4 HUD contract (`MAX_MESSAGE=4000`, `traces[]`), and update `system-diagnostics/evals/trigger_eval.json`.

### Verifier (Milestone 4)
- `python .github/scripts/validate_skills.py`
- `python -m unittest discover -s frontier-architect/tests -p "test_*.py"`
- `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
- `python -m unittest discover -s app-debugger/tests -p "test_*.py"`
- `python -m unittest discover -s refactor-monolith/tests -p "test_*.py"`
