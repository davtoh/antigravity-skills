---
name: system-diagnostics
description: >-
  Centralized diagnostics engine for empirical browser UI layout inspection, Docker runtime/CPU audits, AST surface scanning, and automated virtualenv test runs. Make sure to use this skill whenever inspecting DOM bounding boxes, layout overflows, video/canvas element sizing, checking container CPU or host-vs-container file sync, discovering HTML element IDs and backend routes, or performing 3-tier empirical diagnostics before and after code changes across Windows, macOS, and Linux. Not for end-to-end bug fixing (use app-debugger) or architecture planning (use frontier-architect).
---

# System Diagnostics: Centralized Tool Engine & Unified CLI

> **Running under Claude Code?** Read [`references/claude-adapter.md`](./references/claude-adapter.md) first. `python skills/system-diagnostics/scripts/diagnose.py ...` below means `sh "<skill_dir>/scripts/py.sh" "<skill_dir>/scripts/diagnose.py" ...` (`<skill_dir>` = folder of this file; Windows PowerShell: `py.cmd`); `<appDataDir>/brain` is Antigravity only, Claude logs are read with `--vendor claude`.

**System Diagnostics** consolidates browser layout inspection, container runtime monitoring, AST surface analysis, polyglot defect scanning, transcript telemetry, and virtualenv test execution into a single zero-dependency CLI (`diagnose.py`).
For exhaustive per-subcommand flag permutations and internal script topology, read [`references/cli-reference.md`](./references/cli-reference.md).
For the HUD observation workflow (`observations`, `brief`, audit hand-off, privacy), read [`references/observations.md`](./references/observations.md).
For tracked runs (`runs`, `DIAGNOSE_QUIET=1`), `audit --only`, zero-input `commit-hint`, and the `ROUTER_BARE_DI_LOOKUP` / `HIDDEN_ATTR_SPECIFICITY_OVERRIDE` guards, read [`references/run-state-and-guards.md`](./references/run-state-and-guards.md).

---

## Core Capabilities

One line per subcommand; flags, defaults and long-form behavior are in [`references/cli-reference.md`](./references/cli-reference.md) (section 4 holds the full capability notes).

| Subcommand | Purpose |
| :--- | :--- |
| `ui` | Pure-Python CDP layout inspection: DOMRect, styles, overflow; `--live` (active Chrome tab, no silent headless fallback) or `--headless`; `--eval-file`, `--screenshot`, `--navigate`, `--viewports`, `--strict` |
| `container` | Docker CPU/mem/PIDs, `--sync-check` host-vs-container MD5, recent log tracebacks (`--lines`) |
| `surface` | Static scan of HTML IDs, modals, `window.*`, backend routes, CSS `!important`; `--verify`/`--strict` cross-checks fetch routes and IDs |
| `tests` | Auto-detected virtualenv test runner, `--timeout` guard (default 180 s, exit `124` on hang) |
| `all` | 3-tier audit (surface/tests, Docker, browser UI) reported as `VERIFIED`/`UNVERIFIED`/`SKIPPED` (Axiom 9) |
| `probe` | `list`, `run`, `new <name> --domain`, `save <src> <name>`; built-in `camera_hardware` |
| `audit` | Venv ruff/mypy, `--smells`, `--callable-smoke`, token-budget guard (top 5 per category), `--max-lines`, `--max-fn-lines`, `--only`, `--json`, `--strict` |
| `scan`, `scaffold-defect`, `resolve-defect`, `dismiss-defect` | Polyglot defect catalog (`.diagnostics/defect_catalog.json`) with Dual-Key IDs; Track A red test (`--branch`) or Track B brief (`--elevate`) |
| `changelog` | `add`, `migrate`, `show --recent N`, `status`, `pr-description`; bounded `CHANGELOG.md` |
| `transcript-audit` | Antigravity and Claude (`--vendor claude`) transcript failures, repeats, corrections, grade caps (`B`: `>=2` fails or `>60` steps; `C`: `>3`, `>140`, or `>100` w/ `>=2`) |
| `commit-hint`, `expose`, `debug-retro` | Commit message + `--commit <id>` after consent; PATH shims; post-debug retrospective |
| `runs` | Tracked background/long runs (`list`, `status <id>`, `tail <id> --lines N`) from `.diagnostics/runs/<id>/state.json` |
| `arch-map`, `traces`, `run`, `package-skill` | Code graph and `--symbol`/`--dependents` lookups; runtime trace catalogs; zero-code runner; standalone `.skill` bundler |
| `observations` / `brief` / `audit-brief` | HUD observation connector (`install` auto-detects Django/FastAPI/Flask/generic; `verify-connector`; `capture` CDP screenshots, 5-tier cascade), summary, and one-call audit baseline (`audit-brief`; `references/observations.md`) |
| `ci` | Project-agnostic mini-CI (`--checks`, `--fast`, `--jobs`, `--linux`, `--init`, `--repeat`, `--stress`); stack auto-detect or `.diagnostics/mini_ci.json` |
| `regress-audit` | Branch-vs-base regression audit (exit `0` clean, `1` findings, `2` error) |
| `leak-scan` | Client data guard: home paths, internal hosts, private terms (env `FRONTIER_PRIVATE_TERMS`, `.diagnostics/private_terms.txt`, `!term` allows) in `--all-files`, `--staged`, `--pending`, `--range a..b [--messages]`; reports `file:line` or `commit:<sha>` with rule `G<n>` or the private entry's location, never the private term itself; `ci --checks` and `commit-hint` refuse on a hit, `advance` prints no message; `--range A..B --rewrite-kit .diagnostics/<dir> [--branches b1,b2]` writes a guided history-scrub kit (drafts for `git filter-repo`, `run.sh` that rewrites a clone only) and `--check-kit <dir>` verifies the result; recipe and the GitHub old-SHA caveat in [`references/leak-scrub-recipe.md`](./references/leak-scrub-recipe.md) |

---

## Pre-Run Verification & Scenario Combinations Matrix

```bash
# Run the comprehensive diagnostic test suite (1,300+ unit & integration tests)
python -m unittest discover -s skills/system-diagnostics/tests -p "test_*.py"
```

*Commands below abbreviate `python skills/system-diagnostics/scripts/diagnose.py` as `diagnose.py`.*

| Real-World Scenario / Objective | Mode / Inputs | Key Parameters | Exact Runnable Command |
| :--- | :--- | :--- | :--- |
| **Quick 3-Tier Health Audit** | Dev server / repo | Auto-probes ports & containers | `diagnose.py all` |
| **Inspect Active Buggy Chrome Tab** | Live visible tab | Brings tab to front; fails loud unless fallback allowed | `diagnose.py ui --live --capture-runtime --audit-layout` |
| **Log Debug Retrospective** | Post-fix debug session | Records `DEBUG_RETRO.md`, `LEARNING_SCAFFOLD.md`, & `--- Turn-End Echo ---` (`--status verified\|unconfirmed\|escalated`, `--plan`, `--learn`, `--skill-learn`) | `diagnose.py debug-retro --symptom "..." --cause "..." --status verified --cid <cid>` |
| **Capture Headless Visual Proof** | Headless sandbox | Viewport render to file | `diagnose.py ui --screenshot scratch/bug.jpg` |
| **Inspect Target Selectors** | Specific elements | Measures bounding box & styles | `diagnose.py ui --selectors "#app,#main-canvas,video"` |
| **Hard Reload & Verify Post-Fix** | Fresh assets reload | Forces page refresh before audit | `diagnose.py ui --navigate --audit-layout` |
| **Verify Docker Container Sync** | Docker service | Compares host vs container MD5s | `diagnose.py container --sync-check app.py static/app.js` |
| **Scan Recent Container Tracebacks** | Docker service | Scans recent log lines for panic | `diagnose.py container --lines 100` |
| **Scan Surface for Broken IDs/Routes** | Source repository | Static AST scan without server | `diagnose.py surface --show-ids --show-routes` |
| **Verify Cross-Contract Surface Parity** | HTML/JS/Python repo | Fetch vs routes, `window.*`, IDs | `diagnose.py surface --verify --strict` |
| **Export Full Surface Inventory JSON** | Source repository | JSON contract baseline | `diagnose.py surface --json` |
| **Run Test Suite with Virtualenv** | Test suite | Auto-detects `.venv` & `180s --timeout` | `diagnose.py tests` |
| **Scaffold Mini-CI Config (`--init`)** | Any repo / workflows | Reads `.github/workflows/*.yml` & markers (`--force` to overwrite) | `diagnose.py ci --path . --init` |
| **Run Host Mini-CI Parity (`--fast`)** | Any repo / monorepo | Auto-detects stack (`--root` alias) or `.diagnostics/mini_ci.json` | `diagnose.py ci --path . --fast` |
| **Run Isolated Linux Mini-CI (`WSL`)** | Windows + WSL2 | Isolated `CLEAN_HOME`, `/mnt/...` path, hash-keyed venv | `diagnose.py ci --path . --linux` |
| **Run Isolated Linux Mini-CI (`Docker`)** | Docker / `--clean-snapshot` | Ephemeral container (`HOME=/tmp/mini_ci_home`) & clean copy | `diagnose.py ci --path . --linux --backend docker --clean-snapshot` |
| **List Registered Probes** | Probe registry | Discovers global & workspace probes | `diagnose.py probe list` |
| **Probe Camera Hardware & Locks** | Physical/virtual video | Probes backends, decoding & locks | `diagnose.py probe run camera_hardware` |
| **Scaffold New Domain Probe** | Missing domain | Generates protocol boilerplate | `diagnose.py probe new db_pool --domain database` |
| **Promote Scratch Script to Probe** | Verified scratch | Saves script to reusable registry | `diagnose.py probe save scratch/check_db.py db_pool` |
| **Static Defect & Type Audit** | Source repository | Runs venv ruff/mypy (top-5 capped) | `diagnose.py audit --path src/` |
| **Detect Platform Import Smells** | Source repository | Flags dynamic try..except ladders | `diagnose.py audit --smells` |
| **Callable Smoke & Init Check** | Source repository | Checks signatures & constructor TypeErrors | `diagnose.py audit --callable-smoke` |
| **Export Static Defect JSON** | Source repository | Full machine-readable audit report | `diagnose.py audit --json` |
| **Polyglot Latent Defect Scan** | Source repository | Scans Py, JS/TS, CSS, Dart across 1+ paths | `diagnose.py scan --path src/ tests/` |
| **Deep Scan with CSS & Extended AST** | Source repository | Full polyglot rules + specificity leaks | `diagnose.py scan --path src/ --deep` |
| **Audit Conversation Transcripts** | Brain logs | Steps, failures, parallel edits & subagent dupes | `diagnose.py transcript-audit --latest 1` |
| **Strict CI Defect Gate** | CI / Pre-commit | Returncode 1 if any defects found | `diagnose.py scan --strict` |
| **Unlock Tactical Defect (Test Synthesis)** | Quarantined defect | Generates Red repro in tests/quarantine/ | `diagnose.py scaffold-defect --id DEFECT-001` |
| **Unlock Tactical Defect + Micro-Branch** | Quarantined defect | Clean git checkout + Red repro test | `diagnose.py scaffold-defect --id DEFECT-001 --branch` |
| **Elevate Structural Defect to Architecture**| Quarantined defect | Emits brief for /frontier-architect | `diagnose.py scaffold-defect --id DEFECT-002 --elevate` |
| **Mark Defect Resolved in Catalog** | Verified fix | Updates status & resolution audit note | `diagnose.py resolve-defect --id DEFECT-001 --note "Fixed"` |
| **Dismiss False Positive or Risk** | Non-actionable item | Excludes from active count & strict gate | `diagnose.py dismiss-defect --id DEFECT-002 --reason "False positive"` |
| **Rescan & Prune Closed/Vanished Items** | Catalog cleanup | Drops closed/obsolete entries on scan | `diagnose.py scan --deep --prune` |
| **Record Milestone** | Any repo (auto-migrates legacy log) | `--title --type --summary --verify` | `diagnose.py changelog add --title "Worker Split" --type refactor --summary "SRP decomposition" --verify "pytest (45 passed)"` |
| **Auto-Migrate Oversized MIGRATION_LOG.md** | Legacy repo migration | `--path --max-lines 150` | `diagnose.py changelog migrate --path . --max-lines 150` |
| **Custom Source/Target Log Names** | Custom file override | `--source-log --target-log` | `diagnose.py changelog migrate --source-log HISTORY.md --target-log CHANGELOG.md` |
| **Check Changelog & Archive Health** | Status inspection | `--path` | `diagnose.py changelog status --path .` |
| **Read Recent 3 Milestones (On Demand)** | Bounded context lookup | `--recent 3` | `diagnose.py changelog show --recent 3` |
| **Generate PR Description** | Changelog, plans & git | `--base --plan --recent` | `diagnose.py changelog pr-description --base main --recent 5` |
| **Evaluate Multi-Statement JS in Page** | Live or headless CDP | `--eval-file <js_path>` | `diagnose.py ui --live --eval-file scratch/check_dom.js` |
| **Package Standalone `.skill` Bundle** | Distribution / `/skill-creator` | Resolves SSOT shims & strips `tests/` | `diagnose.py package-skill all --out dist/` |
| **Generate Compact Architecture Map** | Single root or multi-subpath | `--path <paths...> --symbol --dependents --json --full --include-tests --out` | `diagnose.py arch-map --path . --json` |
| **Branch-vs-Base Regression Audit** | Git branch vs base (detached worktrees) | `--test-cmd --no-tests --uncommitted --timeout --json` (exit `0` clean/info-only, `1` findings, `2` error; eval parity, contract diff, budget delta) | `diagnose.py regress-audit [<branch>] [<base>] --root . --json` |
| **One-Call Audit Baseline (`audit-brief`)** | Repo / optional `--pull URL` | Composes `brief`, `observations_by_kind`, `audit`, `plan_portfolio`; `--json`, `--run-probes`, `--skip-audit`; `UNAVAILABLE(reason)` = `[UNVERIFIED]` | `diagnose.py audit-brief --json` |
| **Install Observation Connector** | Django / FastAPI / Flask / generic | Auto-detects framework, checks `.gitignore`; dry-run by default (`--write`, `--vendor`, `--force`, `--framework`, `--dest`, `--url`, `--json`); `--vendor` bundles stdlib runtime + `hud_*.js` into `<dest>/_diagnostics_vendor/` (external-first fallback; place redirect guard ahead of CMS redirects, avoid `disable_existing_loggers: True`) | `diagnose.py observations install --path .` |
| **HUD on Strict Pages (extension)** | Chrome / Edge, Load unpacked | Builds the unpacked extension from the HUD assets (`--out`, `--json`) | `diagnose.py observations extension` |
| **Inspect Tracked Long Runs (`runs`)** | Interrupted / quiet run | `list`, `status <id>`, `tail <id> --lines N` (`.diagnostics/runs/<id>/`) | `diagnose.py runs list` |

---

## Windows Shell & Tooling Resilience

1. **PowerShell Script Policy Bypass**: Invoke Node/NPM CLI tools via `cmd /c npx -y <tool> ...` to bypass `npx.ps1` execution policy blocks.
2. **Codebase Grepping**: Prefer `git grep -n "<pattern>"` over `rg` unless `rg` is verified on `PATH`.
3. **Line Ending & File Editing Safety**: Preserve `CRLF/LF` line endings on Windows and avoid throwaway python patching scripts.
