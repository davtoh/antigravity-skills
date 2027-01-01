# Observation Connector Contract (Wire Contract v1)

The standard an app implements so the DevTools HUD can post what a human sees while debugging, and the agent can later read it (`diagnose.py observations list`, `observations pull`). Machine-readable shapes: [`observation_contract.schema.json`](./observation_contract.schema.json).

Run commands as `python "<skill_dir>/scripts/diagnose.py" ...` where `<skill_dir>` is the `system-diagnostics` folder.

## Rules

- Base path `/api/diagnostics`. Routes exist only when env `FRONTIER_DEBUG_OBSERVATIONS=1`; otherwise every route answers `404`.
- Loopback clients only (`127.0.0.1`, `::1`); anything else gets `403`.
- Optional access token (off by default): with env `FRONTIER_OBS_REQUIRE_TOKEN=1`, every route except `/health` and `/hud.js` answers `401 unauthorized` unless the request carries the right `X-Frontier-Obs-Token`. See [Access token](#access-token).
- Every response carries `X-Diagnostics-Contract: 1`.
- Errors are JSON `{"error": "<code>", "message": "..."}` with codes `invalid_json`, `invalid_record`, `payload_too_large`, `forbidden`, `not_found`, `unsupported_media_type`, `unauthorized`, for capture requests `request_pending`, `rate_limited`, `shot_cap`, `request_closed`, for opening a shot `open_failed`, and for tier 3 screenshot fetches `forbidden_target`, `fetch_failed`, `fetch_timeout`.
- The server drops any field named `value`, `password`, `authorization` or `cookie`, caps the record of one request at 64 KB, `message` at 4000 chars (raised from 500, OBS-101), `timeline` at 50 events, `elements` at 20 selectors and `related_ids` at 30 `OBS-NNN` links.
- `traces[]` holds at most 10 traces, newest last; the newest mirrors legacy `recording_id`/`window`/`timeline` (OBS-109). A request that would go over 10 answers `400 invalid_record` and changes nothing (OBS-052; older stores dropped the oldest trace).

## Routes

| Route | Success | Errors |
| :--- | :--- | :--- |
| `GET /health` | `200 {"schema":1,"enabled":true,"contract_version":1,"store":"ok","selective_transfer":true,"extension_build":"1a2b3c4d"}`; `selective_transfer` (additive, OBS-057) says that the store knows the [export and import choices](#choosing-what-to-move); `extension_build` (additive, OBS-059) is the hash of the browser extension that the store's sources build, which the extension compares with its own; it is left out when those sources are absent (a vendored copy) and by older stores | n/a |
| `POST /observation` | `201` new, `200` deduplicated, `200` with `"dry_run":true` when `?dry_run=1` (nothing stored) | `400 invalid_json\|invalid_record`, `403`, `413`, `415` |
| `GET /observations` | `200` list (`status` default `active`, `kind`, `sort` `recent`\|`id_asc`\|`id_desc`, `limit` default 20, max 200); `count` is the rows sent, `total` (additive; older stores leave it out) is every entry that matches the filters, and `truncated` is `true` when `total` is over `limit`; the filters `project`, `page` and `q` and the fields they add are in [Projects](#projects); rows include `uid` (`null` on old records), `site` (additive, see [Site](#site); empty or `null` when unknown), `linked_plan` and a `traces[]` summary (`recording_id`, `window`, `count`, `group` and `part` for a recording in parts, and `slow` when clicks were timed) | `400 invalid_record`, `403` |
| `GET /observations/export` | `200` redacted JSON export bundle (`status` default `all`, optional `kind`, `Content-Disposition: attachment`); `site` and `project` are left out of every entry unless `?site=1` asks for them; `project`, `page` and `id` [choose entries](#choosing-what-to-move) | `400 invalid_record` (also a choice that is unknown or matches nothing), `403` |
| `POST /observations/import` | `200 {"schema":1,"imported":N,"updated":M,"skipped":K,"dropped_links":[{"id":"OBS-014","link":"OBS-002"}],"projects":[{"name":"My app","imported":N,"updated":M,"skipped":K}],"total":T}` validated/redacted merge; `dry_run=1` and `project` [preview and choose](#choosing-what-to-move); the bundle is at most 8 MiB (`413` above that) and 5000 items, and each item at most 1 MiB, because a stored entry grows over several requests (`400` that names the item, nothing saved; older stores refuse an item over 64 KB) | `400 invalid_json\|invalid_record`, `403`, `413`, `415` |
| `GET /observations/{id_or_fingerprint}` | `200` full entry | `404`, `403` |
| `PATCH /observations/{id_or_fingerprint}` | `200` updated full entry (edit message/kind, attach `elements`/pick/trace, link `related_ids`, update status) | `400 invalid_json\|invalid_record`, `403`, `404`, `413`, `415` |
| `DELETE /observations/{id_or_fingerprint}` | `200 {"deleted":true,"id":"OBS-001"}` | `404`, `403` |
| `POST /observations/{id_or_fingerprint}/screenshot` | `201` screenshot summary `{"n","path","bytes","ts","tier","size","dpr","failures","tag","rect","selector"?}`; body `{"png":"<base64>","tier":1-5,"size":{"w","h"},"dpr","failures":[],"tag","rect","capture_failed","selector"?}` (omit `png` for a tier 5 placeholder; send `fetch_url` instead of `png` for tier 3; `"no_evict": true` refuses at 5 shots instead of dropping the oldest; `selector` is optional, additive and capped at 500 chars: the element the shot was taken from, so the HUD's Capture picked skips picks that already have a shot; shots stored without it still load) | `400 invalid_json\|invalid_record`, `403` (also `forbidden_target`), `404`, `409 shot_cap` (only with `no_evict`), `413` (body over 8 MiB or image over 5 MiB), `415` (not JSON, or the image is not PNG/JPEG/GIF/WebP), `502 fetch_failed`, `504 fetch_timeout` (tier 3 only) |
| `GET /observations/{id_or_fingerprint}/screenshot/{n}` | `200 {"id":"OBS-001","n":2,"type":"image/png","data":"<base64>","file":"<absolute path>","open":false}`, `Cache-Control: no-store`; `open` (additive, OBS-049) is `true` when the `open` route below is allowed; `type` can also be `image/jpeg`, `image/gif` or `image/webp` (tier 3); `file` (additive, OBS-049) is the image's path on the store's machine, for the HUD's Copy path: it is in this answer only, never in a list, an export or the catalog | `404` (unknown observation, unknown or non-integer `n`, a tier 5 placeholder, or an image file that is missing or outside the screenshots folder), `403` |
| `DELETE /observations/{id_or_fingerprint}/screenshot/{n}` | `200 {"deleted":true,"id":"OBS-001","n":2}`; removes the `screenshots[]` entry and its image file (a tier 5 placeholder has no file) | `404` (unknown observation, unknown or non-integer `n`), `403` |
| `POST /observations/{id_or_fingerprint}/screenshot/{n}/open` | `200 {"opened":true,"id":"OBS-001","n":2,"in":"folder"}`; body `{"in":"folder"\|"app"}`; starts the file manager or the default app on the store's machine (additive, OBS-049). The file comes from the catalog with the checks of the `GET` route, never from the request, and the command is a fixed argument list, never a shell | `403` unless the store runs with both `FRONTIER_OBS_ALLOW_OPEN=1` and `FRONTIER_OBS_REQUIRE_TOKEN=1`, `400 invalid_json\|invalid_record`, `404` (as `GET`), `413`, `415`, `500 open_failed` (no program started, or it failed at once) |
| `POST /observations/{id_or_fingerprint}/attachment` | `201` attachment summary `{"n","path","filename","ext","type","bytes","origin","ts"}`; body `{"filename","data_url"\|"data"\|"content","origin"?}`; stores allowlisted files (`.txt`, `.log`, `.json`, `.csv`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, max 5 MiB raw / 8 MiB JSON) under `.diagnostics/attachments/` | `400 invalid_json\|invalid_record`, `403`, `404`, `413`, `415` |
| `GET /observations/{id_or_fingerprint}/attachment/{n}` | `200 {"id","n","filename","type","bytes","data":"<base64>","file":"<absolute path>"}`, `Cache-Control: no-store` | `404`, `403` |
| `DELETE /observations/{id_or_fingerprint}/attachment/{n}` | `200 {"deleted":true,"id","n"}` | `404`, `403` |
| `POST /capture-requests` | `201` request `{"request_id":"REQ-<8hex>","obs_id","page_path","site","full","targets":[selectors],"note","status":"pending","created_at","expires_at","expires_in","result":null}`; body `{"obs_id","selector"?,"full"?,"note"?}` (neither `selector` nor `full`: the observation's picked elements) | `400 invalid_json\|invalid_record`, `404`, `409 request_pending` (one live request), `409 shot_cap` (observation has 5 shots; the request is stored as `refused`), `413`, `415`, `429 rate_limited` (5 per 60 s) |
| `GET /capture-requests/next` | `200 {"request": <oldest pending request> \| null}` (the HUD polls this) | `403` |
| `GET /capture-requests/{request_id}` | `200` request; `status` is `pending`, `claimed`, `captured`, `denied`, `failed`, `expired` or `refused`; `result` is `{"n","tier","message"}` when captured, else `{"message"}` | `404`, `403` |
| `POST /capture-requests/{request_id}/claim` | `200` request with `status:"claimed"` (the user allowed it in this tab) | `404`, `409 request_closed` (not pending; body carries `request`), `409 shot_cap` |
| `POST /capture-requests/{request_id}/complete` | `200` request; body `{"outcome":"captured"\|"denied"\|"failed","shot":{"n","tier"},"message"}` (`shot` only for captured, which needs a claim first) | `400 invalid_json\|invalid_record`, `404`, `409 request_closed`, `413`, `415` |
| `GET /hud.js` | `200 application/javascript`, `Cache-Control: no-store` | `403` |

`PATCH` trace ops: `{"add_trace": {"recording_id", "window", "timeline"}}` appends (deduped by `recording_id`), `{"remove_trace": "<recording_id>"}` removes one, `{"traces": [...]}` replaces the list. With both `remove_trace` and `add_trace` in one patch, the removal comes first. Patching legacy `recording_id`/`window`/`timeline` keeps `traces[]` in step; a deduplicated `POST` adopts the first trace and merges `related_ids`. `traces` is also exported, imported and pulled.

Recordings in parts (additive, OBS-052): a recording of more than 50 events is stored as up to 5 traces. Each part has its own `recording_id`, and adds `group` (the ID of the whole recording, 1 to 64 letters, digits, `-`, `_` or `.`) and `part` (1 to 5). The two fields come together; a wrong value answers `400`. The event time `t` counts from the start of the whole recording, and every request made during it carries the `group` in `X-Debug-Recording-Id`. `window.full: true` on the last part means that the recording stopped because it was full. Each part counts toward the 10 traces. Older stores drop `group` and `part` and keep the parts as separate traces.

See [Identity](#identity) for how import and pull match observations and rewrite links.

Screenshots (additive, v1 readers can ignore them): the HUD captures in the page and uploads the PNG; the server validates the PNG magic bytes, writes `.diagnostics/screenshots/<OBS-id>-<n>.png` and keeps a `screenshots[]` summary (max 5, oldest dropped with its file) on the entry. The capture cascade, first success wins, recorded in `tier`: 1 in-page direct, 2 in-page after a CORS retry, 3 sidecar fetch (`fetch_url`: public http/https image only, see `observations.md`), 4 CDP clip capture (`diagnose.py observations capture`), 5 placeholder (no file, `capture_failed` says why). Only `GET .../screenshot/{n}` answers with image bytes, in base64 inside JSON because the browser extension relays bodies as text (additive, OBS-037); the HUD calls it for the shots of an open card, so previews survive a reload. `DELETE .../screenshot/{n}` removes one shot; the image file is only unlinked when it lies inside `.diagnostics/screenshots/`.

Capture requests (additive, OBS-017): an agent asks for a shot with `diagnose.py observations request-capture`; the HUD shows the request, the user allows it once, for the session (until the page reloads) or denies it, and the HUD captures with the same code as Shot picked / Full page, uploads through `POST .../screenshot`, then completes the request. Requests are stored in `.diagnostics/capture_requests.json`, pruned after 10 minutes. A pending request expires 120 s after it was created; a claimed one gets 30 s more to finish. `site` is the observation's [site](#site), empty when unknown (additive, OBS-054). When a known site, the page path or the selector does not match, the HUD names the page to open and leaves the request pending; it never navigates. An agent request never deletes a shot: it is refused at creation and again at claim when the observation already has 5.

Timeline events (additive, OBS-020, v1 readers can ignore the new fields): every event is `{"t": ms since Record, "type", "target"}` in one time-ordered list. Types: `click` (selector), `nav` (path), `fetch` (path and query keys only) with `method`, `status`, `ms` and, when `status` is 0, `reason` (`abort`, `timeout` or `network`; never a body), `console` with `level` (`error`, plus `warn` and `log` when the user chose "also warn / log"), and `error` (an uncaught error or an unhandled promise rejection). The HUD's Record ▾ menu turns Clicks, Network, Console (which covers `console` and `error`) and Navigation on or off; the trace `window` then lists the chosen ones in `types` and, with warn/log on, `console_levels`. Each type has its own limit, the same in the HUD and the server (`observation_traces.TYPE_LIMITS`): click 15, network 15, console 10, nav 10, any other type 10, 50 in all. The limits only apply once a timeline is full, so a recording of clicks alone still keeps 50 clicks. In the HUD, each event past 50 removes the oldest event of the type furthest over its limit. Over 50 the server keeps each type's newest events up to its limit, gives any room left to the newest dropped events, and drops events of other types first. Console warn/log text is kept as the page wrote it (200 characters at most, not redacted), so turn it on only where logs hold no secrets. A timeline of 50 or fewer, which covers every trace stored before OBS-020, loads unchanged, and events without the new fields still load.

Performance snapshot (additive, v1 readers can ignore it): a record may carry `perf_snapshot`, an object of page metrics or `null`. The server keeps only the metric names in `ALLOWED_PERF_KEYS` (`observation_perf.py`) and answers `400 invalid_record` when none is recognised or the result is over its size cap.

Click timing (additive, OBS-034, v1 readers can ignore it): with Record ▾ > Clicks > "with timing" on (off by default), the trace `window` has `timing` (the `PerformanceObserver` entry types this browser offers; empty means none) and a `click` event can have `perf`: `step` (`script`, `render` or `request`), `ms`, `name` and `link` for its slowest step, then the numbers behind it: `inp_ms` (click to next paint), `script` (`name`, `invoker`, `source` path, `ms`, `forced_layout_ms`), `render_ms` (style, layout, paint and other browser work: long-frame time outside scripts) and `request` (`target` path and query keys, `ms`). `link` is `during` for work that started in the click itself and `after` for work that started within 1 s of it and before the next click; an `after` step is named slowest only when nothing in the click took 50 ms, and it can be unrelated (a page that polls). A click with no `perf` had no measured step. Not seen: frames under 50 ms, requests still open at Stop, and requests made inside an iframe. `GET /observations` lists the timed clicks of each trace in `slow` (`target`, `step`, `ms`, `name`; the newest 15).

The HUD sends `X-Debug-Recording-Id: rec-<6hex>` on every same-origin fetch/XHR while recording, also when Network is off. An app that wants exact correlation stamps that value into its exception traces.

The HUD also sends `X-Diagnostics-Client: hud` on every store request (`GET`/`POST`/`PATCH`/`DELETE`), distinguishing interactive HUD traffic from CLI or automated callers (for example, so hosts can apply appropriate CSRF checks on mutating browser requests).

Optional extension (`GET /api/diagnostics/perf`): a host app may expose a read-only `GET /api/diagnostics/perf` endpoint returning a compact JSON object of server-side metrics (for example queue depths, active worker counts, or recent SQLite/handler p95 timings). The HUD **Perf Monitor** calls it only when the user clicks **Server** while Perf Monitor is enabled, and degrades cleanly (`server: null`) when the host returns `404` or is unreachable.

## Identity

`OBS-NNN` is a label inside one store: two machines both have an OBS-002. `uid` is the permanent identity that travels with an observation (additive, v1 readers can ignore it). The server creates it, and `POST` and `PATCH` ignore a client-sent one. It is an opaque string of 8 to 64 characters from `A-Z a-z 0-9 _ -`; a malformed one counts as missing. Observations created before uids have none and adopt one when they match a record that does.

Import and pull look for the local observation in this order:

1. Same `uid`.
2. Same `fingerprint`, even with two different uids: the same finding logged on two machines becomes one, and the local `uid` stays.
3. Same ID **and** same `first_seen`, only when at least one side has no `uid` (for an observation that came from a source, the ID it had there).

Steps 2 and 3 never join two known, different sites (see [Site](#site)); the same `uid` does, and the local site stays.

Anything else is new and gets the next local ID. The ID alone never matches. IDs are never reused, even after deleting the newest observation (the catalog keeps `highest_id`).

`related_ids` are translated to the local IDs of the observations in the same import or pull. A link to an observation that is not among them (or whose ID appears twice for different observations) is dropped and listed in `dropped_links`: `id` is the local observation, `link` the ID it had at the source. When a list is incomplete this way, an import keeps the links the local observation already has. Pull sets links only on new observations.

One import or pull matches each local observation at most once (except a repeated `uid`), so two observations of one source never merge into one.

Pull changes the wording of an observation (kind, page, message, elements) only when the source is proven newer. Each edit adds an opaque ID to `revisions` (oldest first, at most 100) and the list travels with the observation; `same_wording` names other revisions in it that stand for the current wording, and `wording_key` is a hash of that wording, so an edit made by software that does not know `revisions` is still noticed. All three are server-created and read-only for clients.

| What the histories show | Pull does |
| :--- | :--- |
| The source's history contains what is said here now | takes the source's wording |
| The local history contains what the source says now | nothing (the source is a stale copy) |
| Same wording, separate histories | joins the histories |
| Anything else: both edited, or a source without `revisions` that says something new | keeps the local wording and lists the pair in `conflicts` |

A `conflicts` item has `id` (local), `source_id`, `version` and the two sides (`ours`, `theirs`). It is listed on every pull until someone decides (`ours`, `theirs` or `both`; see [`observations.md`](./observations.md#when-pull-cannot-tell-which-side-is-newer)) or both sides say the same. A source that sends no `revisions` works: new wording there is always listed, never taken. If it goes back to something this observation said before, that looks like a stale copy and is not listed. Importing a file is an explicit choice and always replaces the local wording.

## Site

`site` is where the page was: `http` or `https`, host and port, such as `https://host.example.test` (additive, OBS-054; v1 clients can leave it out). The server lowers the case and drops a default port, and never keeps a user, path or query. An opaque or malformed value (`null`, a `file:` page) is stored as empty, which means unknown, and the record is still accepted.

The site is not part of the `fingerprint` or of the wording, so older records and stores keep matching. It is compared next to the fingerprint:

| New record | Counts on |
| :--- | :--- |
| Known site | the observation of that site, else one without a site (which then takes this site), else a new one |
| No site | the most recently seen observation with that fingerprint |

So two observations can share a fingerprint. A route or command that is given such a fingerprint refuses (`400 invalid_record`, CLI exit 2) and lists the IDs; use an ID. The same answer is given, and nothing is written, when the store's catalog file is damaged. A site can identify a client: an export leaves it out unless asked, and a pull keeps it. `PATCH` ignores `site`.

## Projects

Additive (OBS-055, OBS-056). The project of an observation is its own label, else the project that a rule gives to its [site](#site), else `Unsorted`. Rules live in the store, in `.diagnostics/observation_projects.json` (`{"schema": 1, "rules": {"<site>": "<project>"}}`), and are set with `observations projects`. The project is worked out for each answer, so a changed rule moves every observation of that site at once.

`GET /observations` applies these filters to the whole store, before `limit`:

| Query | Keeps |
| :--- | :--- |
| `project=<name>` | that project, in any case; `Unsorted` for the rest |
| `project=@site&site=<origin>` | the project that a rule gives to that site; everything when no rule does |
| `page=<key>` | that page: the part from `#` on when the path is empty or `/`, else the path with its hash |
| `q=<text>` | the text in the ID, message, page path or a selector, ignoring case |

The answer adds `project` (the filter used, empty for every project), `projects` (`name` and `count` of each project for the `status` and `kind` asked, `Unsorted` last), `pages` (the page keys in the chosen project) and, only when the rules file cannot be read, `projects_error`; every observation counts as Unsorted then, unless it has its own label. Each row adds `project`. A store that sends no `projects` ignores the filters, so the client has to filter what it loaded.

A project name can identify a client: an export leaves it out unless `?site=1`. `POST`, `PATCH` and pull ignore a `project` that is sent to them; an import uses it for new entries only.

### Choosing what to move

Additive (OBS-057). **An older store ignores these parameters**: it would export everything, and save everything instead of showing a preview. Use them only when `GET /health` answers `"selective_transfer": true`.

| Parameter | Request | Effect |
| :--- | :--- | :--- |
| `project=<name>`, `page=<key>` | export | only the entries that match both |
| `id=<OBS-NNN>` (repeatable) | export | only these; not together with `project` or `page` |
| `dry_run=1` | import | the same answer with `"dry_run": true`, and nothing is saved |
| `project=<name>` (repeatable) | import | takes only these projects; one that the file does not have is `400` and nothing is saved |

In the answer of an import, an entry that is already in the store counts under its project there and never changes project. A new one counts under the rule for its site, else the project name in the file, else `Unsorted`. The name in the file becomes the label of the new entry only when no rule covers its site. An entry that is not picked still keeps its match, so a picked one never merges into it. With `?site=1` an export writes the project that a rule gives, not only a label.

## Access token

**When to turn it on:** whenever the store answers pages from another origin (a sidecar with CORS open to any site). Loopback only proves the request came from this machine, and a browser on this machine runs every site you visit. Without a token, any open page can list, add, edit or delete your observations. A connector served by the app itself, with no CORS headers, can stay on the default (off).

1. Start the app or sidecar with `FRONTIER_OBS_REQUIRE_TOKEN=1`. The first store request creates a random secret in `.diagnostics/observation_token` (git-ignored, owner-only file) and later runs reuse it. Delete the file to rotate it.
2. Set `window.__FRONTIER_OBS_TOKEN__ = "<value>"` before loading `hud.js`. The HUD sends it on every store request, and on `401` it says how to fix the snippet.
3. For the CLI, set env `FRONTIER_OBS_TOKEN` (preferred, stays out of shell history) or pass `--token` to `observations pull` and `observations verify-connector`.

A cross-origin server must also answer the `OPTIONS` preflight itself, because a preflight never carries the token, and list every header the HUD sends in `Access-Control-Allow-Headers`: `observation_routes.CORS_ALLOW_HEADERS` (`Content-Type`, `X-Debug-Recording-Id`, `X-Diagnostics-Client`, `X-Frontier-Obs-Token`). Build the list from that constant: a missing header fails the preflight, and the drawer then says "no answer from ... (Failed to fetch)". No response contains the token; compare it in constant time.

Limit: scripts on the page where you load the HUD can read `window.__FRONTIER_OBS_TOKEN__`. The token keeps out every other page, not the page you are debugging. The [browser extension](./observations.md#strict-pages-browser-extension) keeps it from that page too.

## Tier A: Python apps (uses the skill)

Preview and auto-detect the framework (non-destructive dry-run by default; pass `--write` to generate `diagnostic_bridge.py` with observations enabled, `--force` to overwrite an existing file, and `--url` to customize the printed `verify-connector` command):

```bash
python "<skill_dir>/scripts/diagnose.py" observations install --path .
python "<skill_dir>/scripts/diagnose.py" observations install --path . --write
```

| Scenario / Objective | Key Flags | Exact Runnable Command |
| :--- | :--- | :--- |
| Auto-detect & dry-run preview | `--path .` | `diagnose.py observations install --path .` |
| Apply auto-detected bridge | `--write` | `diagnose.py observations install --path . --write` |
| Self-contained vendored runtime | `--vendor --write` | `diagnose.py observations install --path . --vendor --write` |
| Override framework & target dir | `--framework`, `--dest` | `diagnose.py observations install --path . --framework django --dest myproject --write` |
| Machine-readable install plan | `--json` | `diagnose.py observations install --path . --json` |
| Scaffold directly via `traces` | `--scaffold`, `--with-observations` | `diagnose.py traces --scaffold fastapi --dest services --with-observations` |

`observations install` supports `--framework auto|django|fastapi|flask|generic`, warns if `.gitignore` is missing `.diagnostics/` (never modifies `.gitignore` silently), and refuses to overwrite an existing `diagnostic_bridge.py` (or `_diagnostics_vendor/` with `--vendor`) without `--force`. Passing `--vendor` copies the stdlib-only `observation_*.py` runtime closure and `hud_*.js` assets into `<dest_pkg>/_diagnostics_vendor/{scripts,assets}/` with a provenance `README.md`; the bridge checks `SYSTEM_DIAGNOSTICS_DIR` and external skill installs first and falls back to `_diagnostics_vendor/` only when none is found. Generated adapters enforce loopback-gated reads capped at `65537` bytes (64 KB + 1) by default and `8 * 1024 * 1024 + 1` bytes (8 MiB + 1) for `POST /observations/{id}/screenshot` and `POST /observations/import`.

**FastAPI** (`flask` calls `register_observation_routes(app)` the same way; `generic` exposes `handle_diagnostics_request(method, rel_path, query, headers, client_host, body)` for any router):

```python
from services.diagnostic_bridge import init_diagnostic_tracer, DiagnosticTraceMiddleware, register_observation_routes
init_diagnostic_tracer()
app.add_middleware(DiagnosticTraceMiddleware)
register_observation_routes(app)
```

**Django** (uses `@csrf_exempt` view `django_diagnostics_view` and loopback-gated body reads; routes omit trailing slashes so `APPEND_SLASH=True` is safe):

```python
# In apps.py / startup (global exception hooks)
from myproject.diagnostic_bridge import init_diagnostic_tracer, wrap_wsgi_application
init_diagnostic_tracer()

# In wsgi.py (optional WSGI trace middleware)
application = wrap_wsgi_application(application)

# In urls.py — BEFORE any catch-all or Wagtail routes (no trailing slash)
from myproject.diagnostic_bridge import get_diagnostics_urlpatterns
urlpatterns = [*get_diagnostics_urlpatterns(), *urlpatterns]
```

- **CMS / Redirect middleware ordering**: When a host uses redirect middlewares (such as Wagtail `RedirectMiddleware`), place a safe diagnostics redirect guard ahead of them so `/api/diagnostics/*` requests are never rewritten or intercepted by CMS redirect rules.
- **Logging configuration**: Avoid `LOGGING["disable_existing_loggers"] = True` in Django settings so one-time missing-engine warnings propagate instead of being silenced at startup.

Then enable `FRONTIER_DEBUG_OBSERVATIONS=1`, add `.diagnostics/` to `.gitignore`, and run `diagnose.py observations verify-connector --url http://127.0.0.1:8000`.

## Tier B: any language

Implement the table above against any storage and import with `observations pull --url http://127.0.0.1:<port>`.

## Check it

```bash
export FRONTIER_DEBUG_OBSERVATIONS=1
curl -i http://127.0.0.1:8000/api/diagnostics/health
curl -i -X POST -H 'Content-Type: application/json' -d '{"kind":"note","message":"hello"}' 'http://127.0.0.1:8000/api/diagnostics/observation?dry_run=1'
curl -i 'http://127.0.0.1:8000/api/diagnostics/observations?limit=5'
```

## Security notes

Data lands only in `.diagnostics/` (gitignored). Never enable `FRONTIER_DEBUG_OBSERVATIONS` outside local development; never store request/response bodies, cookies or credentials.
