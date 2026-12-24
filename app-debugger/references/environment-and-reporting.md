# Environment Safety, Windows Resilience & Dual Output Rules

> **Claude Code:** Antigravity tool names and `python skills/<skill>/...` paths here are mapped in [`claude-adapter.md`](./claude-adapter.md); the behavior is unchanged.

Consult this reference for **dev server reload safety**, **Windows PowerShell/CRLF hygiene**, **Dual Output formatting**, and **post-session retrospective ordering**.

---

## 1. Execution Discipline & Dev Server Safety

1. **Dev Server & File Watcher Safety**:
   - Modifying backend or test files in watched directories triggers auto-reloaders (`StatReload`, `uvicorn --reload`, `vite`, `nodemon`), aborting in-flight HTTP/WebSocket requests, disrupting containers, and flooding the user with browser permission prompts.
   - **Isolate Test Fixtures**: Keep test fixtures outside watched application trees.
   - **Single-Pass Atomic Edits**: Batch multi-line edits into a single atomic turn rather than triggering successive reloads.
   - **Headless Sandbox & Live CDP Batching**: Use `--headless` for iterative automated layout audits. When `--live` is required, always complete `ask_question` first (so the 30s `--connect-timeout` starts after the user answers), batch all checks into a single `--eval-file` call (1 WebSocket = at most 1 Chrome consent prompt), and delegate multi-step interactive UI manipulation (opening modals/dialogs, clicking tabs) to the persistent `browser` subagent.
   - **Step 0 Context & Save Points**: Always run `run_diagnose.py brief` and `git log -n 10 --oneline` alongside `DEBUG_RETRO.md`, and pass `--baseline-commit <sha>` to `debug-retro` on closeout.
   - **Observations Provenance**: Check `observations list` upfront; offer HUD observation capture (`FRONTIER_DEBUG_OBSERVATIONS=1`) or `traces --scaffold <fastapi|flask|django|generic> --dest <dir> --with-observations` when absent. Agents may log unresolved findings via `observations add --kind <error|element|note> --source agent --cid <cid> ...`, while `observations confirm` stays strictly human-only.
2. **Reactive Task Discipline**:
   - Never poll `manage_task status` or sleep in a loop; background tasks wake up the agent reactively upon completion.

---

## 2. Windows Shell & Tooling Resilience

1. **PowerShell Script Policy Bypass**: Invoke Node/NPM CLI tools via `cmd /c npx -y <tool> ...` so `npx.ps1` execution policy does not block execution.
2. **Codebase Grepping**: Prefer `git grep -n "<pattern>"` over `rg` unless `rg` is explicitly verified in `%PATH%`.
3. **Line Ending & File Editing Safety**:
   - Before multi-line `edit_file` replacements on Windows repos with `core.autocrlf = true`, inspect line endings (`CRLF` vs `LF`) without bare `python -c` or nested quotes (PowerShell 5.1/7+):
     `$b = [IO.File]::ReadAllBytes((Resolve-Path 'path/to/file')); if ([Text.Encoding]::ASCII.GetString($b) -match '\r\n') { 'CRLF' } else { 'LF' }`
   - Match target line endings exactly in `Target` and `Replacement`.
   - Never write disposable Python file-patching scripts in `scratch/` when `edit_file` hits a whitespace mismatch; read exact context and apply targeted edits.
4. **Virtualenv Auto-Detection & Python Execution**:
   - `run_diagnose.py` auto-resolves `.venv/Scripts/python.exe` (Windows) or `.venv/bin/python` (POSIX). Never invoke bare system `python`/`python3` when `.venv` exists; if `.venv` is absent, prompt the user to create it (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`).

---

## 3. Dual Output Reporting Rules

### Simple / Single-Step Bug
- **Trigger**: Single straightforward symptom and root cause (e.g., typo, broken selector, missing import).
- **Format**: Concise inline Markdown response in chat (no artifact overhead).
- **Content**: Root cause summary, surgical diff, and one-liner verification output.

### Complex / Multi-Symptom Bug
- **Trigger**: Multiple symptoms, cross-cutting layers (frontend + container + backend), or layout regressions.
- **Format**: Structured Markdown Artifact (`RequestFeedback: true`, `UserFacing: true`).
- **Content**: Executive summary, complete Symptom-to-Root-Cause Matrix, empirical before/after verification (`DOMRect`, test runs, log diffs), and Axiom 9 Honest Verification Matrix. Point the user to the artifact in chat.

---

## 4. Retrospective & Closeout Order (Step 4.3)

For every `/app-debugger` fix, and for RCA-only, `>= 20` step, `>= 1` retry or cross-platform sessions, run in this exact order (`<config_dir>` = the folder that holds `skills/`: `~/.claude`, or `~/.gemini/config`; `%USERPROFILE%\...` on Windows):
1. `python "<config_dir>/skills/app-debugger/scripts/run_diagnose.py" debug-retro --symptom "<Symptom>" --cause "<Cause>" --status <verified|unconfirmed|escalated> --cid <cid> --baseline-commit <sha>` (add `--plan <slug>` when tied to an active `.frontier` plan—auto-persists `followup_cids` and backfills `LEARNING_SCAFFOLD.md`—plus `--learn` / `--skill-learn`; updates `DEBUG_RETRO.md`, `.frontier/plans/<slug>/LEARNING_SCAFFOLD.md` and `.frontier/LEARN_QUEUE.md` with `--plan`, `.frontier/LEARN_QUEUE.md` without `--plan`, or `.diagnostics/LEARNING_SCAFFOLD.md` standalone, and prints `--- Turn-End Echo ---`).
2. `python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" transcript-audit --latest 1 --workspace .` (**never** run `transcript-audit` or `digest` *before* `debug-retro`).
3. Copy-paste the emitted `### Continuous Learning & Introspective Options` block (`diagnose.py transcript-audit --latest 1`, `plan_engine.py digest <slug> --backfill --write-scaffold`, `/learn`), and promote reusable CDP/runtime verification scripts into Chrome-gated `tests/test_*_e2e*.py` tests or `run_diagnose.py probe save`. Before sign-off on code edits, run `diagnose.py scan --path <modified_files>` (confirming zero new quarantined defects) and, as the last command of the turn, `diagnose.py commit-hint --root . --title "<imperative>" --verify "<command>"` (show its message unchanged in a `text` block with the `files:` line, ask "Commit these N files with this message?", and run `commit-hint --commit <id>` only on yes). When fixing native OS driver hangs (DirectShow/MSMF/V4L2/COM), wrap blocking driver calls in a bounded daemon thread with an interruptible `Event.wait` deadline and record `TimeoutError` via `trace_recorder.record_exception` into `.diagnostics/trace_catalog.json`. After live/user verification passes, and before that last `commit-hint`, record the fix via `python "<config_dir>/skills/system-diagnostics/scripts/diagnose.py" changelog add --title "<Title>" --type fix --summary "<Summary>" --verify "<Command>"`.
