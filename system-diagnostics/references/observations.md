# Debug Observations: Workflow, Audit Hand-off & Privacy

> **Claude Code:** Antigravity names and `python skills/system-diagnostics/...` paths here are mapped in [`claude-adapter.md`](./claude-adapter.md); the behavior is unchanged.

Observations are what a human sees while testing an app (picked elements, recorded sessions, errors, ideas), logged through the DevTools HUD and stored in `.diagnostics/`. Wire format and routes: [`observation-connector-contract.md`](./observation-connector-contract.md). Flags: [`cli-reference.md`](./cli-reference.md).

Run every command as `python "<skill_dir>/scripts/diagnose.py" ...` where `<skill_dir>` is the `system-diagnostics` folder.

## Installing in a New App

Use `observations install` to auto-detect the framework (`django`, `fastapi`, `flask`, or `generic` fallback), check `.gitignore` for `.diagnostics/`, preview exact mount instructions, and scaffold `diagnostic_bridge.py`:

```bash
# 1. Dry-run preview (auto-detects framework, writes no files)
python "<skill_dir>/scripts/diagnose.py" observations install --path .

# 2. Generate <dest>/diagnostic_bridge.py with observation routes enabled
python "<skill_dir>/scripts/diagnose.py" observations install --path . --write

# 3. Start the app itself with FRONTIER_DEBUG_OBSERVATIONS=1 (without it every route answers 404), then verify
#    the running connector against Wire Contract v1 (stores nothing)
python "<skill_dir>/scripts/diagnose.py" observations verify-connector --url http://127.0.0.1:8000
```

Flags: `--framework auto|django|fastapi|flask|generic`, `--dest <dir>`, `--write`, `--force`, `--url <url>`, `--json`. It never overwrites an existing `diagnostic_bridge.py` without `--force` and never mutates `.gitignore` silently. Framework mount snippets (including Django `urls.py` catch-all/Wagtail ordering, `@csrf_exempt`, and `APPEND_SLASH`) are in [`observation-connector-contract.md`](./observation-connector-contract.md#tier-a-python-apps-uses-the-skill).

**Import fails above 64 KB with an older bridge**: an import bundle can be up to 8 MiB, but a `diagnostic_bridge.py` generated before that limit existed reads only the first 64 KB, so the import answers `invalid_json`. Generate it again with `observations install --path . --write --force` (add `--vendor` if the app uses a vendored copy); this replaces the file, so save any edits you made to it first.

## Workflow

1. **Enable** (app owner, local dev only): start the app with `FRONTIER_DEBUG_OBSERVATIONS=1`; the HUD loads when `window.__FRONTIER_DEBUG__ === true`.
2. **Record**: in the browser, pick an element, record a short session, log a finding or an idea. The ▾ next to Record chooses what a recording keeps (Clicks, optionally with timing, Network, Console with optional warn/log, Navigation). With timing, each click also records its slowest step (script, rendering or request) and the trace chip shows the slowest one; wait for the page to settle before Stop, because a request still running is not measured; the choice is remembered for the site. A recording keeps up to 250 events, saved as parts of 50 (`rec-abc123`, `rec-abc123-p2`, ...); then it stops and the status line says so. Each part counts toward the 10 traces of an observation, and a part the store refuses is named and stays in the dialog, where Save tries again. Kinds: `element`, `error`, `network`, `note` (findings) and `idea`. Agents in debug/review sessions may also log unresolved findings via CLI with provenance (`observations add --kind <kind> --source agent --cid <cid> ...`), while `observations confirm` remains strictly human-only.
3. **Read**: `observations list` (active only by default; `--kind`, `--status all`, `--json`), `observations show --id <ID> [--full]`. Remote or containerized app: `observations pull --url http://127.0.0.1:<port>` first (loopback only unless `--allow-remote`).
4. **Triage**: `observations triage --id <ID> --root-cause "..." [--missed-by tests,surface,scan,audit,ui,probes,trace,other] [--guard "..."] [--plan <slug>]`. Status moves `open -> triaged -> in_progress`.
5. **Fix, resolve, and confirm**: after a **verified** fix, close with provenance via `observations resolve --id <ID> --resolution "..." [--commit <sha>] [--plan <slug>] [--milestone M<N>] [--task "..."] [--base-commit <sha>] [--repo <path>]` (when `--commit` is omitted, `--base-commit` defaults to `pending:<short-head>`). The commit is looked up in `--repo`, else in the repository of the current folder, else in the store's, so run it from the project even when the store is elsewhere. `commit_repo` records which one: the `origin` address without credentials, or the folder name. A commit that repository does not have gives a warning and is still recorded. After a rebase, `observations relink` lists stored commits that no branch contains with their new ids; ask the user before `--apply`. Humans then verify the fix in the HUD (`Resolved` filter -> `Confirm` or `Reopen`) or via CLI `observations confirm --id <ID> [--note "..."]` (`resolved -> confirmed`; recurrence or `Reopen` transitions back to `open`). Not a bug or not worth doing: `observations dismiss --id <ID> --reason "..."`. Never resolve on an unverified patch.
6. **Plan closure gate**: `plan_engine.py advance` scans the completed milestone/plan markdown for `OBS-\d+` IDs and emits an `OBSERVATION WARNING` banner with exact `diagnose.py observations resolve` commands if any referenced IDs are still active in the observation store (this repository's, or the linked one: see [Link a store](#link-a-store)).
7. **Logged on another host**: OBS recorded on a different machine (e.g. the Windows host) are absent from this repo's git-ignored `.diagnostics/` store, so `observations resolve` cannot run locally. Track them as "resolve-on-host" in the plan's notes, never claim them resolved, and resolve them where they were logged after landing.
8. **Digest**: `brief` prints one capped summary (observations, probe last results, defects, traces). `brief --run-probes` runs fresh probes; `brief --pull URL` pulls first. A failing section shows `UNAVAILABLE (reason)`, never a pass.
9. **Conformance** (app implementers): `observations verify-connector --url http://127.0.0.1:<port>` reports `PASS`/`FAIL`/`SKIP` per check and stores nothing.

## When pull cannot tell which side is newer

`observations pull` replaces local wording only when the history proves the source is newer. Otherwise it shows both sides. In a terminal it asks:

| Answer | Result |
| :--- | :--- |
| `ours` | The local wording stays and counts as newer than both. Asked again only after the source's wording changes. |
| `theirs` | The source's wording is taken; the replaced message and elements stay in the observation's `history` (`replaced`, see `show --full`). |
| `both` | The local one stays and the source's wording becomes a new observation, linked to it. |
| `skip` | Nothing changes; asked again on the next pull. |

Nothing is saved until every question is answered, so Ctrl+C writes nothing. Without a terminal, with `--json`, and in `brief --pull` or `audit-brief --pull`, pull never asks: it keeps the local wording and lists the pair (the brief cuts a long list; run `observations pull` for all of it). Decide later with the version it printed:

```bash
diagnose.py observations pull --url http://127.0.0.1:<port> --resolve OBS-004=theirs@1a2b3c4d
```

The command is refused, and nothing is written, when either side changed after it was shown. **Agents:** show both sides to the user and use `--resolve` only with the answer they gave; never choose for them.

To combine two texts, answer `ours` and edit the observation.

## Projects

One store can hold notes of several projects. A rule gives a site its project, and one project can have several sites (localhost, staging, production). Observations without a rule are Unsorted.

```bash
diagnose.py observations projects                                                  # projects, their sites, and sites without a rule
diagnose.py observations projects --project "My app" --site http://localhost:3000  # shows what would change
diagnose.py observations projects --project "My app" --site http://localhost:3000 --apply
```

- **Old entries without a site** get a label by hand: `--project "My app" OBS-003 OBS-004`, or `--page /app/page` for every entry of a page. A label wins over the rule of the site.
- **Undo:** `--project Unsorted` with the same `--site`, `--page` or IDs removes the rule or the label.
- **Read one project:** `observations list --project "My app"`; `--page` and `--search` narrow it more.
- **In the drawer:** the list starts on the project of the page's site, or on all when no rule names it; **All** shows every project. The project, page and text filters search the whole store, not only the 50 entries shown. A card shows its host when the list has more than one site; the full address and the project are in its tooltip. The badge on the Observations button always counts every active entry.
- **Move one project:** see [Export and import](#export-and-import).
- **Confidential work:** labels only sort the list, they do not hide anything. Use a separate store when notes must stay apart.

## Export and import

```bash
diagnose.py observations export --out shop.json --project "My app"      # or --page /app/page, or OBS-003 OBS-004; without a choice, everything
diagnose.py observations import shop.json                               # new, updated and skipped per project; saves nothing
diagnose.py observations import shop.json --project "My app" --apply    # saves only that project
diagnose.py observations pull --url http://127.0.0.1:<port> --project "My app"
```

- **In the drawer:** **Export** opens a panel: all, one project (it starts on the drawer's), one page of it, or **Chosen cards**, which puts a checkbox on every card. Every status is included. **Import** shows the counts per project first and saves only the ticked ones. A store too old for this exports everything, and warns before it imports without a preview.
- **Names stay private:** an export leaves out site and project names, because they can identify a client. `--with-site` includes them, and then the import can group by project. Without them, new observations are Unsorted.
- **Where imported entries go:** a new one follows the rule for its site here, else the project name in the file. One that is already here keeps its project.
- **Links** to observations that were not moved are dropped and listed. Screenshot files are not in an export.
- **Refused, nothing written:** a damaged store on this side, an unknown project or ID, a choice that matches nothing, an `--out` file that exists, and `pull --project` from a source too old to filter.

## Backup and restore

An export moves some notes between stores. A backup keeps the whole store: the observations, the raw log, the project rules and the images.

```bash
diagnose.py observations backup --out ~/backups/obs-2026-12-24        # a new or empty folder, outside .diagnostics/
diagnose.py observations restore ~/backups/obs-2026-12-24             # checks every file and shows what would change; writes nothing
diagnose.py observations restore ~/backups/obs-2026-12-24 --apply     # into a store without data
diagnose.py observations restore ~/backups/obs-2026-12-24 --apply --replace
```

- **Privacy:** screenshots and notes can show personal data, and the backup has site and project names. Keep the folder private; never commit or share it. The access token is never in it, and a restore keeps the store's own token.
- **Restore replaces, it does not merge.** The preview names the observations that only the current store has. The replaced files stay in `.diagnostics/replaced-<time>/`; delete that folder when you no longer need it.
- **Stop the app or sidecar before `--apply`:** a note saved during the restore can be lost.
- **Refused, nothing written:** a damaged or empty store to back up, a backup with a changed or missing file, and a store that holds data without `--replace`.
- **Agents:** show the preview to the user and add `--replace` only when they say yes.

## Link a store

When a repository's observations are kept in another folder (for example a sidecar next to the app), link that folder. The commands that follow the link use the first of these that is set:

1. the environment variable `FRONTIER_OBS_STORE`;
2. the first non-empty, non-comment (`#`) line of `.diagnostics/observation_store` in the repository that holds the plan;
3. the repository itself.

The value is the folder that **contains** `.diagnostics/`, absolute, relative to the repository, or starting with `~`:

```bash
mkdir -p .diagnostics && echo "/path/to/sidecar" > .diagnostics/observation_store
```

In Windows PowerShell 5 write the file with `Set-Content -Encoding utf8`; `>` writes UTF-16, which is reported as unreadable.

- The path is different on every machine: never commit it (`git check-ignore .diagnostics/observation_store` must print the path).
- **Follow the link:** `plan_engine.py advance`, `brief`, `audit-brief`, `observations list`, `observations show`, `observations export`, `observations backup`, and `observations projects`, `observations import` and `observations restore` (with `--apply` they refuse and name the `--path` to add). Each names the linked store in its output; the `observations` ones print the name on stderr with `--json`. For these an explicit `--path` always means that folder, link or not; for the briefs `--path` is the repository, so its link is followed.
- **Do not follow it:** every other `observations` command (`add`, `triage`, `resolve`, `pull` and the rest). Pass `--path <store>`; the commands in the `advance` banner already carry it. When the ID is not in the repository, the error names the linked store and the `--path` to use. The same number can be a different observation in each store, so pass `--path` even when the ID exists here. `add` and `pull` without `--path` say on stderr that they saved in the repository.
- **A linked store that is missing or unreadable** is never replaced by the local one, where the same number may be a different observation. `advance` prints `OBSERVATION STORE NOT READ` with the IDs it could not check, and continues; the briefs show `UNAVAILABLE (reason)`; `list` and `show` exit 2.

## Screenshots (capture cascade)

The HUD "Capture" action (picked element or full page) stores up to 5 images per observation under `.diagnostics/screenshots/` (never commit). Per capture the first tier that works wins and is recorded in `screenshots[].tier`, with the earlier tiers' reasons in `failures[]`:

| Tier | Where | Works when | Limit |
| :--- | :--- | :--- | :--- |
| 1 | In page, direct | Same-origin content | Closed shadow roots and cross-document iframes unsupported; `<video>` is one frame. Web fonts the page loaded are embedded and a picked element gets its ancestors' background; a font, or a background image behind the element, that cannot be captured is named in `failures[]` |
| 2 | In page, CORS retry | Cross-origin image whose host sends `Access-Control-Allow-Origin` | none extra |
| 3 | Sidecar fetch (`fetch_url`) | Cross-origin image, **public** URL, no login | The HUD tries it automatically for a cross-origin `<img>` it cannot read (tier 2 failed), before the tier 5 placeholder; if the sidecar refuses, the placeholder records `tier3: <code>` in `failures`. Public `http`/`https` only; no cookies; PNG/JPEG/GIF/WebP up to 5 MiB; 8 s; 3 redirects |
| 4 | CDP clip: `observations capture --id <ID> [--url <page>] [--debug-port N] [--full]` | Authenticated or DRM-free media the browser can render; needs the browser debug port | Needs `chrome://inspect/#remote-debugging` (auto-discovered via `DevToolsActivePort`), or a browser started with its remote-debugging-port option set to N, passed as `--debug-port N`; the `edge://inspect` toggle alone gives no fixed port, so `--debug-port` will not work with it. Needs an open tab of the observation's page, on its site when that is known (`--url` overrides both); may show "Allow remote debugging?". The HUD is hidden (`display:none`) during the clip and restored afterwards. If the stored selector matches nothing the command says so; re-run with `--full` for the whole page |
| 5 | Placeholder | Everything failed | No file; `capture_failed` says why |

Each shot keeps the `selector` it was taken from. Capture picked (drawer) and Shot picked (dialog) skip a picked element that already has a shot, stored, uploading or queued, and say "Capturing 1 new of 3 picked"; when every pick has one they shoot nothing and say so. Old shots without a `selector`, and shots marked for removal, never block a capture. Full page and agent captures (`request-capture`) never skip.

Tier 3 security (a web page chooses the URL, so the sidecar treats it as hostile): the host is resolved once and **every** address must be globally routable (loopback, private, link-local and cloud-metadata ranges are refused with `403 forbidden_target`); the connection is pinned to that address (no DNS rebinding); redirects are re-validated per hop; SVG and anything that is not image bytes is refused; the image is stored, never echoed back. Because loopback is refused, a locally served app image never uses tier 3 (it is same-origin, so tier 1 or 2 already handles it).

A click on a shot's preview or its "Shot N" label, in a drawer card or in the edit dialog, opens the picture large. Left and right arrows walk the shots that have a picture; Escape, the x or a click outside the picture closes it. **Copy path** copies the full path of the file. **Copy image** shows only for a PNG on a secure page (https or localhost), because browsers copy nothing else. **Open in new tab** needs pop-ups allowed for the page.

**Show in folder** and **Open in default app** appear only when the store may start programs, which is off by default. To turn them on, start the app or sidecar with both switches: `FRONTIER_OBS_ALLOW_OPEN=1` and `FRONTIER_OBS_REQUIRE_TOKEN=1` (see [Access token](./observation-connector-contract.md#access-token)). They act on the computer that runs the store and only on images in its screenshots folder. On Linux, Show in folder opens the folder without selecting the file. With the snippet, scripts on the page you debug can read the token and so could ask for this too; the browser extension keeps the token from them.

Privacy: screenshots contain whatever the captured element showed (names, grades, personal data). They stay on the machine under `.diagnostics/`; `observations pull` has no screenshot handling and copies no image files.

Live check on the host app (Edge, `/app/page`): **UNVERIFIED** until run; the result goes to `.frontier/scratch/obs_screenshot_capture/LIVE_RESULT.md`.

## Strict pages (browser extension)

A page with Trusted Types or a tight `connect-src` blocks the HUD snippet. The extension (Chrome and Edge) runs the same HUD there without weakening the page's policy:

```bash
python "<skill_dir>/scripts/diagnose.py" observations extension --path .
```

1. Open `chrome://extensions` (`edge://extensions`), turn on Developer mode, choose **Load unpacked** and pick the printed folder.
2. In the options page set the store address (`http://127.0.0.1:<port>`) and, if the store requires one, the token from `.diagnostics/observation_token`. **Save and test** says whether the store answered.
3. Open a page and click the toolbar icon. A second click hides the HUD. It stays on through reloads of the same site; another site needs its own click. A `…` badge means it is loading: after a reload the HUD waits for the page to finish. A `!` badge means it could not start: hover for the reason.

After a skill update:

1. Restart the store (the app or sidecar) if its Python code changed: a running store keeps the old code, and one from before OBS-059 cannot report its build. Then run the command again. It prints the folder it built (default `<workspace>/.diagnostics/hud_extension`). With `--out`, it also names a build in the default folder, so you notice two copies.
2. On the extensions page press Reload on the entry loaded from that folder. The version there ends in a hash of the built files.
3. Reload the tab, then click the toolbar icon again. Reloading the extension turns the HUD off everywhere; tabs where it was on show an `off` badge until you click.

If you forget, the HUD still starts, and its status line says that the extension is not the build the store expects. The check runs each time the HUD turns on; a store that does not report its build gives no message.

- **Permissions:** the clicked tab only, plus the store on this machine. The service worker holds the token; the page and the HUD's own world cannot read it. The store needs no CORS headers for it.
- **Record** adds a script to the page only while it is on, because network, console, errors and `pushState` cannot be seen from outside the page. Stop puts the page's functions back. The first moments after clicking Record, until that script loads, have clicks only.
- **Limits:** the page could forge its own network, console and navigation events. Drafts are kept in the page's `localStorage`, as with the snippet. The Perf Monitor reports network and WebSocket numbers as unknown. Frames from another site are not reached. A pick that only shows while hovered (a card overlay) is shot as its container, and the status line says so. A page that already loads its own HUD is left alone.

## Agent captures (`request-capture`)

The agent can ask the person at the browser for a shot instead of asking them to click Capture: `observations request-capture --id <ID> --url <app or sidecar> [--selector S | --full] [--note N]` (flags and exit codes: [`cli-reference.md`](./cli-reference.md)). With neither flag it captures the observation's picked elements, like Shot picked.

1. The request waits on the store (`/capture-requests`, see the connector contract). Every visible HUD tab checks for one every 2 s; a tab in the background does not check, so a request nobody sees expires after 120 s.
2. A tab on the observation's page, where at least one target is shown, puts a banner at the top of the page: what will be captured, for which observation, the agent's note, and **Allow once**, **Allow for this session** or **Deny**. On another page, on the same path of another site, or when no target is shown, the banner names the page to open and offers only Deny; the HUD never navigates.
3. Allow claims the request (the first tab to answer wins; the others drop their banner), captures with the same code as Shot picked, uploads, and tells the agent `captured` with the shot number and tier. Deny tells it `denied`. The CLI waits for that outcome.

Limits, enforced by the store: one request at a time, 5 created a minute, and none on an observation that already has 5 shots. An agent capture never deletes a stored shot: just before uploading the HUD reads the count again and keeps only what fits under 5 (the outcome says how many were skipped), and each upload carries `no_evict`, so if another tab or the CLI adds a shot meanwhile the store refuses the upload (`409 shot_cap`) instead of dropping the oldest. The outcome is `captured` when at least one shot was stored (its message says what was refused) and `failed` when none was. A claimed request gets 30 s more to finish uploading.

Privacy: nothing is captured without a click in that tab. **Allow for this session** lasts until the page reloads and then asks again; it is never stored. The banner shows the selectors or "the full page" before you allow it, so check what is on screen first: a full-page shot contains everything visible, the HUD included. The checks never show up in a recorded trace (they use the fetch the recorder saved, not its wrapper), but until the first Record they go through the page's `fetch`, so an app that intercepts fetch sees a request every 2 s.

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
- Opening an observation in the HUD dialog parks whatever was unsaved there; Save or Cancel brings it back. It survives a reload, except queued screenshots (the status line says how many were lost).
- HUD contract v1: `MAX_MESSAGE=4000` characters per observation message and a `traces[]` array of timelines (`PATCH` `add_trace`, deduped by `recording_id`); see `observation-connector-contract.md`.

## Performance Inspector (`hud_perf.js`, `attach-perf`, `diagnose.py perf`)

1. **In-browser Perf Monitor (`hud_perf.js`)**: click **Perf** in the HUD bar (opt-in; zero `rAF`, observer, timer, or network wrapper overhead while off). While enabled it collects `rAF` FPS (`fps`, `fps_avg`, `fps_min`), Long Tasks (`PerformanceObserver('longtask')`), same-origin `fetch`/XHR p95 latency (excluding `/api/diagnostics/`), WebSocket message rate, and optional host `GET /api/diagnostics/perf` JSON via the **Server** button. Cards display attached `perf_snapshot` summary chips and show **Attach Perf** while the monitor is active; creating a new observation while active also attaches `perf_snapshot`.
2. **CLI attach (`observations attach-perf`)**: attach a compact `perf_snapshot` JSON summary directly to any local observation:

   ```bash
   python "<skill_dir>/scripts/diagnose.py" observations attach-perf --id OBS-001 --perf-json '{"fps":42,"long_tasks":3,"fetch_p95_ms":180}'
   python "<skill_dir>/scripts/diagnose.py" observations attach-perf --id OBS-001 --perf-file perf.json
   ```

   Payloads are redacted (`value`, `password`, `authorization`, `cookie` stripped) and capped at 8 KiB.
3. **Stdlib empirical bottleneck recipe (`diagnose.py perf`)**:
   - Thread-stack sampling (`sys._current_frames()`, grouped by thread + hot call chains):
     `python "<skill_dir>/scripts/diagnose.py" perf sample-stacks --samples 20 --interval-ms 25 --max-frames 8 --top 10 --json`
   - SQLite read-only table row counts and `EXPLAIN QUERY PLAN` full-table-scan detector (single `SELECT`/`WITH` queries only):
     `python "<skill_dir>/scripts/diagnose.py" perf db-audit --db app.db --query "SELECT * FROM events WHERE user_id = 1" --json`

## Multi-page (MPA) session persistence

In multi-page apps (such as Django templates), full-page navigations clear in-memory HUD state. The HUD persists active sessions across reloads with a versioned (`v: 1`) JSON envelope in `window.sessionStorage`, keeping SPA `pushState` flows unaffected.

- **Storage key & scope**: stored per browser tab and origin under `frontier_hud_session_v1:<origin>` (or `frontier_hud_session_v1:<origin>:<project>` when `window.__FRONTIER_OBS_PROJECT__` is set). Payloads pass through `H.scrub` before saving, dropping `value`, `password`, `authorization`, and `cookie` fields. If `sessionStorage` is blocked or throws in sandboxed or privacy contexts, the HUD falls back silently to in-memory state with zero uncaught errors.
- **What persists across reloads**:
  - **UI state & draft metadata**: `panelOpen`, `activeTab`, `drawerOpen`, and lightweight draft metadata (editing ID, kind, and whether message/picks/related entries are present; full unsaved composer text remains in `localStorage`).
  - **Active Record sessions**: recording ID, start timestamp (`t0`), window metadata, current timeline and closed parts, capture options (`recSnap` / click timing), and last page path. Loading a different path automatically appends a `nav` event and resumes capture without duplicating listeners.
  - **Active Perf Monitor sessions**: enabled toggle, elapsed window, Long Task counts/totals/max, rolling FPS and frame-delta samples, rolling same-origin `fetch`/XHR latency samples and counts, WebSocket message count, and the optional `/api/diagnostics/perf` server snapshot.
  - **Flush timing**: `record` and `perf` register `pagehide` and `beforeunload` flushers (`ui` and `draft` do not). Typing in `[data-a=msg]` or changing `[data-a=kind]` saves full composer text to `localStorage` rather than immediately updating `sessionStorage` draft metadata (which updates on `updateUi` / state transitions). SPA `pushState` navigations do not trigger duplicate hydration.
- **Drawer/panel reopen UX & extension parity**:
  - If the drawer was open on the previous page, it reopens automatically on the next page.
  - When an active `Record` or `Perf` session resumes, the HUD panel opens automatically and displays a continuation badge (`Resumed[ from <prev-path>]: Record <id> (<count>) [+ Perf]`) until stopped or saved. When idle (no saved session), the HUD stays closed with zero flicker.
  - In the browser extension (`bridge.js`), a resumed active recording automatically restarts the page tap on reload.
- **Storage bounds**:
  - Recording traces: up to 50 events per part and 5 parts (250 events max).
  - Perf Monitor: rolling caps of 60 FPS / frame-delta samples (`SESSION_MAX_FPS`) and 200 latency samples each for `fetch` and `xhr` (`SESSION_MAX_SAMPLES`).
- **Reset semantics**:
  - Clicking **Stop** on a recording (or clearing pending traces while not recording) clears the persisted `record` slice.
  - Toggling **Perf** off clears the persisted `perf` slice.
  - **Save** / logging an observation clears both `draft` and `record` slices; if a resumed Perf Monitor is still active, its continuation badge (`Resumed: Perf`) stays visible until Perf is toggled off.
  - Closing the panel and drawer on the default `composer` tab clears the `ui` slice. When all slices (`ui`, `draft`, `record`, `perf`) are empty, the `sessionStorage` key is removed. Closing the tab clears `sessionStorage` automatically.
- **Downstream vendored app re-sync**: after upgrading the skill, re-sync any downstream app using a vendored HUD copy (`_diagnostics_vendor/`) so `hud_session_state.js` and updated `hud_*.js` assets are copied in:

  ```bash
  python "<skill_dir>/scripts/diagnose.py" observations install --path . --write --vendor --force
  ```

  Browser extension users should rebuild with `python "<skill_dir>/scripts/diagnose.py" observations extension --path .` and reload the unpacked extension.

## Privacy

Observations stay in `.diagnostics/` (gitignored) and never leave the machine. The server drops `value`, `password`, `authorization` and `cookie` fields and stores no request or response bodies. `pull` refuses non-loopback URLs unless `--allow-remote`, and then warns. Never enable the flag outside local development, and do not paste raw observation data into external services.
