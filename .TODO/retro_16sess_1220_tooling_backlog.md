# Retro Tooling Backlog: Proposal Compiler, CLI/Venv Hardening, Vendored Connector & Scanner Precision (2026-12-20)

Source: 16-session cross-repo retrospective (`retro_16sess_1220`, Decisions D1–D5).

Rules: one milestone = one commit = one `plan_engine.py advance`. Shared diagnostic fixes live in `system-diagnostics/scripts/`. Keep every script under 350 lines (extract helpers before growing `plan_scaffold.py` [343L], `cross_module_rules.py` [342L], or `plan_telemetry.py` [314L]) and every function under 40 lines. **No client/product name, internal host, route, or absolute user path may appear in any file, fixture, or commit message** (verify with `diagnose.py leak-scan --all-files`).

## Milestone 1: Unadopted Proposal Extraction, Retro Compiler & Recipe Gate (D1)

*Active Execution Target.*

- [x] **system-diagnostics/scripts/transcript_proposals.py**: create a focused stdlib helper (< 250L, functions <= 40L) that extracts candidate agent proposals from assistant response text (bullets under `### Continuous Learning & Introspective Options` plus explicit proposal/suggestion/follow-up/flag items), normalizes and deduplicates them, and cross-checks active/completed `.TODO/*.md` plans and `.frontier/LEARN_QUEUE.md` to tag each item `unadopted`, `in_plan`, or `in_queue`.
- [x] **system-diagnostics/scripts/transcript_auditor.py**, **system-diagnostics/scripts/transcript_claude.py**, and **system-diagnostics/scripts/transcript_list.py**: wire `transcript_proposals` into both Antigravity and Claude transcript parsers, attach `proposals` to `--json` output, and render concise `PROPOSALS` lines in markdown output when unadopted proposals are detected.
- [x] **frontier-architect/scripts/plan_cli_retro.py**, **frontier-architect/scripts/plan_telemetry.py**, and **frontier-architect/scripts/plan_scaffold.py**: add repeatable `--proposal "<desc>"` to `plan_engine.py retrospective`, persist `proposals` in `retrospectives.json`, and render `## Unadopted Proposals` in `LEARN_QUEUE.md` (extract a small helper module before editing `plan_scaffold.py` [343L] or `plan_telemetry.py` [314L] so all files stay < 350L).
- [x] **frontier-architect/references/retrospective-recipe.md**: add a mandatory Part 5 `Unadopted Agent Proposals (Not Yet in Any Plan)` compilation and triage step (`Promote to backlog plan` / `Add to LEARN_QUEUE` / `Dismiss`) so session proposals are surfaced to the user in every retrospective.
- [x] **system-diagnostics/tests/test_transcript_proposals.py** and **frontier-architect/tests/test_plan_retro_signals.py**: add unit tests with neutral synthetic fixtures covering Antigravity & Claude proposal extraction, plan/queue cross-checking (`unadopted` vs `in_plan` vs `in_queue`), `retrospective --proposal` persistence, and `LEARN_QUEUE.md` rendering.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_transcript_proposals.py system-diagnostics/tests/test_transcript_auditor.py frontier-architect/tests/test_plan_retro_signals.py`

## Milestone 2: CLI Ergonomics, Venv Parity, CWD Detection & Commit-Check Hardening (D3)

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/scripts/transcript_auditor.py**: accept optional positional `cids` (`nargs="*"`) merged with `--cids` so `diagnose.py transcript-audit <cid1> <cid2>` succeeds with or without `--cids`.
- [x] **frontier-architect/scripts/py.sh**: align with `system-diagnostics/scripts/py.sh` by checking `$PWD/.venv/bin/python` before `$VIRTUAL_ENV` and system Python so repo verifiers do not fall back to system Python when a local `.venv` exists.
- [x] **system-diagnostics/scripts/transcript_list.py** and **frontier-architect/scripts/plan_state.py**: detect when invoked from a non-git parent directory containing a single `skills/` git repo; emit an actionable warning (or resolve the child repo cleanly for `COMMITS` attribution and `--root`) instead of silently omitting `COMMITS` checks or crashing with `fatal: not a git repository`.
- [x] **system-diagnostics/scripts/retro_commit_check.py**: add `_check_conventional_prefix()` (flags mangled prefixes such as `eat(`), detect single-line collapsed `Verification: ... Plan-Milestone:` trailers, and normalize leading `skills/` path prefixes in `_check_verification`.
- [x] **frontier-architect/scripts/plan_commit_hint.py**: strip changed filenames/extensions from auto-generated commit subjects so the commit-hint generator never triggers `file-list-subject`.
- [x] **system-diagnostics/tests/test_retro_commit_check.py**, **system-diagnostics/tests/test_transcript_auditor.py**, and **frontier-architect/tests/test_plan_engine_fixes.py**: add unit tests covering positional CIDs, non-git parent CWD warning/resolution, conventional-prefix and collapsed-trailer detection, `skills/` verification normalization, and filename-stripped commit-hint subjects.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests system-diagnostics/tests/test_retro_commit_check.py system-diagnostics/tests/test_transcript_auditor.py frontier-architect/tests/test_plan_engine_fixes.py`

## Milestone 3: Vendored Connector Install, Contract Sync, Scanner Precision & Queue Hygiene (D2 + D4)

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/scripts/observation_cli_install.py** (extract a helper module if approaching 350L): add `--vendor` mode to `diagnose.py observations install` that vendors the stdlib `observation_*.py` runtime modules and `hud_*.js` assets into `<dest_pkg>/_diagnostics_vendor/{scripts,assets}/` with a provenance `README.md` and wires external-first -> vendored fallback bridge lookup.
- [ ] **system-diagnostics/references/observation-connector-contract.md** and **system-diagnostics/SKILL.md**: document `observations install --vendor` layout, placing a safe diagnostics redirect guard ahead of CMS redirect middlewares (such as Wagtail `RedirectMiddleware`), and avoiding `LOGGING["disable_existing_loggers"] = True` so one-time missing-engine warnings propagate.
- [ ] **system-diagnostics/scripts/cross_module_rules.py** (currently 342L — extract clock-domain helper before growing) and **system-diagnostics/scripts/shadow_prober.py**: refine `MIXED_CLOCK_DOMAIN` so independent wall-clock epoch serialization (`"ts": time.time()`) alongside monotonic elapsed arithmetic (`time.monotonic() - start`) is not flagged, and exempt or cleanly handle in-repo template compilation `exec()` in `tests/test_*.py` (updating `system-diagnostics/tests/test_connector_bridge_templates.py` if needed so `diagnose.py scan` reports zero false positives).
- [ ] **frontier-architect/scripts/plan_checks.py** and **frontier-architect/scripts/plan_scaffold.py**: replace the misleading `about 10 s` estimate for multi-minute `ci --checks` runs, tighten near-duplicate bullet pruning in `LEARN_QUEUE.md`, clear stale/duplicate entries in `.frontier/LEARN_QUEUE.md`, and resolve stale timeout trace `TRC-001`.
- [ ] **system-diagnostics/tests/test_observation_install_cli.py**, **system-diagnostics/tests/test_session3_bug_guards.py**, and **frontier-architect/tests/test_plan_digest.py**: add unit tests for `--vendor` install, `MIXED_CLOCK_DOMAIN` non-FP on epoch + monotonic uptime, template test `UNSAFE_EVAL_EXEC` non-FP, and `LEARN_QUEUE.md` dedup; log `plan_engine.py retro-history corrective --root .` entries, verify `diagnose.py leak-scan --all-files` clean, and run full `ci --fast`.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Scenario Combinations Matrix

| Scenario | Trigger / Input | Expected Behavior | Verifier |
| :--- | :--- | :--- | :--- |
| Unadopted proposal in chat | `Continuous Learning` bullet or `--flag` suggestion absent from `.TODO/*.md` & `LEARN_QUEUE.md` | Extracted as `unadopted` and surfaced in `transcript-audit` + retro triage | `test_transcript_proposals.py` |
| Already-planned proposal | Proposal matches `.TODO/*.md` slug/text | Tagged `in_plan` and excluded from unadopted noise | `test_transcript_proposals.py` |
| Positional CIDs | `diagnose.py transcript-audit <cid1> <cid2>` | Parses identically to `--cids <cid1> <cid2>` | `test_transcript_auditor.py` |
| Local `.venv` present | `frontier-architect/scripts/py.sh` invoked in repo with `.venv/` | Selects `$PWD/.venv/bin/python` before system Python | `test_plan_engine_fixes.py` |
| Non-git parent CWD | `transcript-audit` without `--workspace` or `plan_engine.py` without `--root` | Warns explicitly or resolves single child `skills/` repo instead of silently returning empty `COMMITS` | `test_retro_commit_check.py` |
| Mangled prefix or collapsed trailer | `eat(...)` or single-line `Verification: ... Plan-Milestone:` | Flagged by `retro_commit_check.py` | `test_retro_commit_check.py` |
| Auto-generated commit-hint subject | Modified files passed to `plan_commit_hint.py` | Filenames stripped so `file-list-subject` never triggers | `test_plan_engine_fixes.py` |
| Vendored connector install | `observations install --vendor --write` | Vendors stdlib modules + `hud_*.js` + provenance `README.md` | `test_observation_install_cli.py` |
| Epoch + monotonic in one function | Separate `"ts": time.time()` + `time.monotonic() - start` | `MIXED_CLOCK_DOMAIN` does not false-positive | `test_session3_bug_guards.py` |
| In-repo template test compilation | `test_connector_bridge_templates.py` compiles local template strings | Zero `UNSAFE_EVAL_EXEC` scan false positives | `diagnose.py scan` |
