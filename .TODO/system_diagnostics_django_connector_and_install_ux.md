# Implementation Plan: `system-diagnostics` Django Connector Adapter, 8 MiB Screenshot Cap & Guided Install UX

**Status:** Draft (Pending Approval)
**Slug:** `system_diagnostics_django_connector_and_install_ux`
**Target Repo:** Skills repository (`system-diagnostics/`)

---

## Goal & Empirical Gaps Addressed

Close three real gaps discovered while planning the `enterprise_website` observation connector:

1. **Missing Django Adapter (Docstring Drift):** `system-diagnostics/scripts/connector_scaffolder.py` documents `(FastAPI, Flask, Django, generic)`, but `TEMPLATES`, `ADAPTERS` (`connector_templates_obs.py`), and `trace_cli.py` `--scaffold` `choices` omit `"django"` and silently fall back to `"generic"`.
2. **64 KB Body Cap Truncates Screenshots:** `system-diagnostics/scripts/connector_templates_obs.py` sets `MAX_BODY_READ = 65537` for every route, truncating `POST /observations/{id}/screenshot`, which allows `8 * 1024 * 1024` bytes (8 MiB JSON body / 5 MiB image) in `observation_screenshots.py`.
3. **Unclear Connector Installation UX:** Users currently must remember `diagnose.py traces --scaffold <fw> --dest <dir> --with-observations`. Adding `diagnose.py observations install` with framework auto-detection gives one clear entry point that scaffolds the bridge (with `--with-observations`), prints exact mount / `.gitignore` / env-flag / `verify-connector` instructions, and stays non-destructive unless `--write` is passed (or prompts clearly).

### Non-Negotiable Invariants

- **Modularity Budgets:** Every file `< 350L` (soft) / `< 500L` (hard), functions `<= 40L`. Extract `observation_cli_install.py` rather than pushing `observation_cli.py` (currently `280L`) over `350L`.
- **No Unbuffered Remote Reads:** Loopback check must still gate reading `request.body` / `request.stream` on FastAPI, Flask, and Django adapters.
- **No Silent Fallback on Unknown Framework:** Keep `"generic"` explicit; add `"django"` as a first-class choice in `trace_cli.py`, `connector_scaffolder.py`, and `connector_templates_obs.py`.
- **Cross-Platform & Stdlib Only:** Pure Python standard library in all `system-diagnostics/scripts/` modules.

### Scenario Combinations Matrix

| Scenario | Input / Command | Expected Result |
| :--- | :--- | :--- |
| Scaffold Django bridge | `diagnose.py traces --scaffold django --dest project --with-observations` | Generates Django `@csrf_exempt` view + `urlpatterns` snippet + `DiagnosticWSGIMiddleware` helper |
| Screenshot body cap | `POST /observations/OBS-001/screenshot` (~2 MB base64 PNG) on generated FastAPI/Flask/Django adapters | Reads up to `8 MiB + 1` bytes (succeeds); normal `POST /observation` stays capped at `65537` bytes (`413` on 70 KB) |
| Auto-detect Django repo | `diagnose.py observations install --path <django_repo>` | Detects `manage.py` + `ROOT_URLCONF` package, prints exact dry-run install plan (`--write` generates bridge) |
| Auto-detect FastAPI/Flask | `diagnose.py observations install --path <app_repo>` | Detects framework from `pyproject.toml`/`requirements*.txt`/app files, prints exact setup & `verify-connector` command |
| Unknown / ambiguous repo | `diagnose.py observations install --path <empty_dir>` | Falls back clearly to `generic` and asks `--framework` override |
| `.gitignore` check | Repo missing `.diagnostics/` | Warns explicitly and prints the exact line to add (never mutates `.gitignore` silently unless asked) |

---

## Milestone 1: Route-Aware Body Cap (8 MiB Screenshots) & First-Class Django Adapter

**Active Execution Target.** Fixes the 64 KB screenshot truncation bug across generated adapters and closes the missing Django adapter gap in `trace_cli.py`, `connector_scaffolder.py`, and `connector_templates_obs.py`.

- [ ] **system-diagnostics/scripts/connector_templates_obs.py**: Add `MAX_SCREENSHOT_BODY_READ = 8 * 1024 * 1024 + 1` and a compact `_max_body_read(method, rel_path)` helper (`65537` default; `8 MiB + 1` for `POST /observations/{id}/screenshot`). Update `fastapi` and `flask` adapters to use it, and add the `django` adapter (`django_diagnostics_view`, `@csrf_exempt`, loopback-gated body read, `HttpResponse` with contract headers, helper `get_diagnostics_urlpatterns()` with no trailing slash).
- [ ] **system-diagnostics/scripts/connector_scaffolder.py**: Add `"django"` to `TEMPLATES` (integrating `init_diagnostic_tracer` + optional `DiagnosticWSGIMiddleware` helper) and update `cmd_traces_scaffold` quick-setup output for Django (`urls.py` placement before catch-all routes, `APPEND_SLASH` note, `.gitignore` `.diagnostics/` reminder).
- [ ] **system-diagnostics/scripts/trace_cli.py**: Add `"django"` to `--scaffold` argparse `choices`.
- [ ] **system-diagnostics/tests/test_connector_bridge_templates.py**: Add tests asserting `_max_body_read` returns `8 MiB + 1` only for `POST .../screenshot` and `65537` otherwise, and verifying generated `django` adapter handles `GET /health`, `POST /observation?dry_run=1`, non-loopback `403`, and header parity (mock-free pure contract test via minimal request stub).
- [ ] **system-diagnostics/tests/test_connector_scaffolder.py**: Verify `scaffold_connector(..., framework="django", with_observations=True)` produces valid Python syntax, includes `@csrf_exempt`, and prints Django setup instructions.
- [ ] **Verification**: Run `python "system-diagnostics/scripts/diagnose.py" audit --path system-diagnostics/scripts/connector_templates_obs.py system-diagnostics/scripts/connector_scaffolder.py system-diagnostics/scripts/trace_cli.py`, then `python -m unittest system-diagnostics/tests/test_connector_bridge_templates.py system-diagnostics/tests/test_connector_scaffolder.py system-diagnostics/tests/test_observation_bridge_routes.py`.

**Suggested Commit (Milestone 1):** `feat(system-diagnostics): add Django observation adapter and 8 MiB screenshot cap`

---

## Milestone 2: Guided `diagnose.py observations install` UX & Auto-Detection

*Deferred to Next Turn / Milestone.* Gives users and agents one discoverable, self-documenting command to install or inspect an observation connector in any repo.

- [ ] **system-diagnostics/scripts/observation_cli_install.py**: Create a focused CLI module (`< 220L`) implementing `observations install` with `--framework` (`auto|django|fastapi|flask|generic`), `--dest`, `--write` (default: dry-run preview printing exact diff/commands), `--force`, and `--json`. Auto-detects framework from `manage.py` + `settings`/`urls.py` (Django), `fastapi` imports/deps (FastAPI), `flask` imports/deps (Flask), else `generic`; checks `.gitignore` for `.diagnostics/`; detects existing `diagnostic_bridge.py` to avoid clobbering.
- [ ] **system-diagnostics/scripts/observation_cli.py**: Register `install` action and flags from `observation_cli_install` (keep `observation_cli.py` well under `350L`).
- [ ] **system-diagnostics/tests/test_observation_install_cli.py**: Add isolated temp-dir tests covering Django/FastAPI/Flask/generic auto-detection, dry-run (no files created), `--write` scaffolding, existing-file protection without `--force`, `.gitignore` missing warning, and `--json` output shape.
- [ ] **Verification**: Run `diagnose.py audit` on touched files and `python -m unittest system-diagnostics/tests/test_observation_install_cli.py`.

**Suggested Commit (Milestone 2):** `feat(system-diagnostics): add guided observations install command`

---

## Milestone 3: Docs Sync, Full Regression & Sign-Off

*Deferred to Next Turn / Milestone.* Brings reference documentation and skill instructions in sync with the new Django adapter, 8 MiB screenshot cap, and `observations install` command.

- [ ] **system-diagnostics/references/observation-connector-contract.md**: Add Django quick-setup block (including Wagtail/catch-all ordering, `@csrf_exempt`, no trailing slash) and document `diagnose.py observations install`.
- [ ] **system-diagnostics/references/observations.md**: Add a concise "Installing in a New App" section pointing to `observations install` and `verify-connector`.
- [ ] **system-diagnostics/SKILL.md**: Mention `diagnose.py observations install` and Django support in the observations workflow summary.
- [ ] **CHANGELOG.md**: Record milestone completion via `python "system-diagnostics/scripts/diagnose.py" changelog add`.
- [ ] **Full Verification**: Run `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"` and `diagnose.py audit` on every modified script.
