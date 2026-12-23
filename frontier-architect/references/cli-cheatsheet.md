# Frontier Architect & System Diagnostics CLI Cheatsheet

One line/cmd; flags: `<cmd> --help`. Notes: [`cli-reference.md`](../../system-diagnostics/references/cli-reference.md) §3.

- **Launcher:** `sh "<skill_dir>/scripts/py.sh" <script>` (`py.cmd` on PS): `./.venv` (`py.sh`), `$VIRTUAL_ENV`, then a system Python (3.10+), then `/opt/homebrew/bin/python3` and `/usr/local/bin/python3`; preserves exit codes. In zsh, wrap the launcher in a function, `py(){ sh "<skill_dir>/scripts/py.sh" "$@"; }`: zsh does not word-split `$P`, so `P="sh .../py.sh"; $P` fails with "no such file". `<config_dir>` holds `skills/` (`~/.claude`). `PE` = `<py> "<skill_dir>/scripts/plan_engine.py"`, `DG` = `<py> "<system-diagnostics>/scripts/diagnose.py"` ([`claude-adapter.md`](./claude-adapter.md#python-interpreter-and-script-paths)). Quote paths; `git -C "<config_dir>/skills"` for skill state.

## 1. Plan engine (`PE`; all take `--root .`)

- `PE discover` — list existing plans.
- `PE init <plan_or_slug> [--parent <master> --milestone N]` — lint and register a plan.
- `PE init <backlog.md> --backlog --verify "<cmd>"` — one milestone per top-level `- [ ]` item.
- `PE status [<slug>]` — ONE plan (bare = active). `PE plan-status [--state S] [--all] [--json] [--strict]` (aliases `plans`, `portfolio`) — ALL plans.
- `PE next [<slug>]` — active milestone checklist, its verifier, and ready-to-run `verify`/`advance`/`retrospective` commands.
- `PE verify <slug> [--milestone N] [--command "<cmd>"] [--timeout S]` — run verifier (exit 124 timeout); `advance` embeds result.
- `PE advance <slug> --milestone N --commit <sha> [--note "<s>"] [--no-sync-parent]` — advance + emit commit (refused while `**Approval**` is unticked); never commit before it (`OBS` store: [`connector-integration.md`](./connector-integration.md)).
- `PE retrospective <slug> --milestone N --grade A --tri "5,5,5,5" --went-well ... --went-wrong "<what>|none"` — after `advance` (all flags: `cli-reference.md` §3).
- `PE retro-history trend|show|issues|record|corrective|close` — `record --date D --scope S --cids ... [--findings] [--practices] [--metrics tag=v/n]`; `corrective --tag T --action A`; `retro-history close --tag T` (`clean_streak >= 2`; recurrences -> `regressed`).
- `PE digest <slug> --cids <id...> --backfill --write-scaffold` / `digest --all ...`.
- `PE reconcile [--apply] [--json]` · `PE plan-doctor [--check [CAT]] [--fix [CAT]] [--undo <id|latest>] [--json]` (dry run by default; `header-sync|classify|stale-ledger|checkbox|unreachable-sha|all`).
- `PE compile-pending [--write [--init]] [--slug S] [--exclude-defect ID...] [--repos <path...>] [--json]` — gitignored pending state into `.TODO/<slug>.md` (dry-run by default; `--repos` is summary-only).
- `PE lookup "<keyword_or_sha>"` — historical plans, SHAs, lessons.
- `PE spike init <slug> --sra "<assumption>" [--metric --pass-threshold --fail-threshold --decision-rule --timebox-days]` · `spike verdict <slug> --result pass|fail|inconclusive` · `spike promote <slug>` · `spike status|list`.

## 2. Diagnostics (`DG`)

- `DG tests <modules...>` — unittest with 180s guard.
- `DG ci --path . --checks [--base <ref>]` · `--fast [--tests ...] [--skip-lint] [--repeat N] [--stress] [--dry-run]` · `ci --init [--force]` · `ci --linux [--backend auto|wsl|docker]`.
- `DG audit --path <files...> [--only smells|ruff|mypy] [--stage-timeout 120] --max-lines 350 --max-fn-lines 40`.
- `DG scan --path <paths...>` — polyglot scan.
- `DG leak-scan --root . [--all-files|--staged|--pending|--range A..B] [--messages|--net] [--rewrite-kit DIR [--branches B] | --check-kit DIR] [--json]` (0/1/2).
- `DG runs [--root .] [--json] list|status <id>|tail <id> [--lines N]`.
- `DG arch-map --path . [--symbol N | --dependents F] [--json]`.
- `DG regress-audit [<branch>] [<base>] --root . [--test-cmd ...] [--no-tests] [--uncommitted] [--timeout 900] [--json]` (0/1/2).
- `DG observations list|show|add|triage|resolve|confirm|dismiss|pull|verify-connector|capture|request-capture --path .` (`--path`, not `--root`); `add --kind K --source human|agent [--cid C]`; `resolve --id OBS-NNN --resolution S [--commit --plan --milestone --task --base-commit]`; `confirm --id OBS-NNN [--note N]`.
- `DG transcript-audit --cids <id...> [--json] [--brain-dir D]`.
- `DG debug-retro --plan <slug> --cid <id> --symptom S --cause C --status verified|unconfirmed`.
- `DG ui --url U --live|--headless [--capture-runtime] [--audit-layout] [--selectors "#a,.b"] [--eval-file F] [--screenshot F]`.

## 3. Changelog, hints, packaging (`DG`)

- `DG changelog add --title T --type feat --summary S --verify "<cmd>" --path .`.
- `DG changelog pr-description --base main --recent 5 --path . [--branch R --copy]`.
- `DG commit-hint --root . --title T --verify "<cmd>" [--why W] [--plan F] [--json]`.
- `DG expose [--install [--bin-dir D] [--add-path] [--git-alias] | --uninstall]`.
- `DG package-skill all --out dist/`.

## 4. PowerShell hygiene

- No `rg` (`git grep -n`/`Select-String`); no `&&` on 5.1 (`; if ($LASTEXITCODE -ne 0) { throw ... }`); prefer `.venv\Scripts\python.exe`; never nest quotes in `python -c`/`--eval` (`--eval-file`/here-string).
