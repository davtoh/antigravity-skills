# Frontier Debug HUD Browser Extension

Unpacked Manifest V3 extension for Chrome and Edge (Chromium 120+) that runs the Frontier Debug HUD on pages whose security policy (Trusted Types or tight `connect-src`) blocks the pasted snippet. It talks only to a local observation store on this machine (`http://127.0.0.1:<port>` or `http://localhost:<port>`).

## Pre-Run Check

Confirm your local observation store is reachable before opening a tab:

```bash
# Verify the store answers on loopback (replace <port> with your app or sidecar port)
curl -i http://127.0.0.1:<port>/api/diagnostics/health

# Full Wire Contract v1 conformance check (stores nothing)
python "<skill_dir>/scripts/diagnose.py" observations verify-connector --url http://127.0.0.1:<port>
```

If every route returns `404`, start the host app with `FRONTIER_DEBUG_OBSERVATIONS=1`. To install the bridge in a new Python app (Django, FastAPI, Flask, or generic), run `diagnose.py observations install --path .` (dry-run) and add `--write` to scaffold `diagnostic_bridge.py`.

## Install & Run

1. Open `chrome://extensions` (Edge: `edge://extensions`) and turn on **Developer mode**.
2. Click **Load unpacked** and choose this folder (the one containing `manifest.json` and this `README.md`).
3. Open **Details → Extension options** (right-click the toolbar icon → **Options**):
   - **Store address**: `http://127.0.0.1:<port>` (or `http://localhost:<port>`).
   - **Access token**: paste the contents of `.diagnostics/observation_token` from the store's workspace if the store runs with `FRONTIER_OBS_REQUIRE_TOKEN=1`; otherwise leave it blank.
   - Click **Save and test**.
4. Navigate to the page you are debugging and click the **Frontier HUD** toolbar icon.
   - Click again to hide the HUD.
   - It stays active across reloads of the same site; another site needs its own click.

## Toolbar Badge States

| Badge | Meaning | Action |
| :--- | :--- | :--- |
| *(empty)* | Off in this tab | Click the toolbar icon to turn the HUD on |
| `on` | Active in this tab | Click again to hide the HUD |
| `…` | Loading (waiting for the page to finish) | Wait briefly after a reload |
| `!` | Could not start (or moved to a different site) | Hover the icon for the reason, then click to retry |
| `off` | Extension was reloaded while the HUD was on | Reload the tab, then click the toolbar icon again |

## HUD Modes & Controls

### Composer (Log Observation)
- **Kinds**: `note` (general remark), `element` (specific UI element with **Pick**), `idea` (UX/feature suggestion), `error` (crash/throw), `network` (failed/slow request).
- **Pick**: click any page element to attach its CSS selector (`Esc` or click **Pick** again to cancel).
- **Record**: captures a trace of page activity. Clicking **Record** injects `tap.js` into the page's main world only while recording; **Stop** restores the page's functions. Open the **▾** menu next to **Record** (locked while recording, remembered per site) to toggle:
  - **Clicks** (optional **with timing**: records the slowest `script`, `render`, or `request` step per click; wait for the page to settle before **Stop**)
  - **Network** (`fetch`/XHR method, status, duration, and failure reason; never bodies)
  - **Console (errors)** (uncaught errors and rejections; optional **also warn / log** — up to 200 chars unredacted, use only when logs contain no secrets)
  - **Navigation** (`pushState`/route path changes)
  - Limit: up to 250 events per recording, saved in parts of 50 (each part counts toward an observation's 10-trace limit).
- **Shot picked / Full page**: captures PNG screenshots (up to 5 per observation) via a cascade:
  - **Tier 1**: in-page direct capture (same-origin content)
  - **Tier 2**: in-page CORS retry
  - **Tier 3**: sidecar fetch for public `http`/`https` images (no cookies, no loopback/private hosts)
  - **Tier 4**: CLI CDP clip (`diagnose.py observations capture --id <ID> [--debug-port N] [--full]`)
  - **Tier 5**: placeholder note recording why capture failed
  - **Shot picked** skips picked elements that already have a shot; **Full page** always shoots.
- **Drafts**: composer and drawer drafts stay in the page's `localStorage`.

### Observations Drawer
- Review, edit, confirm, reopen, resolve, link (`related_ids`), and delete stored observations.
- Filter by status (`Active`, `Resolved`, etc.), **Project** (per-site rules from `observations projects`), **Page**, and search text across the whole store.
- **Export / Import**: move all observations, one project, one page, or chosen cards (site/project names are omitted unless explicitly included).
- Click a shot thumbnail to open the full viewer (**Left/Right** arrows step through shots, **Esc** closes, **Copy path** copies the file path, **Copy image** works on `https`/localhost PNGs). **Show in folder** / **Open in default app** appear only when the store enables both `FRONTIER_OBS_ALLOW_OPEN=1` and `FRONTIER_OBS_REQUIRE_TOKEN=1`.

### Agent Capture Mode (`request-capture`)
- When an agent runs `diagnose.py observations request-capture --id <ID> --url http://127.0.0.1:<port> [--selector S | --full]`, visible HUD tabs check every 2 s and show a top banner.
- Choices: **Allow once**, **Allow for this session** (until reload; never persisted), or **Deny**. The HUD never navigates and never evicts an existing shot.

### Perf Monitor
- Opt-in panel (zero overhead while off) tracking FPS/frame deltas and long tasks. Click **Server** to query optional `GET /api/diagnostics/perf` (degrades cleanly when `404`). In extension mode, page network and WebSocket counts are reported as unknown.

## Scenario Combinations Matrix

| Scenario / Objective | Mode / Env Flags | Key Parameters | Exact Runnable Command |
| :--- | :--- | :--- | :--- |
| Rebuild extension (default folder) | Default workspace output | `--path <ws>` | `diagnose.py observations extension --path .` |
| Rebuild to a custom folder | Custom output path | `--out <dir> --json` | `diagnose.py observations extension --path . --out ./ext_build --json` |
| Verify running store connector | Loopback store enabled | `FRONTIER_DEBUG_OBSERVATIONS=1` | `diagnose.py observations verify-connector --url http://127.0.0.1:<port>` |
| Capture Tier 4 CDP screenshot | Chrome remote debugging | `--id OBS-001 [--full]` | `diagnose.py observations capture --id OBS-001 --debug-port 9222` |
| Ask user for a screenshot | Agent capture banner | `--id OBS-001 --url ...` | `diagnose.py observations request-capture --id OBS-001 --url http://127.0.0.1:<port>` |
| Inspect active observations | CLI read (active only) | `--kind`, `--project`, `--search` | `diagnose.py observations list --path . --status active` |

## Store Environment Flags

| Variable | Effect |
| :--- | :--- |
| `FRONTIER_DEBUG_OBSERVATIONS=1` | Enables `/api/diagnostics/*` routes (off by default; otherwise `404`) |
| `FRONTIER_OBS_REQUIRE_TOKEN=1` | Requires `X-Frontier-Obs-Token` on routes except `/health` and `/hud.js`; auto-creates `.diagnostics/observation_token` |
| `FRONTIER_OBS_ALLOW_OPEN=1` | With `FRONTIER_OBS_REQUIRE_TOKEN=1`, enables **Show in folder** / **Open in default app** on stored screenshots |

## Updating After a Skill Change

If the HUD status line says the loaded extension build does not match the store:

1. Restart the store (app or sidecar) if its Python code changed.
2. Re-run `diagnose.py observations extension --path <workspace>` (use the same `--out` if you built elsewhere).
3. On `chrome://extensions` (`edge://extensions`), click **Reload** on the card loaded from this folder and confirm the version hash in parentheses matches.
4. Reload the target tab, then click the toolbar icon again.

## Permissions & Limits

- **Permissions**: `activeTab`, `scripting`, `storage`, plus host permissions for `http://127.0.0.1/*` and `http://localhost/*`. No `content_scripts` run automatically.
- **Token isolation**: the service worker holds the access token in trusted storage; page scripts and the HUD's isolated world cannot read it.
- **Limits**: cross-origin iframes are not reached; a pick that only appears on hover captures its container (noted in the status line); pages that already load their own HUD are left alone; a recorded page can forge its own main-world network/console/navigation events.
