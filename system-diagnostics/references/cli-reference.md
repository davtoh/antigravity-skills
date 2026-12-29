# System Diagnostics (`diagnose.py`) — Complete CLI Flag Reference & Architecture

> **Claude Code:** Antigravity tool names and `python skills/<skill>/...` paths here are mapped in [`claude-adapter.md`](./claude-adapter.md); the behavior is unchanged.

Consult this reference when you need exhaustive per-subcommand flag permutations or the internal script/test topology of `skills/system-diagnostics/`.

---

## 1. Per-Subcommand Flag Reference

### Subcommand: `ui`
```bash
python skills/system-diagnostics/scripts/diagnose.py ui [OPTIONS]
```
- `--url <URL>`: Target URL. If omitted, auto-probes local dev ports (`8000`, `3000`, `5000`, `8080`, `5173`, `4200`).
- `--live`: Attaches to user's active visible Chrome tab via `DevToolsActivePort`.
- `--headless`: Runs in isolated, auto-cleaned temporary headless Chrome (default).
- `--list-tabs`: Lists open tabs in the live browser and exits.
- `--audit-layout`: Scans DOM for bounding box (`DOMRect`) overflows, horizontal scrolling, and `<video>`/`<img>`/`<canvas>` layout issues.
- `--selectors <CSS>`: Comma-separated CSS selectors to measure (e.g. `'#video-player,.control-bar'`).
- `--screenshot <PATH>`: Saves a JPEG viewport screenshot.
- `--navigate`: Forces a page refresh before measuring.
- `--eval <JS>`: Evaluates arbitrary JavaScript expression in page context.
- `--eval-file <PATH>`: Reads UTF-8 JavaScript from a file (or `-` for stdin) and evaluates in page context (avoids Windows PowerShell quote-stripping).
- `--click <SELECTOR>`: Clicks an element before measuring.
- `--window-size <WxH>`: Headless viewport dimensions (default: `1440x900`).
- `--viewports <LIST>`: Comma-separated viewports for multi-viewport `--audit-layout` sweeps (e.g. `'960x720,1280x800,1920x1080'`).
- `--wait <SEC>`: Maximum post-load/click settle wait in seconds (default: `1.5`).
- `--stability-ms <MS>`: Early-exit layout stability window in milliseconds (default: `0`).
- `--connect-timeout <SEC>`: Live CDP handshake timeout in seconds (default: `30.0`).
- `--port <PORT>`: Debugging port override (in `--live` mode, connects via `http://127.0.0.1:<PORT>/json/version` instead of `DevToolsActivePort`; in `--headless` mode, binds Chrome's debugging port; `0` = OS-assigned free port).
- `--strict`: Exits with code `1` if `--audit-layout` reports layout overflow warnings, layout jitter warnings, or horizontal window scroll (uncaught JS exceptions exit `3` when `--capture-runtime` or `--eval`/`--eval-file` is active).
- `--no-fallback-headless`: Fails immediately if live Chrome is unreachable instead of falling back to headless (automatically enforced with `--live` unless `--allow-headless-fallback` is set).
- `--allow-headless-fallback`: Permits silent fallback to headless Chrome if `--live` fails.
- `--capture-runtime` / `--no-capture-runtime`: Captures console errors, uncaught JS exceptions, HTTP $\ge 400$ / WebSocket errors, and `localStorage` state (default ON when `--eval` or `--eval-file` is set; pass `--no-capture-runtime` to opt out).

### Subcommand: `container`
```bash
python skills/system-diagnostics/scripts/diagnose.py container [OPTIONS]
```
- `--container <NAME>`: Target container name. If omitted, auto-detects from active `docker ps`.
- `--workdir <PATH>`: Container working directory prefix (default: `/app`).
- `--sync-check <FILES...>`: Relative host files to compare against `<workdir>/<file>` MD5 checksums.
- `--lines <N>`: Recent log lines to scan for unhandled exceptions (default: `150`).

### Subcommand: `surface`
```bash
python skills/system-diagnostics/scripts/diagnose.py surface [OPTIONS]
```
- `--path <DIR>`: Workspace directory to scan (default: current directory).
- `--show-ids`: Prints all discovered HTML element IDs and interactive controls.
- `--show-globals`: Prints all discovered `window.*` global exports in JavaScript/TypeScript.
- `--show-routes`: Prints all discovered backend Python routes.
- `--verify`: Cross-verifies JS `fetch()` paths vs routes, `window.*` reader/writer symmetry, and JS IDs vs HTML IDs.
- `--include-tests`: Includes `tests/` files during `--verify` cross-contract scanning (excluded by default).
- `--strict`: Exits `1` if `--verify` detects mismatches.
- `--json`: Outputs structured JSON for automated contracts.

### Subcommand: `tests`
```bash
python skills/system-diagnostics/scripts/diagnose.py tests [--path <DIR>] [--timeout 180] [ARGS...]
```
- `--path <DIR>`: Workspace root to scan for `.venv` (default: current directory).
- `--timeout <SEC>`: Max seconds before aborting a hung suite (default: `180`; `0` disables; exits with code `124`).
- `[ARGS...]`: Arguments forwarded to `python -m unittest` (default: `discover -s tests -p "test_*.py"`).

### Subcommand: `all`
```bash
python skills/system-diagnostics/scripts/diagnose.py all [OPTIONS]
```
- `--path <DIR>`: Workspace directory (default: current directory).
- `--url <URL>`: Explicit dev server URL.
- `--container <NAME>`: Explicit Docker container name.
- `--wait <SEC>`: Wait seconds forwarded to Tier 3 browser layout audit (default: `1.5`).
- `--strict`: Exits with return code `1` if any tier fails.

### Subcommand: `probe`
```bash
python skills/system-diagnostics/scripts/diagnose.py probe {list,run,new,save} [OPTIONS]
```
- `list [--path <DIR>] [--json]`: Discovers and prints all registered probes across global and workspace registries.
- `run <NAME_OR_PATH> [ARGS...] [--timeout 60] [--path <DIR>] [--json]`: Executes a probe in an isolated subprocess with performance timing.
- `new <NAME> [--domain <DOMAIN>] [--path <DIR>]`: Scaffolds a new probe boilerplate in `.diagnostics/probes/<name>.py`.
- `save <SOURCE_PATH> <NAME> [--workspace] [--path <DIR>]`: Promotes a verified scratch script into the reusable probe registry.

### Subcommand: `audit`
```bash
python skills/system-diagnostics/scripts/diagnose.py audit [OPTIONS]
```
- `--path <PATHS...>`: Target root directory/directories or files to audit (default: current directory). In a git repository, files that git ignores are neither read nor imported (`mypy` older than 1.16 still reads them); name an ignored folder or file here to audit it.
- `--typecheck`: Runs virtualenv-detected static type checkers (`ruff`, `mypy`) (runs by default when no stage flag is passed).
- `--no-typecheck`: Skips typecheckers.
- `--smells`: Scans for dynamic platform import ladders (`try...except ImportError`) and recommends static guards.
- `--callable-smoke`: Runs AST and signature checks, testing class instantiability to catch initialization `TypeErrors`.
- `--only {smells,ruff,mypy}`: Runs a single audit stage only.
- `--stage-timeout <SEC>`: Per-stage timeout in seconds (default: `120`).
- `--max-lines <N>`: Overrides the soft file line budget ceiling (default: `350`).
- `--max-fn-lines <N>`: Overrides the function line budget ceiling (default: `40`).
- `--json`: Outputs structured JSON report.
- `--strict`: Exits with return code `1` if any defects or smells are detected.

### Subcommand: `scan`
```bash
python skills/system-diagnostics/scripts/diagnose.py scan [OPTIONS]
```
- `--path <PATHS...>`: One or more files/directories to scan across Python, JS/TS, CSS, and Dart (default: current directory).
- `--deep` / `--all`: Scans extended rules (CSS `!important` specificity overruns, unbounded container growth, blocking loops).
- `--prune`: Purges closed (`resolved`/`dismissed`) or vanished defects from the catalog during scan reconciliation.
- `--json`: Outputs machine-readable catalog JSON to stdout.
- `--strict`: Exits with return code `1` if any active (`quarantined`/`scaffolded`/`elevated`) defects are detected.

### Subcommand: `scaffold-defect`, `resolve-defect`, & `dismiss-defect`
```bash
python skills/system-diagnostics/scripts/diagnose.py scaffold-defect --id <ID_OR_FP> [--path <DIR>] [--branch] [--fix] [--elevate] [--json]
python skills/system-diagnostics/scripts/diagnose.py resolve-defect --id <ID_FP_OR_RULE> [--path <DIR>] [--note "<TEXT>"] [--json]
python skills/system-diagnostics/scripts/diagnose.py dismiss-defect --id <ID_FP_OR_RULE> [--path <DIR>] [--reason "<TEXT>"] [--json]
```
- `--id <ID_FP_OR_RULE>`: Sequential ID (`DEFECT-001`), fingerprint (`DEF-MUTABLE-8749e9`), or comma-separated IDs/rules (for `resolve-defect` / `dismiss-defect`).
- `--path <DIR>`: Target project workspace directory (default: current directory).
- `--branch`: Pre-flight checks git status (ignoring `.diagnostics/` and `.refactor/`). If clean, checks out micro-branch `fix/<defect_id>`; if dirty, prints a safety notice and proceeds in-place.
- `--fix` / `--elevate`: Forces Track A tactical test generation (`tests/quarantine/test_<id>.py`) or Track B architectural elevation brief.
- `--note` / `--reason`: Audit note persisted in the `Resolved & Dismissed History` table.
- `--json`: Emits machine-readable JSON output.

### Subcommand: `changelog`
```bash
python skills/system-diagnostics/scripts/diagnose.py changelog {add,migrate,show,status,pr-description} [OPTIONS]
```
- `add --title "<T>" --type <TYPE> --summary "<S>" [--files <FILES...>] [--verify "<V>"] [--path <DIR>] [--max-lines 150] [--no-commit-hint]`: Appends a sanitized milestone entry to `CHANGELOG.md`, auto-migrates any legacy `MIGRATION_LOG.md`, shards overflow into `.changelogs/`, and points at `commit-hint` for the commit (not with `--plan`, where `advance` prints the message; pass `--no-commit-hint` to suppress). It never prints a `git commit` command.
- `migrate [--path <DIR>] [--source-log <NAME>] [--target-log <NAME>] [--max-lines 150]`: Migrates and shards an oversized legacy log into `CHANGELOG.md`.
- `show [--path <DIR>] [--recent 3] [--json]` / `status [--path <DIR>] [--max-lines 150] [--json]`: Reads recent entries or inspects line/shard status.
- `pr-description [--path <DIR>] [--base <REF>] [--plan <SLUG>] [--recent 5] [--json]`: Generates a structured Markdown PR description from `CHANGELOG.md`/`.changelogs/`, `.TODO/<plan>.md` milestones, and `git log`/`diff --stat`.

### Subcommand: `transcript-audit`
```bash
python skills/system-diagnostics/scripts/diagnose.py transcript-audit [--cids <IDs...>] [--latest <N>] [--min-steps <N>] [--brain-dir <DIR>] [--workspace <DIR>] [--repos <DIR...>] [--vendor {auto,gemini,claude}] [--list] [--plan <SLUG>] [--json]
```
- `--cids <IDs...>`: Full UUIDs, 8-char prefixes, or comma-separated IDs from `<appDataDir>/brain`.
- `--latest <N>` / `--min-steps <N>`: Audits the `N` most recent substantive conversations (prefers `>= 6` steps).
- `--brain-dir <DIR>`: Overrides brain directory (or set `AGY_BRAIN_DIR`).
- `--workspace <DIR>`: Filters recent conversations to those matching the given workspace path. When `<DIR>` is a non-git parent holding `skills/.git` (even alongside sibling git repos such as `rules/.git`), commit checks resolve to `skills/` with a stderr warning.
- `--repos <DIR...>`: Checks commits across multiple git repositories (relative paths resolve against `--workspace`), deduplicating aliases and tagging multi-repo findings with `repo` in JSON and `[<repo>]` in Markdown output.
- `--json`: Emits structured JSON reporting `steps`, `planner_turns`, `total_failures`, `- FAIL`, `- REPEAT`, `- CORRECTION`, `- REDIRECT` workflow/model switches, `schedule_while_subagent`, `parallel_same_file_edits`, `subagent_overlap_reads`, `has_debug_retro` (detecting unescalated thrashing when `>= 4` failures accumulate without `/app-debugger` or `debug-retro`), and failure/step-based `suggested_grade_cap` matching the `plan_digest` (`plan_retro_integrity._grade_cap`) rubric (`>= 2` failures or `> 60` steps caps at `B`; `> 3` failures, `> 140` steps, or `> 100` steps with `>= 2` failures caps at `C`).
- **Commits made during the sessions** (author date within 30 minutes after a step, or later when the session advanced its `Plan-Milestone`; run from the repo root or pass `--workspace`) are checked by `retro_commit_check.py`, read-only: `plan-missing`, `todo-deleted`, `file-list-body`, `file-list-subject`, `conventional-prefix`, `collapsed-trailer`, `verification-failed`, `verification-unrecorded`, `milestone-unfinished`, `ledger-redundant`. Shown as `- COMMITS` lines, or `commit_check` in `--json`; absent when no commit matched.

### Subcommand: `perf`
```bash
python "<skill_dir>/scripts/diagnose.py" perf {sample-stacks,db-audit} [--interval-ms <MS>] [--samples <N>] [--db <SQLITE>] [--query "<SELECT>"]... [--queries-file <FILE>] [--json]
```
- `sample-stacks` samples thread stacks; `db-audit` runs `EXPLAIN` on the given queries. Workflow: [`observations.md`](./observations.md).

### Subcommand: `debug-retro`
```bash
python skills/system-diagnostics/scripts/diagnose.py debug-retro --symptom "<S>" --cause "<C>" [--status {verified,unconfirmed,escalated}] [--cid <CID>] [--baseline-commit <SHA>] [--plan <SLUG>] [--path <DIR>] [--brain-dir <DIR>] [--learn "<L>"] [--skill-learn "<SL>"]
```
- Records a post-debug retrospective in `.frontier/DEBUG_RETRO.md` (or `.diagnostics/DEBUG_RETRO.md`), updates `.diagnostics/LEARNING_SCAFFOLD.md` and `LEARN_QUEUE.md`, auto-records `followup_cids` and backfills `.frontier/plans/<slug>/LEARNING_SCAFFOLD.md` when `--plan <SLUG>` is given, and prints `--- Turn-End Echo ---`.

### Subcommands: `arch-map`, `traces`, `run`, & `package-skill`
```bash
python skills/system-diagnostics/scripts/diagnose.py arch-map [--path <PATHS...>] [--symbol <NAME> | --dependents <FILE>] [--include-tests] [--json] [--full] [--out <FILE>]
python skills/system-diagnostics/scripts/diagnose.py traces [list|show|resolve] [--id <TRC_ID>] [--note "<TEXT>"] [--path <DIR>] [--recent <N>] [--clear] [--scaffold {fastapi,flask,django,generic} [--with-observations]] [--dest <DIR>] [--json]
python skills/system-diagnostics/scripts/diagnose.py run <COMMAND...>
python skills/system-diagnostics/scripts/diagnose.py package-skill [<SKILL_OR_ALL>] [--out <DIR>]
```

---

### Subcommand: `audit-brief`
```bash
python "<skill_dir>/scripts/diagnose.py" audit-brief [--path <DIR>] [--run-probes] [--pull URL] [--skip-audit] [--json]
```
- One-call baseline for `/frontier-architect audit` composing `brief`, `observations_by_kind`, `audit` summary, and `plan_portfolio` (`--path`/`--root`, `--run-probes`, `--pull URL`, `--skip-audit`, `--json`; schema: [`audit-brief.schema.json`](./audit-brief.schema.json)). Failing or skipped sources emit `UNAVAILABLE(reason)` / `[UNVERIFIED]` and are never reported as passes. An audit with findings is `ok` and counts them by type; linters that did not run or finish are named on an `UNVERIFIED` line (`data.not_run`).

### Subcommand: `leak-scan`
```bash
python "<skill_dir>/scripts/diagnose.py" leak-scan [--root <DIR>] [--all-files | --staged | --pending | --range A..B] [OPTIONS]
```
- `--root` / `--path <DIR>`: Repository root (default: `.`).
- `--all-files` (default) / `--staged` / `--pending` / `--range A..B`: Scan tracked files + path names, staged index additions, uncommitted diff + untracked files + path names + pending `GIT_AUTHOR_*`/`GIT_COMMITTER_*` identity env vars, or per-commit added lines + commit subjects/bodies + author/committer identities. A merge commit reports only the lines none of its parents has (conflict resolutions, edits made in the merge).
- `--messages`: With `--range`, scan only commit messages. `--net`: With `--range`, scan the net diff rather than each commit's added lines.
- `--message-file <PATH>`: Also scan a drafted commit message (`-` reads stdin).
- `--rewrite-kit <DIR>` (must be under `.diagnostics/`) `[--branches B1,B2]`: Generate a guided scrub kit (`leaks.txt`, longest-first `replacements.txt`, `mailmap`, `run.sh`, and stdlib Python runner fallback); omits `--branches` to resolve the current branch from `HEAD`. Refuses range merges unless resolved.
- `--check-kit <DIR>` `[--clone <PATH>]`: Verify the rewritten clone (branch commit counts, tip tree equality, zero-hit per-commit scan, and `git am` replay of generated patches).
- `--json`: Emits structured JSON. Exit `0` clean, `1` leak hit, `2` error. Private terms live only in `FRONTIER_PRIVATE_TERMS` or git-ignored `.diagnostics/private_terms.txt` (`!term` allow entries); never printed.

### Subcommand: `runs`
```bash
python "<skill_dir>/scripts/diagnose.py" runs [--root <DIR>] [--json] {list,status,tail} ...
```
- Inspects tracked long/quiet runs recorded under `.diagnostics/runs/<id>/state.json` and `output.log` (set `DIAGNOSE_QUIET=1` to route output to `output.log`).
- `list`: Lists runs, newest first. `status <id>`: Shows `state.json`. `tail <id> [--lines N]`: Prints the tail of `output.log`.

### Subcommand: `commit-hint`
```bash
python "<skill_dir>/scripts/diagnose.py" commit-hint [--root <DIR>] [--plan <P>] [--title "<T>"] [--why "<W>"] [--verify "<V>"] [--commit <ID>] [--trailer "<K: V>"]... [--for human|agent] [--yes] [--message-only] [--copy] [--no-regress] [--debug] [--json]
```
- Builds the commit message for a dirty tree. Agent layout (`--for agent`, or detected from `CLAUDECODE` / `FRONTIER_AGENT=1` / no terminal): the message, `files: N (k new: ...)`, `commit: commit-hint --commit <id>`. Human layout: the same message, then `Commit N files with this message? [y/e/N]` (`e` opens the editor prefilled).
- `--commit <id>`: commits the hint shown with that id; with an empty index it stages exactly the listed paths first. Refuses with a fresh hint when the message, a listed path or its contents changed; also on a placeholder title, a leak-scan hit, a merge/rebase in progress or a clean tree. Git hook failures pass through with git's exit code.
- After `plan_engine advance`, its saved message is reused: `--why` and `--verify` replace only their own lines; `--title` replaces only the subject description and keeps `[M<i>/<n>]`, the body and `Plan-Milestone:`; only another `--plan` starts a new message. (A message saved by `plan_engine init` has no `Plan-Milestone:`, so there `--title` also starts a new one.) The type and scope are always inferred: a `fix:` or `docs(x):` typed at the start of `--title` is dropped.
- `--trailer`: repeatable, added after the id check and leak-scanned (harness attribution such as `Co-Authored-By`). Agents follow the commit contract in `AGENTS.md` §5 and run `--commit` only after the user said yes.
- `--message-only`: Prints only the commit message text. No output ever contains a `git commit -F` heredoc.
- `--copy`: Copies only the commit message text to the OS clipboard.
- When skill docs or workflows changed, their contract tests run too (the ones of `ci --checks`); a failure is a warning on stderr and in `contract_tests` / `contract_failures`.
- `--no-regress`: Skips the `regress-audit` gate and those contract tests. `--debug`: Flags this session as debugging for the `debug-retro` closeout reminder. `--json`: Emits structured JSON. Refuses on `leak-scan` hits.

### Subcommand: `ci`
```bash
python "<skill_dir>/scripts/diagnose.py" ci [--path <DIR>] [--fast | --checks | --linux] [--jobs <N>] [OPTIONS]
```
- `--path` / `--root <DIR>`: Target repository root (default: `.`).
- `--fast`: Run checks then test suites on host virtualenv Python (default); writes `.diagnostics/ci_full.json` in this repo. The checks always run; when the last full pass had the same code, Python, Chrome, Node and suites and nothing flaky, the suites do not run again and that run is named (`REUSED`). `--force` runs them. When checks fail, the last line names them (`[mini-ci] FAILED checks: ...`).
- `--checks`: Run only quick checks (validator, record checks, `leak-scan`, line endings against `.gitattributes`, `plan-doctor --check`, `regress-audit --no-tests --uncommitted`), plus the fast contract tests when their inputs differ from the base: skill evals and token baseline for `SKILL.md`, `references/`, `evals/`; workflow parity for `.github/workflows/`.
- `--jobs <N>`: Test files run at a time in the unittest suites (default: half the CPU cores in a skills repo, else 1; at most 4 files that start Chrome). A failed file runs again alone; if it passes it is reported as `FLAKY` and the run passes. Failed logs: `.diagnostics/ci_parts/<run>/`. The slowest files of the last run start first (`.diagnostics/ci_times.json`). Ends with a `[mini-ci] TOTAL:` line and, in this repo, the total time with a warning over the target. `--repeat` and `--stress` never retry.
- `--base <REF>`: Base ref for `regress-audit` (e.g. stacked PR parent branch; default: merge-base with `main` / `origin/main`).
- `--linux [--backend {auto,wsl,docker}] [--wsl-distro D] [--docker-image IMG] [--clean-snapshot]`: Run inside isolated Linux environment.
- `--tests <PATHS...>`: Run targeted test files/dirs directly. `--skip-lint`: Skip `ruff`. `--simulate-ci-chrome`: Set headless CI Chrome env vars.
- `--repeat <N>` / `--stress`: Repeat N times (stop on first failure) / slow Chrome start + CPU burner for flake detection.
- `--dry-run`: Print commands without executing. `--init [--force]`: Scaffold `.diagnostics/mini_ci.json` from workflows/markers.

### Subcommand: `expose`
```bash
python "<skill_dir>/scripts/diagnose.py" expose [--bin-dir <DIR>] [--install | --uninstall] [--add-path] [--git-alias] [--json]
```
- Default is inspect-only. Installs/removes marker-tagged allowlist shims in `--bin-dir` (default `$EXPOSE_BIN_DIR` or `~/.local/bin`); never overwrites foreign files or edits repo files.
- `--add-path`: Adds `--bin-dir` to user PATH (Windows registry or POSIX shell profile).
- `--git-alias`: Also configures global git aliases (`pr-desc`, `plan-status`, `repo-brief`, `commit-hint`).

### Subcommand: `regress-audit`
```bash
python "<skill_dir>/scripts/diagnose.py" regress-audit [<branch>] [<base>] [--root <DIR>] [--test-cmd "<CMD>"] [--no-tests] [--uncommitted] [--timeout 900] [--json]
python "<skill_dir>/scripts/diagnose.py" regress-audit --due [--root <DIR>] [--json]
```
- `--due`: Only prints `due: ...` or `not due: ...` (exit `0` either way, `2` ref error): did skill code (`SKILL.md`, `scripts/`, `assets/`) change since this branch's last full audit, uncommitted files included? A full audit is the checked-out branch against its default base with tests; it is recorded in `.diagnostics/regress_audit.json`. File contents are compared, so a rebase does not make it due.
- `<branch>`: Ref to audit (default: `HEAD`). `<base>`: Commit, tag, branch, PR number, or URL (default: merge-base with `main` / `origin/main`).
- `--test-cmd <CMD>`: Override discovered test command (shell-split). `--no-tests`: Skip test execution on both refs.
- `--uncommitted`: Audit `HEAD` plus staged, unstaged, and untracked files (default: committed code only).
- `--timeout <SEC>`: Per-ref test timeout in seconds (default: `900`). `--json`: Output full JSON report. Exit `0` clean/info-only, `1` findings, `2` ref/usage error.
- When either ref reaches the timeout, `tests.status` and `tests.delta` are `timeout` and a `high` `test-timeout` finding names the timed-out refs and, after `last running`, the suites or command that had not finished (JSON: `tests.<ref>.last_running`). Counts are partial. A timeout gives the verdict `Unverified`, never `Regressed`, and is not recorded as a full audit for `--due`.

### Subcommands: `observations` & `brief`
```bash
python "<skill_dir>/scripts/diagnose.py" observations [list|show|add|triage|resolve|confirm|dismiss|pull|verify-connector|capture|request-capture|extension|install|attach-perf|relink|projects|export|import|backup|restore] [OBS_IDS...] [OPTIONS]
python "<skill_dir>/scripts/diagnose.py" brief [--run-probes] [--pull URL] [--max-lines N] [--json]
python "<skill_dir>/scripts/diagnose.py" brief --compact [--run-probes] [--pull URL] [--max-lines N] [--json]
```
- Positional `obs_ids`: Optional `OBS-NNN` IDs for batch actions (repeatable `--id OBS-NNN` also supported).
- `list`: `--status active|all|<status>` (default `active`), `--kind element|error|network|note|idea`, `--limit` (default 20, `0` for all; a cut list ends with "20 of 58 shown", on stderr with `--json`), `--project <name>`, `--page <path>`, `--search <text>`, `--json`. `show`: `--id`, `--full`. Without `--path`, both read the [linked store](./observations.md#link-a-store); exit `2` when it cannot be read or the project does not exist. Every `observations` command that reads the catalog refuses a damaged one with exit `2`, and never replaces it.
- `projects`: without flags, lists the [projects](./observations.md#projects), their sites and the sites without a rule. `--project <name>` with `--site <url>` (repeatable) sets rules; with IDs or `--page <path>` it labels those entries; `Unsorted` removes the rule or label. Shows the change only, unless `--apply`. `--json`. Exit `0`, `1` unknown ID, `2` bad request, unreadable rules file, or `--apply` without `--path` when the folder links to another store.
- `export`: `--out <file>` (never replaces a file), then `--project <name>`, `--page <path>`, or IDs; without a choice, everything. `--status` (default `all`), `--kind`, `--with-site` (site and project names, left out by default), `--json`. Exit `2` for an unknown project or ID, a choice that matches nothing, a damaged store, or a file it cannot write.
- `import <file>`: `[--project <name>]`, `[--apply]`, `--json`; shows new, updated and skipped per project and saves only with `--apply`. Exit `2` for a bad file, a project that the file does not have, a damaged store (its catalog is left as it is), an unreadable rules file, or `--apply` without `--path` when the folder links to another store. Rules: [`observations.md`](./observations.md#export-and-import).
- `backup`: `--out <folder>` (new or empty, outside the store), `--json`; copies the whole store with a hash of each file, never the access token. `restore <folder>`: `[--apply]`, `[--replace]`, `--json`; checks the hashes and shows what would change, saves only with `--apply`, and needs `--replace` too when the store holds data (the old files stay in `.diagnostics/replaced-*/`). Exit `2` when refused. Rules: [`observations.md`](./observations.md#backup-and-restore).
- `add`: `--kind`, `--page`, `--selector`, `--message`, `--recording-id`, `--source {human,agent}`, `--cid <CID>`.
- `triage`: `--id`, `--status triaged|in_progress`, `--root-cause`, `--missed-by`, `--guard`, `--plan`.
- `resolve`: `--id`, `--resolution`, `--commit`, `--plan`, `--milestone`, `--task`, `--base-commit` (auto `pending:<sha>` if `--commit` omitted), `--repo <path>` (repository of the commit, stored as `commit_repo`; default: the current folder's, else the store's).
- `relink`: `[--repo <path>]`, `[--apply | --undo]`, `--json`; after a rebase, finds stored commit ids that no branch contains and proposes the one branch commit with the same subject and changes. Lists only, unless `--apply`. Several matches are listed for a person to choose (then `resolve` again with `--commit`). `--undo` reverses the last `--apply`. Without `--path` it looks only in the current folder; when that links to another store, it names it and prints the full command for it. Exit `0`, `1` nothing to undo, `2` no repository.
- `confirm`: `--id`, `[--note N]` (human-only transition `resolved -> confirmed`). `dismiss`: `--id`, `--reason`.
- `capture`: `--id <OBS-NNN>` (or positional), `--url <page URL to match a tab>`, `--debug-port <N>`, `[--full]`; CDP clip screenshot (tier 4).
- `request-capture`: `--id <OBS-NNN>`, `--url <app or sidecar>`, `[--selector S | --full]`, `--note N`, `--token`, `--timeout`, `--json`; asks the HUD user for a shot (default: the observation's picked elements) and waits until it is captured (exit 0), or denied, failed, expired or refused (exit 3). Server unreachable or not queued: exit 1. Limits: one request at a time, 5 a minute, none past 5 shots (`no_evict` prevents dropping existing shots; `409 shot_cap` on race).
- `pull`/`verify-connector`: `--url`, `--allow-remote`, `--timeout`, `--token` (default env `FRONTIER_OBS_TOKEN`). `pull --resolve OBS-NNN=ours|theirs|both@<version>` (repeatable) decides a wording that pull listed as undecided. `pull --project <name>` takes one project of the source (exit `1` when the source is too old to filter or does not have it). Workflow and privacy: [`observations.md`](./observations.md).
- `extension`: `[--out DIR]` (default `<workspace>/.diagnostics/hud_extension`), `--json`; builds the unpacked browser extension that runs the HUD on strict pages, including a version-stamped `README.md` (how to run, badge states, HUD modes, and environment flags; excluded from the build hash). Rebuilds its own folder, refuses one that holds something else (exit 2). Setup: [`observations.md`](./observations.md#strict-pages-browser-extension).
- `brief`: `--run-probes` (fresh probes, 60 s each), `--pull URL`, `--max-lines` (default 120), `--compact` (single capped session digest).

## 2. Architecture & Bundled Scripts

`skills/system-diagnostics/` is organized into focused layers:
- **Entry & CLI:** `diagnose.py`, `diagnose_cli.py`, `trace_cli.py`, `runtime_runner.py`, `expose_cli.py`.
- **Browser / CDP & CSS:** `cdp_*.py`, `audit_layout*.js`, `css_inspector.py`.
- **Docker & Probes:** `docker_audit.py`, `probe_runner.py`, `probe_history.py`, `probes/camera_hardware.py`.
- **Surface, AST & Architecture:** `surface_*.py`, `arch_mapper.py`, `arch_block.py`, `cross_module_rules.py`, `ast_guard_rules.py`, `signature_drift_rules.py`, `router_di_rules.py`.
- **Static Audit, Defects & CI:** `static_auditor.py`, `audit_*.py`, `shadow_prober.py`, `defect_catalog.py`, `scaffold_templates.py`, `function_length.py`, `mini_ci*.py`, `regress_*.py`, `leak_*.py`.
- **Observations, Brief & HUD:** `observation_*.py`, `brief*.py`, `connector_*.py`, `assets/hud_*.js`.
- **Traces, Changelog, Transcripts & Packaging:** `trace_*.py`, `bootstrap/sitecustomize.py`, `changelog_*.py`, `pr_description.py`, `transcript_*.py`, `retro_commit_check.py`, `debug_retro.py`, `skill_packager.py`.

For live script counts, largest files, and subcommand lists, see the generated `arch-block` in [`ARCHITECTURE.md`](../../ARCHITECTURE.md).

## 3. `plan_engine.py` Command Notes (moved from the frontier-architect cheatsheet)

- `init`: lints the plan before registering it (finished milestones are skipped). Exit 1, nothing registered and the file unchanged: an open checkbox outside every milestone, an open milestone without a runnable verifier (child-plan milestones excepted), or bare `python`/`python3` in a verifier. Exit 0 with `PLAN WARN`: more than 6 checkboxes in a milestone, or "ask first" text without an `**Approval**` box. Messages name the line.
- `init --backlog --verify "<cmd>"`: on a file with no milestones, turns each top-level `- [ ]` item into its own `## Milestone N` with that verifier (an item's own verifier wins); nested lines stay with their item, prose stays above, ticked items stay done. Exit 1 when `--verify` is missing or unusable, or there is no item.
- `advance` with an unticked `**Approval**` box in the milestone: exit 1. Ask the user; on yes, tick the box, write the answer and date on that line, and run it again.
- `advance` when the milestone's last recorded `verify` failed: exit 1, nothing changed. Fix it, run `verify` until it passes, then `advance` again. A milestone whose `verify` never ran is not refused (the commit says `not run`). A leak hit is different: the milestone completes and only the commit message is withheld.
- `plan-status` drift `ledger_lag:<n>`: `n` milestones have a `Plan-Milestone: <slug>#<n>` commit on the current branch but are not recorded as completed (skipped outside git and for completed ledgers). A prose header that contradicts the checkboxes is an info note, not drift.
- `verify`: auto-normalizes a leading `.venv/bin/python` on Windows, streams live output, exits 124 at its limit and says where the limit came from: `--timeout`, `PLAN_VERIFY_TIMEOUT`, `PLAN_VERIFY_FAST_TIMEOUT` (`ci --fast` only), else 3 times the last passing run of the same command, never under 600 s (no passing run yet: 600 s, `ci --fast` 900 s); `0` disables. If exit 124 shows active test progress, raise `--timeout`; otherwise debug deadlocks / blocking I/O. Durations: `.frontier/verify_durations.json`. In this repo a `unittest discover -s <dir> -p <pattern>` command that matches two or more test files runs them in parallel, one process per file; a failed file runs again alone, and if it then passes the verify passes and the file is recorded as flaky: under `flaky` in `.frontier/plans/<slug>/verify.json` and by name in the commit's `Verification:` line (`<command> (exit 0, flaky: <files>)`). A later clean run clears it.
- `advance`: patches `[ ]` to `[x]` in place, records the SHA (or `pending:<base_sha>` when edits are uncommitted), emits a git commit snippet, warns if referenced `OBS-NNN` ids remain active in `.diagnostics/observation_catalog.json`, and syncs a completed child plan to its parent master milestone unless `--no-sync-parent`. Never run `git add/commit` before `advance` or without user consent; run `retrospective` sequentially after `advance`, never in parallel. In a repo with the Checks tier it also notes (never blocks) the test files, in any skill, that name a changed module and that the milestone's verifier did not run. In any repo it names the open tool gaps that mention a changed file, with the `--close-gap` command for each; it never closes one.
- `retrospective`: logs 4-Dimensional telemetry to `.frontier/state.json` and `retrospectives.json` and refreshes `LEARNING_SCAFFOLD.md` and `.frontier/LEARN_QUEUE.md` (plans whose files did not change come from `.frontier/digest_cache.json`, which is safe to delete). Positional `--tri` maps to `token_efficiency, hypothesis_accuracy, tool_reliability, architectural_defense` (or use named `k=score` pairs). Typical call: `retrospective <slug> --milestone N --grade A --cid <id> --steps N --retries R --tri "5,5,5,5" --hypotheses 1 --went-well "<text>" --went-wrong "<what_or_none>" --better "<improved approach>" --learn "<rule>" --skill-learn "<lesson>" --tool-gap "<gap_or_none>" --escalate none --root .`. Explicit `--steps`/`--retries` are preserved when `--cid` is given, and missing `--retries` is inferred from transcript when `--steps` is passed alone. `--notes`/`--summary`/`--decisions`/`--evidence` are neutral notes, never "went well". Without `--went-wrong`, evidence (retries, audit failures, hook denials, refuted hypotheses, user corrections) is stored as unconfirmed and warned about. When a later live check disproves a logged milestone: `retrospective <slug> --milestone N --refuted-by "<check and result>"`. When a recorded tool gap is fixed: `retrospective --close-gap "<part of its text>" --commit <sha>` marks it `[fixed]` in every plan and hides it from `LEARN_QUEUE.md`.
- `retro-history`: append-only ledger `.frontier/retro_history.jsonl`, issue tracker `.frontier/retro_issues.json`. `record` needs `--date --scope --cids` (tags: `--findings` for problems, `--practices` for what worked); `trend` proposes a fix or an adoption for a tag seen in two retros; `corrective` moves open/regressed issues to `monitoring`; `close` needs `clean_streak >= 2` unless `--force`.
- `plan-status` states: `not_started, in_progress, completed, stale, unknown, artifact`; JSON shape `{total, counts, drifted, plans:[{slug, kind, state, ledger, header, done, total, drift[], path}]}`. `status <slug>` = ONE plan; `plan-status` (aliases `plans`, `portfolio`) = ALL; pending = `--state in_progress` plus `--state not_started`.
- `next` and `plan-doctor` print warn-only advisories: TARGET REPO WARNING, PLAN FORMAT WARNING, PLAN LABEL WARNING.
- `plan-doctor --check|--fix` categories: `header-sync` (header and in_progress ledger follow derived state), `classify` (artifact-named plans get `kind=artifact` and are closed), `stale-ledger` (ledger without plan file is closed), `checkbox` (unchecked boxes of completed plans are checked), `unreachable-sha` (repairs rewritten milestone commit SHAs no longer reachable in git), `all`. `--check [CAT]` exits `1` on drift (default `header-sync`). `--check ledger` (used by `ci --checks`) exits `1` only when a ledger and its checkboxes contradict each other. `--fix` writes an undo record to `.frontier/doctor_backup/<run_id>/`; dry run by default.
- `spike`: `init | list | status | verdict | promote`; ledger `.frontier/spikes/<slug>/`, protocol in `spike-protocol.md` §5. No `spike-status` PATH shim (fails the `expose` value test; `plan-status` and `repo-brief` show the same counts).
- `diagnose.py ci`: auto-detects skills_monorepo, Python/Django, Node/Go/Rust/Flutter; reads `.diagnostics/mini_ci.json` (`steps, requirements_files, editable_install, apt_packages, pip_packages, env, docker_image`). `--checks` runs every step that is not a test suite, plus (in this repo) `regress-audit --no-tests --uncommitted` against main or `--base <ref>`; `--fast` runs the same checks first and starts the suites only when all pass; in this repo it records the result for the tested code in `.diagnostics/ci_full.json` (`mini_ci_record.py`), which `plan_engine.py advance` reads. `--repeat` stops on first failure; `--stress` = slow Chrome start plus CPU burner; warns if host OS is not in the workflow `os:` matrix.
- `diagnose.py regress-audit`: compares committed code; `--uncommitted` adds staged, unstaged and untracked files. Each finding names the commit that introduced it (subject, SHA, author date), worked out on every run: a rebase or `format-patch` changes the SHA, so record the `RA-` id or the subject, never the SHA alone. Ids contain no commit and no line counts. Exit 0 clean, 1 findings, 2 usage/ref error (e.g. `gh` unavailable for a PR base: pass a commit). Recipe: `frontier-architect/references/regress-audit-recipe.md`.
- `diagnose.py expose`: inspect-only by default; edits user PATH/shell profile only with `--add-path`. 4-gate allowlist (human workflow, read-only/dry-run default, collision-free name, tested+documented): `diagnose, pr-desc, mini-ci, arch-map, transcript-audit, plan-status, repo-brief, commit-hint, plan-doctor`; default `~/.local/bin`, foreign files never overwritten. When a user asks for `pr-description`, offer `expose --install` once, then run `pr-desc --copy`.
- `diagnose.py changelog pr-description`: add `--branch <ref> --copy` to describe another ref and copy to the clipboard (exit 1 if no clipboard tool).

## 4. Capability Notes (moved verbatim from SKILL.md)

1. **Browser UI & Layout Inspection (`diagnose.py ui`)**:
   - Inspects DOM bounding boxes (`DOMRect`), computed styles, and scroll dimensions via zero-Node/npm pure-Python RFC 6455 WebSocket CDP.
   - Detects layout overflows and horizontal viewport blowouts; attaches to the user's active visible Chrome tab via `DevToolsActivePort` (`--live`, with `--no-fallback-headless` enforced unless `--allow-headless-fallback`) or runs an isolated temporary headless browser (`--headless`).
   - Supports `--eval-file <path>` (avoids Windows PowerShell quote-stripping; `--capture-runtime` defaults ON for `--eval`/`--eval-file`, opt out via `--no-capture-runtime`), `--click`, `--screenshot`, `--navigate`, `--window-size`, `--viewports`, `--wait`, and `--strict`.
2. **Docker Runtime & Sync Audit (`diagnose.py container`)**:
   - Snapshots container CPU, Memory, Network I/O, and PIDs (`docker stats --no-stream`) and active processes (`docker top`).
   - Verifies host-vs-container MD5 file synchronization (`--sync-check`) to catch stale mounted files, scans recent container logs for unhandled Tracebacks/exceptions (`--lines`), and auto-probes active containers when `--container` is omitted.
3. **AST Interactive Surface Scanner (`diagnose.py surface`)**:
   - Statically extracts HTML element IDs, interactive `<select>` dropdowns, modals, JavaScript/TypeScript `window.*` global exports and DOM queries, backend Python HTTP routes (`@app.get`, `@app.post`), and CSS custom properties / `!important` specificity counts without running servers.
   - Cross-verifies JS `fetch()` routes, `window.*` read/write symmetry, and HTML IDs via `--verify` and `--strict` (plus `--json` and `--include-tests`).
4. **Automated Test Runner (`diagnose.py tests`)**:
   - Auto-discovers local virtual environment interpreters (`.venv`, `venv`, `env`, falling back cleanly to system Python when missing), runs unit and integration tests without manual shell activation, forwards test arguments cleanly to `unittest` or `pytest`, and enforces a `--timeout` guard (default `180s`, `0` disables, returning exit code `124` on hung suites).
5. **Unified 3-Tier Diagnostic Audit (`diagnose.py all`)**:
   - Executes a 3-tier audit in one shot (Static Surface/Tests $\to$ Docker Container $\to$ Browser UI Layout), auto-probing local ports (`8000`, `3000`, `5000`, `8080`, `5173`) and active containers, summarizing under Axiom 9 Honest Verification Reporting (`VERIFIED`, `UNVERIFIED`, or `SKIPPED`), and supporting `--strict` (exit code `1` on failure).
6. **Dynamic & Extensible Probes (`diagnose.py probe`)**:
   - Discovers (`probe list`), runs (`probe run`), scaffolds (`probe new <name> --domain <domain>`), and promotes verified scratch scripts (`probe save <src> <name>`) across global and workspace `.diagnostics/probes/` registries.
   - Built-in `camera_hardware` probe validates DirectShow, Media Foundation, and V4L2 device indices, pixel frame decoding, and Windows PnP device locks.
7. **Static Quality, Defect & Code Smell Audit (`diagnose.py audit`)**:
   - Runs virtualenv static typecheckers (`ruff`, `mypy`), flags dynamic platform import ladders (`try...except ImportError` on `win32api`/`fcntl`) via `--smells` recommending static platform guards, runs callable smoke tests (`--callable-smoke`) to catch constructor `TypeErrors`, enforces a **Strict Token-Budget Guard** truncating output to the top 5 issues per category, and supports `--max-lines`, `--max-fn-lines`, `--json`, and `--strict`.
8. **Polyglot Defect Scanner & JIT Scaffolder (`diagnose.py scan`, `scaffold-defect`, `resolve-defect`, `dismiss-defect`)**:
   - Scans Python, JS/TS, CSS, and Dart across one or more files/directories (`--path <paths...>`) with deterministic Dual-Key IDs (`DEFECT-XXX` + `DEF-<RULE>-<6HEX>`) that survive file moves and line shifts.
   - Persists findings in the Single Source of Truth (SSOT) catalog (`.diagnostics/defect_catalog.json` and `DEFECT_CATALOG.md`), supporting `--deep`/`--all` (extended rules: CSS `!important`, unbounded containers, blocking loops), `--prune` (purging `resolved`/`dismissed` or vanished items), and `--strict`.
   - Dispatches **Dual-Track Remediation**: `scaffold-defect --id <ID> [--path <DIR>] [--branch]` (Track A tactical Red-to-Green test in `tests/quarantine/test_<id>.py` for `/app-debugger` with git dirty-tree safety guard) or `--elevate` (Track B Architectural Elevation Brief for `/frontier-architect` + `/grill-me`). `resolve-defect --id <id> --note` and `dismiss-defect --id <id> --reason` accept comma-separated defect IDs, fingerprints, or rule IDs.
9. **Unified Changelog, Transcript Telemetry, Debug Retro & Skill Packager**:
   - `changelog {add,migrate,show,status,pr-description}`: Bounded `CHANGELOG.md` ($\le 150$ lines) with path/URI sanitization, auto-migration of legacy `MIGRATION_LOG.md`, `.changelogs/` sharding, `show --recent 3`, `pr-description` PR summary generation, and default Single-Generation Echo commit snippets (`--no-commit-hint` to opt out).
   - `transcript-audit`: Audits Antigravity `<appDataDir>/brain` and Claude Code `~/.claude/projects/` logs (`--vendor auto|gemini|claude`, `--list`, `--plan`, `--latest <N>`, `--cids <IDs...>`, `--brain-dir` / `AGY_BRAIN_DIR`, `--workspace`, `--json`) reporting steps, failures (`user_rejected` tool calls excluded from failures/grade caps and surfaced as `- NOTE`, like Claude hook denials, safety denials and calls skipped by a pause; a Gemini hook denial is also listed in `- NOTE`, and counts as a `hook_fail` failure, grade cap included, when the step has status `ERROR`, no exit code and the text `denied by pre-tool hook`, but not when it is a failed command whose output says `PreToolUse:<tool> hook blocked` or `hook error`), `- USER SAID` (Claude and Gemini: every user message after the first prompt, no cue filter; Claude also lists typed answers to questions), `- TIME` (Claude: agent time, waiting time from a question to its answer, and time between turns; a permission prompt is not in the log, so waiting for one counts as agent time), `- SHARED RUN` (Claude: a GitHub run that more than one audited session opened), `- SHARED SLOW COMMAND` (Claude: a command that took over 2 minutes in more than one audited session, background runs included), `shell commands wrote to at least N tracked file(s)` (Claude, information only: redirects, `tee`, `sed -i` and scripts in the command text; a session of another folder is left out), `- FAIL`, `- REPEAT`, `- CORRECTION`, `- REDIRECT` workflow/model switches, `schedule-while-subagent` flags, parallel same-file edits, subagent duplicate reads, rubric grade caps (`suggested_grade_cap` matching the `plan_digest` / `plan_retro_integrity._grade_cap` rubric: `>= 2` failures or `> 60` steps $\to$ `B`; `> 3` failures, `> 140` steps, or `> 100` steps with `>= 2` failures $\to$ `C`), and `has_debug_retro` tracking to flag unescalated thrashing when failures accumulate.
   - `commit-hint`: commit message (inferred `type(scope)`, `--title`/`--why`/`--verify`/`--plan`), `files:` line and `--commit <id>` for a dirty tree when no `plan_engine advance` ran; commits only through `--commit <id>` after consent, never pushes. Stderr lists each `regress-audit` finding as open or recorded, then the commits GitHub CI has not checked and its last result (`push_status.py`; `UNVERIFIED` without `gh` or network). `push_status.py --explain <run id> --commit <sha>` records locally (`.diagnostics/ci_explained.json`) that a later commit fixes a failed run: the warning becomes one line, and the result stays FAILED.
   - `expose [--install]`: allowlist PATH shims in `~/.local/bin` (`EXPOSE_BIN_DIR`); marker-tagged, never edits repo files or shell rc files by default (only `--add-path` updates PATH/shell profile); overwrites/removes only its own.
   - `debug-retro`: Records post-debug retrospectives (`DEBUG_RETRO.md`, `LEARNING_SCAFFOLD.md`, `--- Turn-End Echo ---`) with `--plan`, `--learn`, and `--skill-learn` flags.
           - `diagnose.py arch-map` (`--path <paths...>`, `--symbol`, `--dependents`, `--json`, `--full`, `--include-tests`, `--out`), `diagnose.py traces` (`--scaffold fastapi|flask|django|generic`, `--clear`, `show`, `resolve` to inspect `.diagnostics/` runtime crash and trace catalogs), `diagnose.py run <command>` (zero-code runner with automatic runtime tracing bootstrapped), and `diagnose.py package-skill <skill_or_all> --out dist/` (temp-stages skills, materializes thin SSOT shims into standalone scripts, strips `tests/` and `evals/`, and runs `package_skill.py` validation).
10. **Project-Agnostic Local Mini-CI Runner (`diagnose.py ci`)**:
    - Auto-detects `skills_monorepo` (`.github/scripts/validate_skills.py` + `*/tests/test_*.py`, excluding `*-workspace` and defaulting `pip_packages` to `["pyyaml"]`), `python_repo` (target `.venv` `ruff` + Django `manage.py check` + `pytest`/`unittest` via `pytest.ini`/`conftest.py`/`pyproject.toml` + recursive `-r` `requirements_files`), and non-Python stacks (`node_repo` `package.json`, `go_repo` `go.mod`, `rust_repo` `Cargo.toml`, `flutter_repo` `pubspec.yaml`), or loads optional `.diagnostics/mini_ci.json` overrides (`steps`, `requirements_files`, `editable_install`, `apt_packages`, `pip_packages`, `env`, `docker_image`, `exclude_dirs`, `wsl_distro`).
    - Supports `--path`/`--root`, `--init [--force]` (scaffolds `.diagnostics/mini_ci.json` from `.github/workflows/*.yml` and repo markers without overwriting unless `--force`), host virtualenv execution (`--fast`, default, with clean CI env and optional `--simulate-ci-chrome`), and isolated Linux parity (`--linux` via `--backend auto|wsl|docker`, `--wsl-distro`, `--docker-image`, isolated `CLEAN_HOME`, hash-keyed venvs/images, `--clean-snapshot`, `--tests`, `--skip-lint`, `--dry-run`). Flake detection: `--repeat N` (stops on first failure), `--stress` (slow Chrome start via `CI_SIMULATE_CHROME_DELAY` + CPU burner), and a pre-run warning when the host/backend does not cover inline or multi-line `.github/workflows` `os:` matrices (`mini_ci_flake.py`).
