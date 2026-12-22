# Campaign Protocols (moved verbatim from SKILL.md)


> Running under Claude Code? Gemini terms here (`WaitMsBeforeAsync`, `manage_task`) are mapped in [`claude-adapter.md`](./claude-adapter.md).
Sections 3, 7 and the targeted-slicing rules of section 8. Read when running a campaign turn or the CLI quick reference.

## 3. Fast CLI Quick Reference

*(Exhaustive flag permutations & 36-row Scenario Combinations Matrix: [`references/cli-reference.md`](./cli-reference.md).)*

```bash
# 1. Campaign state & planning
python "<skill_dir>/scripts/contract_snapshot.py" state --show
python "<skill_dir>/scripts/contract_snapshot.py" plan --path <target_dir> --phases 4 [--scan-defects]
python "<skill_dir>/scripts/contract_snapshot.py" state --init --target <dir> --plan .refactor/plan.md --phases 4 [--scan-defects]
python "<skill_dir>/scripts/contract_snapshot.py" state --checkpoint --note "Completed Slices X-Y"
python "<skill_dir>/scripts/contract_snapshot.py" state --advance --phase 1

# 2. Golden contract baseline, formatting & verification
python "<skill_dir>/scripts/contract_snapshot.py" anchor --path <target_dir>
python "<skill_dir>/scripts/contract_snapshot.py" capture --path <target_dir>
python "<skill_dir>/scripts/contract_snapshot.py" format --files <slice_file1> <slice_file2>
python "<skill_dir>/scripts/contract_snapshot.py" verify --path <target_dir> --strict [--format]

# 3. Virtualenv-isolated automated tests (headless guards, CI=true; forwards -k, -v, -p cleanly)
python "<skill_dir>/scripts/contract_snapshot.py" run-tests --path <dir> -- discover tests -p "test_*.py" -v -k "test_feature"
python "<skill_dir>/scripts/contract_snapshot.py" run-tests --path <dir> --runner pytest -- tests/ -v -k "test_unit"

# 4. Batch modularity audits (ast, brace, stylesheet, fallback modes; auto-excludes vendor/minified files)
python "<skill_dir>/scripts/code_health_audit.py" --path <target1> <target2> ... --show-methods
python "<skill_dir>/scripts/code_health_audit.py" --path <dir> --by-dir

# 5. Cross-platform EOL normalization, patching & template script injection
python "<skill_dir>/scripts/contract_snapshot.py" normalize-eol --path <active_slice> --to lf
python "<skill_dir>/scripts/contract_snapshot.py" patch --file <f> --find "<target>" --replace "<replacement>"
python "<skill_dir>/scripts/contract_snapshot.py" inject-scripts --html <f> --before <target> --scripts <srcs...> [--format '<script src="{src}"></script>']

# 6. Passive defect quarantine hook (zero plan.md drift)
python "<skill_dir>/scripts/contract_snapshot.py" state --record-defect --file <f> --symbol <s> --rule <r> --message "<m>"
```

## 7. Two-Tier Execution & Reactive Turn-Yield Protocol

1. **Sync Wait Optimization (Tier 1)**: Pass `WaitMsBeforeAsync: 10000` on fast targeted slice test runs ($\le 5$s) so they finish in-turn.
2. **Reactive Turn-Yield Mandate (Tier 2)**: When a command backgrounds (`Tool is running as a background task with task id: <task_id>`), **do NOT** poll `manage_task(action='status')` or call `time.sleep` / `Start-Sleep`; output a 1-sentence handoff and end the turn immediately for reactive wakeup.


3. **Phase-Isolation & Targeted Slicing Rules**:
   - **Hermetic Environment Invariant**: Always run tests via `contract_snapshot.py run-tests --path . -- <args>` (auto-resolves `.venv` and sets `QT_QPA_PLATFORM=offscreen`, `MPLBACKEND=Agg`), never bare `python` or hardcoded OS-locked `.venv\Scripts\python.exe`.
   - **Targeted Slicing (`run-tests`, `verify`, `normalize-eol`)**: Target only the active slice (`discover tests -p "test_<slice>*.py"`, `verify --path <target_slice> --strict`, `normalize-eol --path <active_slice> --to lf`). Never run repo-wide `verify --path .` or global `normalize-eol` during intermediate slices (reserve repo-wide `verify` for campaign closeout).
   - **Environment & Out-of-Phase Failures**: Quarantine missing GUI/hardware dependency gaps (`state --record-defect --file <path> --symbol <sym> --rule ENVIRONMENT_DEP --message "<missing_dep>"`) or pre-existing out-of-phase failures without expanding turn scope.
   - **Safe Deprecated Script Facades**: When relocating legacy scripts with top-level side effects or legacy imports (`past`, `future`) to `deprecated/`, wrap facade imports in `try...except ImportError` or lazy `__getattr__` lookups rather than eager `from .deprecated.mod import *`.

## Execution Modes (full text moved from SKILL.md section 4)

- **Mode A: Single-File Fast-Track (`SINGLE_FILE`)**: Specific file/class named or $\le 2$ critical files $\rightarrow$ outline cohesion clusters, extract submodules sequentially behind a backward-compatible facade (`__init__.py` or re-export module), verify per slice, and finish in the current turn without multi-file roadmap ceremony.
- **Mode B1 (`PROJECT_CAMPAIGN` Init)**: Multi-monolith repo $\rightarrow$ design a layered target DAG (`Level 0 models/utils -> Level 1 repositories -> Level 2 services -> Level 3 routers/UI -> Level 4 facade entrypoints`), write `.refactor/plan.md` with `[ ]` checkboxes, initialize `.refactor/state.json`, update `AGENTS.md` with a Monolith Freeze and ownership map, and authorize **Phase 1 (or Sub-Phase 1.1) only** (*1-Phase Turn Gate*; subsequent phases *Deferred to Next Turn*).
  - **Effort-Weighted Phase Sizing & Domain Isolation**: Target $\sim 600–1,000$ SLOC per phase/turn (1 major monolith $\ge 600$L or 2–3 cohesive files $\le 400$L); isolate by runtime/domain affinity (never mix backend test suites with browser DOM controllers).
  - **Turn Ceiling Gate ($\le 20–25$ tool calls / 1–2 monoliths)**: Checkpoint state (`contract_snapshot.py state --checkpoint --note "Completed Slices X-Y"`), record the milestone via `python skills/system-diagnostics/scripts/diagnose.py changelog add --title "Completed Slices X-Y" --type refactor --summary "<Summary>" --verify "<Command>"`, run `diagnose.py commit-hint --title "<imperative>" --verify "<Command>"` (show the message, ask, `--commit <id>` only on yes), and **STOP** advising `/refactor-monolith continue` in a fresh chat.
- **Mode B2 (`CAMPAIGN_RESUME` / `/refactor-monolith continue`)**: Check `.refactor/state.json` and `.refactor/plan.md` first, automatically select the active phase / next pending `[ ]` milestone without asking the user to pick a file, execute slices within the $\sim 600–1,000$L effort budget, run Step 5 verification, checkpoint/advance state, and stop.
- **Mode C (`REGRESSION_RECOVERY` / Fix Mode)**: Run `python "<skill_dir>/scripts/contract_snapshot.py" diagnose --path <target_dir> [--git-ref <sha>] [--url $APP_URL] [--container <name>]` as Step 1 (no guesswork or ad-hoc CDP scripts) to compare AST/DOM contracts against `.refactor/baseline.json`, check Docker sync and headless CDP layout, avoid infinite reload traps on `window.*` built-ins, and apply surgical fixes (`patch` / `inject-scripts`).

## Verbatim detail moved from SKILL.md sections 5, 6, 8, 9 and 10

2. **Project Memory & Pre-Flight Asset Check**: Respect `AGENTS.md` / `.agents/rules/` and honor any user-specified planner (`/plan` or architectural planner) before modifying production code. Do not block planning on missing host dependencies (e.g. OpenCV/CUDA); never run `pip install` into host environments. Exclude vendor/minified assets (e.g. `slick.js`) and verify whether stylesheets (`static/css/main.css`) are compiled from upstream SCSS (`static/scss/theme/`) before splitting directly.
   - Load on-demand playbooks: [`references/decomposition-patterns.md`](./decomposition-patterns.md) (Python DAG routes, Bidirectional Proxy Pattern for monkeypatched globals) and [`references/language-playbooks.md`](./language-playbooks.md) (TS barrel `export *` + custom hooks, vanilla JS `window.<Namespace>` & DOM ID preservation, ITCSS stylesheet order, Go same-package file split, Rust/Dart/C#).
1. **Zero-Token Default vs. Opt-In Scan**: Regular `continue` turns skip defect scanning (`0` extra tokens). Passing `--scan-defects` to `plan` or `state --init` scans ASTs (`SYNTAX_ERROR`, `MUTABLE_DEFAULT_ARG`, `UNREACHABLE_CODE`, `UNDEFINED_NAME`) into `.diagnostics/defect_catalog.json` and `.diagnostics/DEFECT_CATALOG.md`, linking once in `.refactor/plan.md` (zero `plan.md` table drift).
2. **Passive Quarantine Safety Net & Lifecycle Handoff**: Quarantine bugs discovered in-flight via `contract_snapshot.py state --record-defect --file <f> --symbol <s> --rule <r> --message "<m>"`. At campaign closeout, `campaign_manager.py` outputs copy-pasteable handoff commands (`diagnose.py scaffold-defect`) for `/app-debugger` and `/frontier-architect`.
- Run `git status --short` defensively before milestone closeout to avoid pathspec errors on deleted/renamed files, and commit through `diagnose.py commit-hint`, never a hand-written `git commit`.
1. **Performance Guard (Hot/Cold Split)**: Warn explicitly before splitting tight per-frame/NumPy/DSP hot loops that share buffers or memory locality—keep the hot kernel cohesive and extract only cold helpers (CLI, config, I/O, telemetry).
2. **Anti-Thrash Stop-Loss & "Leave at Best Working Version" Bailout**: After 2 failed verification attempts (or when `Parser: fallback` / unknown DSLs resist clean extraction), halt immediately, advise reverting unstable edits to the **best working version**, and escalate via `/plan` or `/grill-me` unless instructed to continue.
