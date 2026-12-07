# Debug Observations: Workflow, Audit Hand-off & Privacy

> **Claude Code:** Antigravity names and `python skills/system-diagnostics/...` paths here are mapped in [`claude-adapter.md`](./claude-adapter.md); the behavior is unchanged.

Observations are what a human sees while testing an app (picked elements, recorded sessions, errors, ideas), logged through the DevTools HUD and stored in `.diagnostics/`. Wire format and routes: [`observation-connector-contract.md`](./observation-connector-contract.md). Flags: [`cli-reference.md`](./cli-reference.md).

Run every command as `python "<skill_dir>/scripts/diagnose.py" ...` where `<skill_dir>` is the `system-diagnostics` folder.

## Workflow

1. **Enable** (app owner, local dev only): start the app with `FRONTIER_DEBUG_OBSERVATIONS=1`; the HUD loads when `window.__FRONTIER_DEBUG__ === true`.
2. **Record**: in the browser, pick an element, record a short session, log a finding or an idea. Kinds: `element`, `error`, `network`, `note` (findings) and `idea`. Agents in debug/review sessions may also log unresolved findings via CLI with provenance (`observations add --kind <kind> --source agent --cid <cid> ...`), while `observations confirm` remains strictly human-only.
3. **Read**: `observations list` (active only by default; `--kind`, `--status all`, `--json`), `observations show --id <ID> [--full]`. Remote or containerized app: `observations pull --url http://127.0.0.1:<port>` first (loopback only unless `--allow-remote`).
4. **Triage**: `observations triage --id <ID> --root-cause "..." [--missed-by tests,surface,scan,audit,ui,probes,trace,other] [--guard "..."] [--plan <slug>]`. Status moves `open -> triaged -> in_progress`.
5. **Fix, resolve, and confirm**: after a **verified** fix, close with provenance via `observations resolve --id <ID> --resolution "..." [--commit <sha>] [--plan <slug>] [--milestone M<N>] [--task "..."] [--base-commit <sha>]` (when `--commit` is omitted, `--base-commit` defaults to `pending:<short-head>`). Humans then verify the fix in the HUD (`Resolved` filter -> `Confirm` or `Reopen`) or via CLI `observations confirm --id <ID> [--note "..."]` (`resolved -> confirmed`; recurrence or `Reopen` transitions back to `open`). Not a bug or not worth doing: `observations dismiss --id <ID> --reason "..."`. Never resolve on an unverified patch.
6. **Plan closure gate**: `plan_engine.py advance` scans the completed milestone/plan markdown for `OBS-\d+` IDs and emits an `OBSERVATION WARNING` banner with exact `diagnose.py observations resolve` commands if any referenced IDs are still active in `.diagnostics/observation_catalog.json`.
7. **Digest**: `brief` prints one capped summary (observations, probe last results, defects, traces). `brief --run-probes` runs fresh probes; `brief --pull URL` pulls first. A failing section shows `UNAVAILABLE (reason)`, never a pass.
8. **Conformance** (app implementers): `observations verify-connector --url http://127.0.0.1:<port>` reports `PASS`/`FAIL`/`SKIP` per check and stores nothing.

## Audit Hand-off

For an audit (`/frontier-architect audit`, or the project's FOR AUDITS prompt):

- Start with `brief` (add `--run-probes` and `--pull URL` when the app is running).
- Findings = active observations of kinds `element|error|network|note`; ideas = kind `idea` (`observations list --kind idea --json`).
- Record "why did our tools miss it" with `triage --missed-by ... --guard ...` so it stays queryable.
- Close the loop with `resolve` after verification, citing the commit.

Under Claude Code, `ask_question` is `AskUserQuestion` and `Model: 'flash'` research subagents are `Explore` agents.

## Bug-Class Guards, Brief SPIKEs & HUD Contract

- `diagnose.py scan` runs bug-class guards: `SILENT_SHAPE_SKIP`, `UNSAFE_IMWRITE_FILENAME` and `WIN_DSHOW_REGISTRY_ONLY_ENUM` (Python AST, `ast_guard_rules.py`) plus the `JS_*` runtime rules such as `JS_RAF_DPR_RESIZE` and `JS_VIDEO_SEEK_BEFORE_READY` (`js_guard_rules.py`). Findings carry dual-key IDs and persist to `.diagnostics/defect_catalog.json`.
- `diagnose.py brief` appends a read-only SPIKEs section from `.frontier/spikes/*/state.json` (active, closed, promoted, stale past the timebox); a malformed ledger entry is skipped, and an empty ledger prints `no SPIKEs recorded`.
- HUD contract v1: `MAX_MESSAGE=4000` characters per observation message and a `traces[]` array of timelines (`PATCH` `add_trace`, deduped by `recording_id`); see `observation-connector-contract.md`.

## Privacy

Observations stay in `.diagnostics/` (gitignored) and never leave the machine. The server drops `value`, `password`, `authorization` and `cookie` fields and stores no request or response bodies. `pull` refuses non-loopback URLs unless `--allow-remote`, and then warns. Never enable the flag outside local development, and do not paste raw observation data into external services.
7. **Logged on another host**: OBS recorded on a different machine (e.g. the Windows host) are absent from this repo's git-ignored `.diagnostics/` store, so `observations resolve` cannot run locally. Track them as "resolve-on-host" in the plan's notes, never claim them resolved, and resolve them where they were logged after landing.
