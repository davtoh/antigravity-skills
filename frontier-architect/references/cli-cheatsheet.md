# Frontier Architect & System Diagnostics CLI Cheatsheet

One line per command; flags are the common ones. Exact flags: `<cmd> --help`. Long notes (timeouts, `advance`, `retrospective`, `plan-doctor`, `ci`, `expose`): [`system-diagnostics/references/cli-reference.md`](../../system-diagnostics/references/cli-reference.md) §3 and per-subcommand sections.

- **Launcher:** `sh "<skill_dir>/scripts/py.sh" <script> ...` (POSIX) or `& "<skill_dir>/scripts/py.cmd" <script> ...` (PowerShell). It checks `$VIRTUAL_ENV` first, then `py -3`, `python`, `python3` (3.10+), and preserves exit codes. Below, `PE` = `<py> "<skill_dir>/scripts/plan_engine.py"` and `DG` = `<py> "<system-diagnostics>/scripts/diagnose.py"`. See [`claude-adapter.md`](./claude-adapter.md#python-interpreter-py). Use full quoted paths from a product repo; `git -C "<config_dir>/skills"` for skill git state.

## 1. Plan engine (`PE`; all take `--root .`)

- `PE discover` — list existing plans.
- `PE init <plan_or_slug> [--parent <master> --milestone N]` — register a plan (child of a master roadmap with `--parent`).
- `PE status [<slug>]` — ONE plan (bare = active). `PE plan-status [--state S] [--all] [--json] [--strict]` (aliases `plans`, `portfolio`) — ALL plans.
- `PE next [<slug>]` — active milestone checklist, its verifier, and ready-to-run `verify`/`advance`/`retrospective` commands (no `--help` needed).
- `PE verify <slug> [--milestone N] [--command "<cmd>"] [--timeout 180]` — run the milestone's `Verifier:` line (default: active milestone; exit 124 on timeout) and record the result. `advance` writes that record into the commit: the command with `(exit 0)`, `FAILED (exit N)`, or `not run`.
- `PE advance <slug> --milestone N --commit <sha> [--note "<s>"] [--no-sync-parent]` — mark milestone done, emit commit snippet; never commit before it. Where the repo ships `system-diagnostics/`, it first runs `ci --checks` and prints the findings, and on the last milestone asks for `ci --fast` (tiers: [`AGENTS.md` §4](../../AGENTS.md#4-verification-commands)).
- `PE retrospective <slug> --milestone N --grade A --cid <id> --steps N --retries R --tri "5,5,5,5" --hypotheses 1 --went-well ... --went-wrong "<what>|none" --better "<improved approach>" --learn ... --skill-learn ... --tool-gap ...` — 4-D telemetry; run after `advance`, sequentially.
- `PE retro-history trend|show|issues|record|corrective|close` — ledger; `record --date YYYY-MM-DD --scope <slug> --cids <id...> [--findings ...] [--practices ...] [--metrics tag=val/total]`; `corrective --tag T --action "<d>"`; `retro-history close --tag T` (needs `clean_streak >= 2`; recurrences become `regressed`).
- `PE digest <slug> --cids <id...> --backfill --write-scaffold` / `digest --all ...` — end-of-plan digest.
- `PE reconcile [--apply]` — repair stale states. `PE plan-doctor [--fix header-sync|classify|stale-ledger|checkbox|all] [--undo <run_id|latest>] [--json]` — drift repair (dry run by default).
- `PE lookup "<keyword_or_sha>"` — historical plans, SHAs, lessons.
- `PE spike init <slug> --sra "<assumption>" [--metric --pass-threshold --fail-threshold --decision-rule --timebox-days]` · `spike verdict <slug> --result pass|fail|inconclusive` · `spike promote <slug>` · `spike status|list`.

## 2. Diagnostics (`DG`)

- `DG tests <modules...>` — unittest with 180s guard.
- `DG ci --path . --checks [--base <ref>]` (quick checks, about 10 s) · `--fast [--tests ...] [--skip-lint] [--repeat N] [--stress] [--dry-run]` · `ci --init [--force]` · `ci --linux [--backend auto|wsl|docker]`.
- `DG audit --path <files...> --max-lines 350 --max-fn-lines 40` — modularity audit before tests.
- `DG scan --path <paths...>` — polyglot defect scan.
- `DG arch-map --path . [--symbol N | --dependents F] [--json]` — architecture, symbols, reverse imports.
- `DG regress-audit [<branch>] [<base>] --root . [--test-cmd ...] [--no-tests] [--uncommitted] [--timeout 900] [--json]` — exit 0/1/2.
- `DG observations list|resolve|confirm --path .` (uses `--path`, not `--root`); `resolve --id OBS-NNN --resolution "<s>" [--commit --plan --milestone --base-commit]`; `confirm --id OBS-NNN [--note ...]`.
- `DG transcript-audit --cids <id...> [--json] [--brain-dir D]` — steps, failures, repeats (8-char prefixes ok).
- `DG debug-retro --plan <slug> --cid <id> --symptom "<s>" --cause "<c>" --status verified|unconfirmed`.
- `DG ui --url U --live|--headless [--capture-runtime] [--audit-layout] [--selectors "#a,.b"] [--eval-file F] [--screenshot F]` — browser inspection (use `--eval-file`, never nested quotes).

## 3. Changelog, commit hints, packaging (`DG`)

- `DG changelog add --title T --type feat --summary S --verify "<cmd>" --path .` — CHANGELOG entry plus commit snippet.
- `DG changelog pr-description --base main --recent 5 --path . [--branch R --copy]`.
- `DG commit-hint --root . --title "<imperative>" --verify "<cmd>" [--why "<reason>"] [--plan F] [--json]` — read-only Suggested Commit.
- `DG expose [--install [--bin-dir D] [--add-path] [--git-alias] | --uninstall]` — PATH shims; inspect-only by default.
- `DG package-skill all --out dist/` — standalone `.skill` archives.

## 4. PowerShell hygiene

- No `rg` (use `git grep -n` or `Select-String`); no `&&` on 5.1 (use `; if ($LASTEXITCODE -ne 0) { throw ... }`); prefer `.venv\Scripts\python.exe`; never nest quotes in `python -c`/`--eval` (use `--eval-file` or a here-string).
