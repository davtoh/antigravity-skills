# Project Memory & Agent Operating Contract: Antigravity Skills Repository

This document serves as persistent operational memory across conversations for AI agents working in `skills/`.

> **Start here:** [`ARCHITECTURE.md`](ARCHITECTURE.md) maps every skill, script, CLI subcommand, test suite and known gap (including what works under Claude; updated periodically—verify live CLI flags via `diagnose.py --help`). Read it before sweeping the repo.

---

## 1. Architecture & Repository Topology

- **`frontier-architect/`**: SOTA system architecture, SPIKE protocols (tracked via `plan_engine.py spike init|verdict|promote|status|list`, ledger in `.frontier/spikes/`), cognitive harness, and plan-first gatekeeper. Uses thin SSOT delegating shims for `scripts/cdp_inspect.py` and `scripts/docker_audit.py`.
- **`system-diagnostics/`**: Centralized Single Source of Truth (SSOT) diagnostic front door:
  - `scripts/diagnose.py`: Unified CLI (subcommands: `all`, `arch-map`, `audit`, `audit-brief`, `brief`, `changelog`, `ci`, `commit-hint`, `container`, `debug-retro`, `dismiss-defect`, `expose`, `leak-scan`, `observations` / `obs` / `observe`, `package-skill`, `perf`, `probe`, `regress-audit`, `resolve-defect`, `run`, `runs`, `scaffold-defect`, `scan` / `defects`, `surface`, `tests`, `traces`, `transcript-audit`, `ui`).
  - `scripts/cdp_inspect.py`, `cdp_transport.py`, `audit_layout.js`, `docker_audit.py`, `surface_scanners.py`, `css_inspector.py`: Authoritative SSOT diagnostic and scanner engines shared across the monorepo.
  - `scripts/skill_packager.py`: Standalone `/skill-creator`-compliant bundler (`diagnose.py package-skill`) that temp-stages skills, materializes SSOT shims into full scripts, and strips `tests/` & `evals/`.
  - `scripts/static_auditor.py` & `scripts/shadow_prober.py`: Virtualenv typecheckers (`ruff`/`mypy`), platform import smells, callable smoke checks, and polyglot AST/lexer scanner.
- **`refactor-monolith/`**: Zero-drift monolith decomposition engine enforcing $\Delta(\text{Observable Behavior}) \equiv 0$. Uses thin SSOT delegating shims for `scripts/css_inspector.py` and `scripts/surface_scanners.py`.
- **`app-debugger/`**: Dedicated empirical bug hunter and symptom-to-root-cause debugger (`scripts/run_diagnose.py` delegates to `system-diagnostics`).
- **In-Flight Tool Elevation Rule (SSOT)**: Always fix shared diagnostic bugs in `system-diagnostics/scripts/` and run `system-diagnostics/tests/`—never overwrite thin delegating shims with forked code copies.
- **Transcript audit (Claude + Antigravity)**: `diagnose.py transcript-audit --vendor claude` reads `~/.claude/projects/`; cue calibration lives in `system-diagnostics/scripts/transcript_cues.py` / `transcript_checks.py` (questions and pasted content are not corrections; `fails` is a floor, see `masked_failures`).
- **Debug observation connector**: HUD observations (`diagnose.py observations`, `brief`), wire contract v1 in `system-diagnostics/references/observation-connector-contract.md`, workflow in `references/observations.md`; `/frontier-architect audit` follows `frontier-architect/references/audit-recipe.md`. Default-off (`FRONTIER_DEBUG_OBSERVATIONS=1`), loopback only, never commit `.diagnostics/`.
- **Code-graph quick lookups (use before manual `read_file` sweeps or guessing paths/signatures)**: `diagnose.py arch-map --path . --symbol <name>` (supports dotted `Class.method` lookup, Python return-type sigs, and JS `window.<Name>` globals/object methods) → exact `file:line`, signature, direct callers; `diagnose.py arch-map --path . --dependents <repo/relative/file>` → reverse imports. Backed by `system-diagnostics/scripts/arch_graph.py` (Python `ast` + JS/TS regex scanner, cached in `.diagnostics/code_graph.json`, mtime incremental; add `--json` for structured output; exit 1 when nothing found).
- **`.TODO/`**: Active implementation plans and architectural roadmaps.

---

## 2. Completed Protocol: Latent Defect & Smell Protocol

Authoritative Plan: [`.TODO/latent_defect_and_smell_protocol_plan.md`](.TODO/latent_defect_and_smell_protocol_plan.md)

### Execution Status Ledger:
- [x] **Tier 1: Zero-Drift Quarantine & Callable Smoke Tests** *(Commit `3e8d2e0`)*
  - Quarantines in-flight bugs during decomposition without altering observable behavior.
  - Expanded `smoke_test_generator.py` with callable smoke tests.
- [x] **Tier 2: Centralized Static Defect & Quality Audit Engine** *(Commit `3e8d2e0`)*
  - Added `diagnose.py audit` (`static_auditor.py`).
  - Virtualenv linter integration and dynamic platform import ladder checks.
- [x] **Tier 3: Polyglot Shadow Prober, Unified SSOT & Dual-Track Remediation**
  - [x] **Slice 1 (COMPLETED):** Polyglot `shadow_prober.py` core engine, `DefectFinding` dataclass with `track` classification, Dual-Key addressing (`DEFECT-001` + `DEF-<RULE>-<6HEX>`), two-pass AST + polyglot lexer (Python, JS/TS, CSS, Dart), and opt-in 2s PEP 578 sandbox. Covered by `11/11` unit tests (`test_shadow_prober.py`).
  - [x] **Slice 2 (COMPLETED):** `.diagnostics/` SSOT catalog persistence (`defect_catalog.json` + `DEFECT_CATALOG.md`), dirty-tree git pre-flight check, and JIT defect scaffolder (`diagnose.py scaffold-defect`).
  - [x] **Slice 3 (COMPLETED):** Subparser delegation from `diagnose.py` (keeping `diagnose.py` under the 350L ceiling) and campaign hook integration in `campaign_manager.py`.
  - [x] **Slice 4 (COMPLETED):** End-to-end integration test suite and SKILL.md documentation synchronization across all three skills.

---

## 3. Mandatory Engineering Rules & Modularity Budgets

1. **File Budget:** Target 150–300 lines; warning at **350 lines**; hard mandatory split ceiling at **500 lines**.
2. **Function Budget:** Target 10–25 lines; maximum **40 lines**.
3. **Class Budget:** Maximum **10–12 methods** (or 200–300 lines).
4. **Split-Before-You-Grow:** Never append new CLI subcommands or logic directly into a file $\ge 350$ lines.
5. **Zero Secrets in Source Control:** Resolve exclusively via `os.getenv()` with empty string fallback per Rule 1.
6. **Cross-Platform Discipline:** Pure standard-library OS-agnostic code (`pathlib.Path`, forward slashes in relative paths, UTF-8 LF normalized).
7. **Tests resolve temp paths:** build workspaces with `Path(tempfile.mkdtemp()).resolve()` (or `TemporaryDirectory().name` wrapped in `.resolve()`) and compare paths with `.resolve()` on both sides; macOS temp dirs are symlinks (`/var` -> `/private/var`). Tests needing `node` or Chrome must skip, not fail, when absent.

8. **zsh globs:** quote glob patterns (`--include='*.py'`) or use `Glob`; unquoted globs abort with `no matches found` on POSIX zsh. Never keep a multi-word command in a shell variable (`$P`); zsh does not word-split it, so use a function or call the launcher inline. For files that may not exist use `git ls-files '<pattern>'`, and write `"${VAR}:path"`: zsh reads `$VAR:s` as a modifier. `cd` carries over to the next call: use paths from the repository root, or a subshell `(cd dir && ...)`.
   - **Editing tracked files:** use the edit tools, or a script that checks the exact match count of each replacement and writes with `newline="\n"`; read the diff afterwards. `sed -i` cannot check its matches, so do not use it on tracked files.
9. **No sleep-waits:** never `sleep N; cat <log>` or `Start-Sleep`; use reactive background execution (`WaitMsBeforeAsync` in Antigravity; `run_in_background` or `Monitor` in Claude) and read on completion.
10. **Python launcher:** in repos with `.venv`, prefer `.venv\Scripts\python.exe` (Windows) / `.venv/bin/python` (POSIX); run skill CLI scripts via `sh "<skill_dir>/scripts/py.sh"` (POSIX) or `& "<skill_dir>/scripts/py.cmd"` (Windows PowerShell), never an unverified bare `python` or `python3`.
11. **Backlogs & commit hints:** register any `.TODO/*.md` backlog with `plan_engine.py init <path> --backlog --verify "<cmd>"` before working it (never hand-write `[x]` status blocks); each top-level `- [ ]` item becomes its own milestone, and a backlog is exempt from the `>= 4` milestones master-roadmap rule; when code changed and no `advance` ran, still run `commit-hint` and follow the commit contract (§5): show the message, ask, and commit only on yes.
12. **No piped verifiers:** never end a test/audit/verify command with `| head`/`| tail` (the pipe's exit code hides failures); redirect to a file and read it, or use `set -o pipefail`. In the background, nothing after it may replace its exit code: `rc=$?; ...; exit $rc`.
13. **No client data:** client, product, host, route and user-path names never enter files, test fixtures or commit messages; use neutral placeholders (`<host app>`, `/app/page`, `example.test`) and run `diagnose.py leak-scan --staged` (or `--pending`) before committing. The terms to block live only in env `FRONTIER_PRIVATE_TERMS` or the git-ignored `.diagnostics/private_terms.txt`; `ci --checks` and `commit-hint` refuse on a hit; `advance` still completes the milestone but prints no commit message until the hit is gone.

---

## 4. Verification Commands

Run each tier at its moment; do not run the full suites on every milestone or commit (times: macOS, 2026-12-23; each run prints its own and warns over the target of 10 s for Checks and 2 min for Full):

| Tier | Runs | When | Time |
| :-- | :-- | :-- | :-- |
| Checks | `ci --checks`: validator, record checks, line endings, contract tests of changed skill docs and workflows, `regress-audit --no-tests` | every milestone, inside `plan_engine.py advance`; by hand before a commit made without `advance` | about 5 s |
| Milestone tests | the milestone's own `Verifier:` command | every milestone, through `plan_engine.py verify` | depends on the milestone |
| Full | `ci --fast`: Checks, then all four test suites in parallel parts; on code that already passed it names that run instead of repeating the suites (`--force` repeats them) | last milestone of a plan, before opening a PR, or on request | under 2 min |
| GitHub | Validator and all suites on Linux and Windows; `regress-audit` on pull requests only | every push to `main` or `feature/**`, and every pull request | outside the session |

`advance` prints the Checks findings without blocking; fix them before committing. `commit-hint` lists the `regress-audit` findings and warns when the contract tests of changed skill docs or workflows fail (it refuses on a leak, and does not run the validator or record checks); it marks each finding open until it is fixed or its `RA-` id is in a live `.TODO/*.md`. Both also print how many commits GitHub has not checked, and suggest a push at 5 (they never push); `next` prints the last GitHub run only when it FAILED. On the last milestone `advance` asks for a Full run unless one passed on the current code (record: `.diagnostics/ci_full.json`). Run `diagnose.py audit --path <touched>` before starting a Full `ci --fast` run so file/class-budget splits do not force a second full run.

```bash
# POSIX; on Windows PowerShell use py.cmd (Rule 10). Keep the Full run first: regress-audit discovers it and runs its test suites directly in worktrees without recursive ci --checks.
sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast
sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --checks

# Individual suites (via py.sh on POSIX / py.cmd on Windows PowerShell)
sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*.py"
sh frontier-architect/scripts/py.sh -m unittest discover -s refactor-monolith/tests -p "test_*.py"
sh frontier-architect/scripts/py.sh -m unittest discover -s app-debugger/tests -p "test_*.py"
sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_*.py"
```

---

## 5. Commit Structure Convention

Short subject first; everything else only when it adds something git does not already store:
```
<type>(<plan or skill>): [<tag>] <imperative description>

<optional: why, when the subject does not say it>

Verification: <exact command run>
Plan-Milestone: <slug>#<n>      (only from `advance`)
```

- **No file lists and no copied plan text:** git records the files (`git show --stat`), the plan records the tasks.
- **The subject alone is a valid commit:** `[M<i>/<n>]` is enough for `plan_commit_resolve.resolve_sha` to find the milestone's commit.
- **Tags:** `[M<i>/<n>]` from `advance` (scope names the plan); `[<plan stem>]` from `commit-hint` when code and a plan changed together; none when no plan applies. Plan-only changes are `docs(<plan>)`.

**Commit contract (the tool makes the commit):** `plan_engine advance` and `diagnose.py commit-hint` (shim: `commit-hint`; flags `--why`, `--verify`, `--commit`, `--trailer`, `--message-only`, `--copy`, `--json`) print the message, then `files: N (k new: ...)`, then `commit: <cli> --commit <id>` (`<cli>` is `commit-hint`, or `diagnose.py commit-hint` when the PATH shim is absent). No heredoc. Both work with zero arguments when a plan names the change; without one, `commit-hint` exits 2 and asks for `--title`. `advance --note` / `commit-hint --why` fill the reason. The agent:
1. shows the message unchanged in a ` ```text ` block, with the `files:` line and the `commit: <cli> --commit <id>` line verbatim under it;
2. asks "Commit these N files with this message?" (`AskUserQuestion` in Claude);
3. on yes runs `<cli> --commit <id>`; on no, stops.

Never rewrite the message, never give `git add` advice (`--commit` stages the listed paths itself) and never print a `git commit -F` / `<<'EOF'` wrapper. If `--commit` refuses because something changed, show the new hint and ask again. `regress-audit` (so `ci --checks`, `commit-hint` and `advance`) flags an unpushed commit whose message holds that wrapper (`RA-HEREDOC-IN-MESSAGE-*`). `commit-hint` also prints a `Next:` line on stderr (`/frontier-architect continue <slug>` for plan work, a register/retro nudge otherwise).

---

## 6. Repo-Specific Implementation Gotchas

- **Windows `py.cmd` self-edit:** When modifying `py.cmd` on Windows, never invoke the script through `py.cmd` itself because `cmd.exe` reads batch files by byte offset.
- **Complaint-question exemption:** In `transcript_checks.is_plain_question`, allow optional pronouns between `didn't` and the verb so `"Why didn't I get ...?"` is caught.
- **Token-baselined docs:** When adding text to load-set or token-baselined reference docs (e.g., `audit-recipe.md`), check `test_token_baseline.py` headroom first and trim redundant wording in the same edit to stay under the byte baseline without regenerating fixtures.
- **HUD assets & contract parity:** All `assets/hud_*.js` files must stay <=300 lines (`test_observation_hud.py`); `test_observation_contract_doc.py` asserts exact equality between `R.ROUTES` and `observation-connector-contract.md`; Chrome tests sharing a `file://` URL must clear `sessionStorage` alongside `localStorage`.
- **`hud_capture.js` ES5 helpers:** `hud_capture.js` enforces strict ES5 token checks and <=300 lines; add capture helpers as `hud_capture_*.js` in `observation_assets.py` before `hud_capture.js`.
- **Headless Chrome E2E evals:** Define `_PAGE_*_JS` constants at module scope for inline JS eval blocks so `_probe` stays under the 40-line function budget.
- **Trace redaction dependency:** Shared `trace_redact` keeps write-time and render-time scrubbing consistent and non-mutating without inverting the `recorder->cli` dependency.
- **Multi-repo `retro_commit_check.attach`:** Only add the `repo` key when `len(targets) > 1` so single-repo JSON and Markdown outputs stay byte-identical.
- **Parent auto-sync for 0-task milestones:** When deriving 0-task milestone completion from `child_plans` inside `_build_plan_state`, check persisted parent state before `bootstrap_plan` inside `_auto_sync_parent` so auto-sync still records `commit_sha`, `completed_at`, and retrospective rollup.
- **Proposal self-echo filtering:** In `transcript_proposals._is_boilerplate`, guard labeled echoes with a narrow regex on `_strip_label()` output instead of running the whole `_INLINE_SKIP_RE` so real proposals starting with words like `verified` or `options` are preserved.
- **Truncated test-run audit catches:** When extending `_is_audit_catch` for truncated background test runs, ensure the runner allowlist line matches `run_diagnose.py` and PowerShell variable aliases, and guard `has_runner_crash` against expected missing-file or import strings in truncated test logs while keeping non-truncated crashes and `can't open file` as `cmd_fail`.
- **`PlanEngineParser.error()` redirects:** Override `ArgumentParser.error()` in `plan_cli_helpers.py` matching `argument subcommand: invalid choice` so valid subcommand positional args are never intercepted and `plan_engine.py` stays under 350 lines.
