# Tracked Runs, Stage-Scoped Audits, Commit Hints & Session 5 Guards

Read this when a long `diagnose.py` command was cut off, when you need one audit stage, when you want a commit message and a consented commit, or when `scan` / `surface --verify` reports `ROUTER_BARE_DI_LOOKUP` or `HIDDEN_ATTR_SPECIFICITY_OVERRIDE`.

## Tracked runs (`diagnose.py runs {list,status,tail}`)

- Long commands (`audit`, `tests`, `all`, `ci`, unless `--json`) write `.diagnostics/runs/<id>/state.json` and `output.log`. States: `queued|running|done|error|timeout|killed`.
- The run is written under the folder the command was started from, not under its `--path`.
- `runs list` shows runs newest first; `runs status <id>` prints the state; `runs tail <id> --lines N` prints the last lines of `output.log`. Add `--root <repo>` (or `--path <repo>`) and `--json` as needed. Path-traversal run IDs are rejected (exit 1), a corrupt `state.json` is skipped by `list`, and runs ending in `timeout` (`exit 124`) automatically persist a `TimeoutError` entry in `.diagnostics/trace_catalog.json` for retrospective discovery.
- Quiet mode is the `DIAGNOSE_QUIET=1` environment variable (there is no `--quiet` flag): live output goes only to `output.log`, and a compact summary (up to 15 lines with run id, status, exit code, and log path) is printed to stdout on completion or timeout.

## Stage-scoped audit (`audit --only`)

- `audit --only smells|ruff|mypy` runs a single stage, bounded by `--stage-timeout` (default `120`s). Unparsed linter stderr/stdout errors are captured and printed in the audit report on stdout (and written to `output.log`). When `mypy` exits 2 it checked nothing (for example two `tests` packages under one path): the audit shows `ERROR` with the blocking line, not a finding; run `audit --path <folder>` once per folder.

## Zero-input commit hint (`diagnose.py commit-hint`)

- Works with zero arguments when a changed plan gives the title. Without one it exits 2 and asks for `--title "<imperative description>"`; it never makes a subject out of file names.
- `Verification:` is `not run` unless you pass `--verify` with the command you ran, or a full `ci --fast` passed on exactly this code. A guessed command is only suggested on stderr.
- Prints the message, then `files: N (k new: ...)` and `commit: commit-hint --commit <id>` (agent layout), or a `[y/e/N]` prompt at a terminal. No heredoc (`--message-only`, `--copy`, `--json`, optional `--title`/`--why`/`--verify`/`--plan`).
- Plan choice: the only changed `.TODO/*.md` plan; the active plan when several changed; otherwise none. Deleted files, `.TODO/archive/` and `learning_proposal*` never count. It never writes `Plan-Milestone` itself; `--commit` adds it only when reusing the message `plan_engine.py advance` stored.
- Commits only through `--commit <id>` (or `y` at the prompt), after consent; the id binds the message, the paths and their contents. Agents: show the message unchanged with its `files:` line, ask "Commit these N files with this message?", and run `--commit <id>` only on yes. This is the whole commit contract; `AGENTS.md` §4 and §5 in these skills mean the skills repo's own file, so in any other repo follow this section and that repo's test commands.
- The printed `commit-hint` is the PATH shim from `diagnose.py expose`; without it run `diagnose.py commit-hint --commit <id>`.
- Exit codes: `0` printed or committed, `1` clean tree, `2` no title or not a git repo, `3` leak-scan hit, `4` stale id (a fresh hint is printed), `5` commit refused; a failing git hook passes its own code through.
- Guard: `regress-audit` (so `ci --checks`, `commit-hint`, `advance`) reports `heredoc-in-message` for an unpushed commit whose message holds `git commit -F` or `<<'EOF'`; pushed commits are never flagged (`commit_message_guard.py`).

## Session 5 static guards

- `ROUTER_BARE_DI_LOOKUP` (`diagnose.py scan`, `router_di_rules.py`): an eager `get_db()` / `get_camera_pool()` / `get_scenario_mgr()` call, including `Depends(get_db())` and `mod.get_db()`, inside `routers/**/*.py` bypasses FastAPI dependency injection. Fix: add a `x = Depends(get_db)` parameter. `request.app.state.*` lookups and test/fake scopes are exempt.
- `HIDDEN_ATTR_SPECIFICITY_OVERRIDE` (`diagnose.py surface --verify`, `surface_layout_checks.py`): an `#id { display: block|flex }` rule with no `#id[hidden] { display: none }` override while JS sets `.hidden = true`, so the element never hides. Fix: add the `[hidden]` override rule.
