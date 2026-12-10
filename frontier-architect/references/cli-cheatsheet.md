# Frontier Architect & System Diagnostics CLI Cheatsheet

Consult this quick-reference sheet during **Phase 1B (Diagnostics)** and **Phase 6 (Plan Execution & Milestone Sign-Off)** to avoid `--help` round-trips and quote-stripping errors on Windows PowerShell.

> `<config_dir>` = `%USERPROFILE%\.gemini\config` (Windows) or `~/.gemini/config` (POSIX). Always use the full quoted path when running from a product repo (relative `skills/...` only resolves inside `<config_dir>`). Note: `<config_dir>` itself is **not** a git repo—run `git -C "<config_dir>/skills" ...` when inspecting skill git state.

> **Launcher:** prefer `sh "<skill_dir>/scripts/py.sh" <script> ...` on POSIX or `& "<skill_dir>/scripts/py.cmd" <script> ...` on Windows PowerShell (`py.cmd` in `cmd.exe`); it resolves `$VIRTUAL_ENV` or the first Python 3.10+ (`py -3`, `python`, `python3`) and preserves exit codes.
> **Interpreter:** every `python` below means `<py>`, the first of `VIRTUAL_ENV`, `python3`, `python`, `py -3` that is Python 3.10+ (see [`claude-adapter.md`](./claude-adapter.md#python-interpreter-py)). Bare `python` can be Python 2 on macOS; `python3` may not exist (or may be a Microsoft Store stub) on Windows.

---

## 1. Plan Continuation Engine (`scripts/plan_engine.py`)

```bash
# Discover existing plans before exploring an unfamiliar repo
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" discover --root .

# Initialize or register a markdown plan (.TODO/<slug>.md, .plans/<slug>.md, or explicit path)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" init <plan_or_slug> --root .

# Link a child step plan to a Master Roadmap (when >=4 milestones or >=3 subsystems)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" init .TODO/step_1_<slug>.md --parent <master_slug> --milestone 1 --root .

# Inspect visual progress bar, active milestone, and verification baseline (omit <plan_or_slug> to auto-resolve .frontier/state.json)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" status [<plan_or_slug>] --root .

# Emit ONLY the active milestone's checklist items and verifiers (Zero-Token Slicer)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" next [<plan_or_slug>] --root .

# Run verification command (auto-normalizes leading .venv/bin/python on Windows, streams live, aborts at --timeout 180s [0 disables] with exit 124)
# If exit 124 shows active test progress in partial output, re-run slow suites with --timeout 600 (or --timeout 0); otherwise debug deadlocks / blocking I/O.
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" verify <plan_or_slug> --command "<test_cmd>" [--timeout 180] --root .

# Advance completed milestone (patches [ ] -> [x] in-place, records SHA or pending:<base_sha> if uncommitted edits exist, emits git commit snippet, warns if referenced OBS-NNN IDs remain active in .diagnostics/observation_catalog.json, and auto-syncs completed child -> parent master milestone unless --no-sync-parent)
# Never run git add/commit before advance or without user consent; run retrospective sequentially after advance (never in parallel).
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" advance <plan_or_slug> --milestone <N> --commit <sha> [--note|--evidence "<summary>"] [--no-sync-parent] --root .

# Log mandatory 4-Dimensional Retrospective telemetry (dual-writes to .frontier/state.json & retrospectives.json and auto-refreshes LEARNING_SCAFFOLD.md)
# Positional --tri maps to: token_efficiency, hypothesis_accuracy, tool_reliability, architectural_defense (or use named k=score pairs)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retrospective <plan_or_slug> \
  --milestone <N> --grade A --cid <conv_id> --steps <N> --retries <R> --tri "5,5,5,5" --hypotheses 1 \
  --went-well|--evidence "<what worked well>" --learn "<project rule>" --skill-learn "<skill/script lesson>" --tool-gap "<gap_or_none>" --escalate "none" --root .

# Append-only retrospective history ledger (.frontier/retro_history.jsonl), recurrence trends & persistent issue tracker (.frontier/retro_issues.json)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history trend [--window 5] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history show [--limit 10] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history issues [--status active|open|monitoring|regressed|closed|all] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history record --date YYYY-MM-DD --scope <slug> --cids <conv_id...> [--findings <tags...>] [--metrics <tag=val/total...>] [--audit-json <path>] [--notes "<summary>"] [--force] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history corrective --tag <tag> --action "<desc>" [--date YYYY-MM-DD] [--scope <slug>] [--commit <sha>] [--files <paths...>] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" retro-history close --tag <tag> [--note "<evidence>"] [--force] [--json] --root .

# Targeted Python unittest execution (enforces 180s --timeout guard against deadlocks/hangs)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" tests <modules...>

# Project-agnostic Mini-CI parity runner (auto-detects skills_monorepo, Python/Django, Node/Go/Rust/Flutter; respects .diagnostics/mini_ci.json: steps, requirements_files, editable_install, apt_packages, pip_packages, env, docker_image)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ci --path . --init [--force] [--dry-run]  # Scaffold .diagnostics/mini_ci.json from .github/workflows/*.yml & repo markers (--root aliases --path)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ci --path . --fast [--tests <targets...>] [--skip-lint] [--repeat N] [--stress] [--dry-run]  # --repeat stops on first failure; --stress = slow Chrome start + CPU burner; warns if host OS not in workflow os: matrix
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ci --path . --linux [--backend auto|wsl|docker] [--clean-snapshot] [--simulate-ci-chrome] [--stress] [--dry-run]

# Follow-up /app-debugger escalation linked to an active plan (auto-records followup_cids & refreshes LEARNING_SCAFFOLD.md; run transcript-audit last)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" debug-retro --plan <slug> --cid <conv_id> --symptom "<symptom>" --cause "<cause>" --status <verified|unconfirmed>

# Pre-test modularity & function-length audit (catches >40L functions and >N line overruns before unittest)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" audit --path <files...> --max-lines 350 --max-fn-lines 40

# Branch-vs-base regression audit (read-only; test delta in temp worktrees). branch defaults to HEAD, base to merge-base with main (commit/tag/branch/PR number/URL)
# Exit: 0 clean, 1 findings, 2 usage/ref error (e.g. gh unavailable for a PR base: pass a commit). Recipe: references/regress-audit-recipe.md
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" regress-audit [<branch>] [<base>] --root . [--test-cmd "<cmd>"] [--no-tests] [--timeout 900] [--json]

# Polyglot defect scan across one or multiple paths
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" scan --path <paths...>

# List active HUD observations, resolve with provenance, and confirm verified fixes (uses --path, NOT --root)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" observations list --path .
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" observations resolve --id <OBS-NNN> --resolution "<summary>" [--commit <sha>] [--plan <slug>] [--milestone M<N>] [--base-commit <sha>] --path .
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" observations confirm --id <OBS-NNN> [--note "<verification note>"] --path .

# Architecture, coupling & route/CLI map (supports single root or multiple subpaths)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" arch-map --path .

# End-of-plan digest: retro integrity, dual-axis /learn candidates, optional transcript backfill & LEARNING_SCAFFOLD.md (use --all for workspace LEARN_QUEUE.md)
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" digest <plan_or_slug> --cids <conv_id...> --backfill --write-scaffold --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" digest --all --backfill --write-scaffold --root .

# Deterministic transcript audit (steps, failures, repeated reads, corrections, parallel edits); --cids accepts 8-char prefixes or comma-separated IDs
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" transcript-audit --cids <conv_id...> [--json] [--brain-dir <dir>]

# Reconcile stale in_progress states, duplicate milestones, and uncheckboxed bullets
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" reconcile --root . [--apply]

# ONE plan = `status <slug>` (bare `status` also prints a hint when several plans exist). ALL plans = `plan-status` (aliases: `plans`, `portfolio`); pending = `--state in_progress` + `--state not_started`.
# Read-only portfolio overview: which plans are not_started / in_progress / completed (+ drift between ledger, **Status:** header and checkboxes)
# States: not_started, in_progress, completed, stale, unknown, artifact. JSON: {total, counts, drifted, plans:[{slug, kind, state, ledger, header, done, total, drift[], path}]}
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" plan-status --root . [--state in_progress] [--all] [--json] [--strict]

# `next` and `plan-doctor` also print warn-only advisories: TARGET REPO WARNING (target folder absent here, likely another repo), PLAN FORMAT WARNING (prose bullets inside a task list), PLAN LABEL WARNING (next milestone still labeled Deferred).
# Repair plan drift. Dry run by default; --fix applies one category (header-sync | classify | stale-ledger | checkbox | all) and writes an undo record to .frontier/doctor_backup/<run_id>/
# header-sync: **Status:** header (and in_progress ledger) follow the derived state · classify: artifact-named plans get kind=artifact and are closed · stale-ledger: ledger without plan file is closed · checkbox: unchecked boxes of completed plans are checked
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" plan-doctor --root . [--fix <category|all>] [--undo <run_id|latest>] [--json]

# Lookup historical plans, commit SHAs, and retrospective lessons
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" lookup "<keyword_or_sha>" --root .

# SPIKE ledger (.frontier/spikes/<slug>/; protocol: spike-protocol.md §5). Subcommands: init | list | status | verdict | promote
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" spike init <slug> --sra "<falsifiable assumption>" [--metric M] [--pass-threshold P] [--fail-threshold F] [--fixture X] [--decision-rule R] [--timebox-days N] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" spike verdict <slug> --result pass|fail|inconclusive [--measured M] [--evidence E] [--json] --root .
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" spike promote <slug> [--force] [--json] --root .   # scaffolds .TODO/<slug>_plan.md
python "<config_dir>/skills/frontier-architect/scripts/plan_engine.py" spike status [<slug>] [--json] --root .          # read-only; `spike list` likewise
# `expose` decision: no `spike-status` PATH shim. It passes Gates 1-3 but fails Gate 4's value test: `plan-status` (already exposed) and `repo-brief` surface the same SPIKE counts and stale warnings.
```

---

## 2. Browser UI, Layout & Multi-Statement JS Inspection (`diagnose.py ui` / `cdp_inspect.py`)

```bash
# Attach to active visible Chrome tab (--live) and audit DOM bounding boxes & overflow
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ui --url http://localhost:8000 --live --capture-runtime --audit-layout --selectors "#app,.card"

# Evaluate multi-statement JS in page context via --eval-file (captures console/JS exceptions by default; pass --no-capture-runtime to opt out)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ui --url http://localhost:8000 --live --capture-runtime --eval-file scratch/probe_dom.js

# Isolated headless inspection with screenshot capture
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" ui --url http://localhost:8000 --headless --capture-runtime --audit-layout --screenshot scratch/ui.jpg
```

---

## 3. Changelog Echo & Standalone Skill Packaging (`diagnose.py`)

```bash
# Record completed milestone in CHANGELOG.md (<=150L auto-archived) and emit git commit snippet
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" changelog add \
  --title "<Milestone Title>" --type feat --summary "<1-line summary>" --verify "<test_cmd>" --path .

# Generate a PR description from branch commits, CHANGELOG.md, and completed plans
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" changelog pr-description --base main --recent 5 --path .
#   Describe another ref and copy to clipboard: add `--branch <ref> --copy` (OS-agnostic; exit 1 if no clipboard tool)

# Suggested Commit for edits made outside `plan_engine advance` (retrospective follow-ups, unregistered work); read-only, never commits
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" commit-hint --root . --title "<imperative>" --verify "<cmd you ran>" [--plan .TODO/<file>.md] [--json]

# Expose CLIs on user PATH (inspect-only by default; never edits repo files, and only edits user PATH/shell profile when --add-path is passed)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" expose            # inspect shims + PATH status
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" expose --install [--bin-dir DIR] [--add-path] [--git-alias]
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" expose --uninstall
# Curated allowlist (4-gate policy: human workflow, read-only/dry-run default, collision-free name, tested+documented):
#   diagnose, pr-desc, mini-ci, arch-map, transcript-audit, plan-status, repo-brief, commit-hint, plan-doctor
#   (default ~/.local/bin; foreign files are never overwritten).
# Agents: when a user asks for `pr-description`, offer `expose --install` once, then run `pr-desc --copy`.

# Package standalone .skill archive (resolves SSOT shims into full scripts & strips tests/evals per /skill-creator)
python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" package-skill all --out dist/
```

---

## 4. Windows PowerShell Hygiene & Quoting Rules

- **No `rg`:** Never assume `rg` is installed on Windows; always use `git grep -n "<pattern>"` (in Git repos) or `Select-String -Pattern "<pattern>"`.
- **No `&&`:** PowerShell 5.1 rejects `&&`; chain commands cleanly with `; if ($LASTEXITCODE -ne 0) { throw "step failed" }`.
- **Virtualenv First:** In Python repositories containing `.venv\`, always run `.venv\Scripts\python.exe`, never bare system `python`.
- **Zero Fragile Quotes:** Never pass nested quotes inside `python -c "..."` or `--eval "..."` in PowerShell (PowerShell strips inner `"` before Python parses `argv`). Use `--eval-file <path>` or pipe a PowerShell single-quoted here-string (`@' ... '@ | python -`).
