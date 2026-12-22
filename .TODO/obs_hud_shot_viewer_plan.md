# Shot Viewer and Commit Repo (OBS-049)

> Origin: live check of `obs_hud_faithful_shots_plan`, 2026-12-22.

Goal: a click on a shot pill shows the picture large, with useful actions; a resolved observation says which repository its commit is in.

## Decisions (user, 2026-12-22)

| ID | Decision |
| :--- | :--- |
| D1 | Viewer with Copy path, Copy image and Open in new tab, then Show in folder and Open in default app as a second, opt-in step. |
| D2 | The store often lives outside the repository it describes, so a commit needs a reference to its repository. |

## Architectural Pre-Flight

- **Invariants:** wire contract v1 changes are additive; old entries still load; the page never sees the token; the extension's service worker keeps refusing URLs outside the store; ES5, no dependencies; HUD assets stay under 300 lines each. `hud_drawer_render.js` (297) is nearly full, so the viewer is a new module.
- **Commit repo (D2):** today `resolve` without `--commit` records the HEAD of the repository that holds the *store* (`_git_short_head(ws)`), which is wrong for a sidecar, and no field names the repository. Add `--repo <path>` (default: the repository of the current folder, else the store's) and store `commit_repo`: the `origin` address without credentials, or the folder name when there is no remote. Never an absolute path: entries are exported and pulled. The base commit comes from the same repository. A `--commit` that repository does not have gives a warning and is still recorded (it may not be fetched yet). `observation_cli.py` is at 286 lines, so the logic goes in a new module.
- **Viewer:** opens from the preview, or from the pill label when the shot has a file. The x, Undo and the tier badge keep their own clicks. One dialog on top of everything, `role="dialog"`, focus moves in and returns to the pill. While open it handles Escape and the arrow keys itself, so the page and Pick do not react. It is part of `H.panelEl`, so shots leave it out.
- **Copy path:** the HUD knows only a relative path. The GET route adds `file`, the absolute path. It contains the user's folder names, so it is only in this token-guarded answer, never in the list, an export or a tracked file.
- **Copy image and new tab:** both use a Blob. Chrome blocks top-level `data:` pages, so the tab uses a `blob:` address, released later. `navigator.clipboard.write` takes PNG only and needs a secure page: hide the button when it is missing or the shot is not a PNG.
- **Opening programs:** `POST /observations/{id}/screenshot/{n}/open` with `{"in":"folder"|"app"}`. Off unless the sidecar runs with `FRONTIER_OBS_ALLOW_OPEN=1`, and refused unless the access token is required too. The page sends only an ID and a number; the file goes through the existing "inside the screenshots folder" and image type checks. Fixed argument lists, never a shell. The GET answer says whether opening is allowed, so the HUD hides the buttons otherwise.

| Scenario | Expected |
| :--- | :--- |
| Resolve from the project folder with `--path <store>`, no `--commit` | base commit and `commit_repo` are the project's, not the store's |
| Resolve with a commit the repository does not have | recorded, with a warning that names the repository; exit 0 |
| Remote address with a user name or token in it | stored without them |
| Not a git folder, or git missing | resolves without `commit_repo` |
| Click a preview in the drawer, or in the edit dialog | viewer opens with that shot; typed text is kept |
| Left and right arrows | previous and next shot with a picture; stops at the ends |
| Escape, the x, or a click outside the picture | viewer closes, focus returns, an active Pick stays on |
| Tier 5 placeholder | no viewer; the pill help still says why |
| Page with Trusted Types or a strict policy, through the extension | viewer, copy path and new tab work, or the button says why not |
| Shot deleted while the viewer shows it | viewer closes |
| Open without the switch, without a required token, or for an unknown shot | `403`, `403`, `404`; no program starts |
| Catalog path outside the screenshots folder, or not an image | `404`; no program starts |

## Milestone 1: A commit says which repository it is in

- [x] **system-diagnostics/tests/test_observation_cli.py** and **system-diagnostics/tests/test_observation_commit_repo.py** (new): the four repository rows, with temporary repositories; they must fail before the fix.
- [x] **system-diagnostics/scripts/observation_commit_repo.py** (new), **system-diagnostics/scripts/observation_cli.py**, **system-diagnostics/scripts/observation_fields.py** and **system-diagnostics/scripts/observation_routes.py**: `--repo`, `commit_repo` and the base commit from the right repository.
- [x] **system-diagnostics/assets/hud_drawer_render.js**, **system-diagnostics/references/observations.md** and **system-diagnostics/references/cli-reference.md**: show the repository on the commit chip and document the option.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_c*.py"`

## Milestone 2: Shot viewer with copy and new tab (OBS-049)

- [ ] **system-diagnostics/tests/test_observation_hud_shot_viewer.py** (new), **system-diagnostics/tests/test_observation_extension_e2e.py** and **system-diagnostics/tests/test_observation_screenshots.py**: the viewer rows in Chrome and through the extension, and `file` in the GET answer; they must fail before the change.
- [ ] **system-diagnostics/scripts/observation_screenshots.py** and **system-diagnostics/references/observation-connector-contract.md**: add `file` to the GET answer.
- [ ] **system-diagnostics/assets/hud_shot_viewer.js** (new), **system-diagnostics/assets/hud_styles.js** and **system-diagnostics/scripts/observation_assets.py**: the dialog, its keys and the three actions.
- [ ] **Live check on the host app (user present)**: viewer from the drawer and from the edit dialog, arrows, Escape, copy path, copy image, new tab.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_[ehs]*.py"`

## Milestone 3: Show in folder and Open in default app (opt-in)

- [ ] **system-diagnostics/tests/test_observation_open.py** (new): the refusal rows and the exact command for macOS, Windows and Linux, with the program start replaced: no test opens a real program.
- [ ] **system-diagnostics/scripts/observation_open.py** (new), **system-diagnostics/scripts/observation_routes.py** and **system-diagnostics/references/observation-connector-contract.md**: the switch, the route and its checks.
- [ ] **system-diagnostics/assets/hud_shot_viewer.js** and **system-diagnostics/references/observations.md**: the two buttons, shown only when allowed, and how to turn them on.
- [ ] **Live check on the host app (user present)**: both buttons with the switch on, neither with it off. Resolve OBS-049 with what passed; anything not run stays UNVERIFIED.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_[ehos]*.py"`
