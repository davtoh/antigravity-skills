# Step 5: Choose What to Export and Import (OBS-057)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 5 (decision D2).

Rules: write the failing test before each change. `observation_store.py` (349 lines) and `observation_fields.py` (339) must not grow, `observation_cli.py` (325) must stay under 350. Tests use temporary stores and `example.test` only.

## Approval (user, 2026-12-24)

| Question | Answer |
| :--- | :--- |
| HUD export | Export opens a panel: project, page, chosen cards or all, each with its count, and a box "Include site and project names" (off). It starts on the drawer's project, or on All. All statuses, as today |
| HUD import | a preview before anything is saved: one checkbox per project with new, updated and skipped counts, then Import selected or Cancel |
| Project names in an imported file | a new entry keeps the name when no rule here covers its site; an entry that is already here never changes project |
| Commands | `export --out FILE [--project, --page or IDs] [--with-site]`; `import FILE [--project]` only shows the preview until `--apply`; `pull --project` saves at once, as today |

## Architectural Pre-Flight

- **Export route:** `GET /observations/export` adds `project`, `page` and repeated `id`. IDs cannot be combined with a project or page. An unknown project or ID, or a choice that matches nothing, is `400`, never an empty or a full file. With `?site=1` each entry also carries the project that a rule gives it; without it no name leaves the store. The file does not repeat the filter.
- **Import route:** `POST /observations/import` adds `dry_run=1` (counts, nothing saved) and repeated `project` (take only these). The answer adds `projects`: `name`, `imported`, `updated`, `skipped`. A project that the file does not have is `400` and saves nothing.
- **Group of an entry in a preview:** an entry that is already here counts under its project here; a new one under the rule of its site, else the name in the file, else Unsorted.
- **Same matching for a part as for the whole:** entries that are not picked still claim their match, so a picked entry never merges into an observation that belongs to one left out.
- **Older stores** ignore the new parameters: a preview would save everything, and a project export would send everything. `GET /health` adds `selective_transfer: true`; a client must not use the new parameters without it.
- **Pull:** the source applies the filter. A source that sends no `projects` is too old for it, so the pull stops and writes nothing. Labels are still not pulled.
- **Damaged rules file:** an import, and an export that needs projects, stop with the reason.

| Scenario | Expected |
| :--- | :--- |
| Export by project, page or IDs | only those entries; no site or project name in the file |
| Export with an unknown project or ID | refused, no file |
| Export to a file that exists | refused, the file is kept |
| Preview | counts per project, catalog bytes unchanged |
| Import one project of two | only its entries; counts equal the preview |
| File label, no rule | new entry in that project; same spelling as a known one |
| File label, a rule covers the site | the rule wins, no label stored |
| Matched entry with another label in the file | keeps its project |
| Unusable name in the file (`all`, `@x`, 61 characters) | Unsorted |
| Linked store, `import --apply` without `--path` | refused with the path to add |
| Pull by project from an older source | stops, nothing written |
| HUD on an older store | only All, and a warning that there is no preview before importing |

## Milestone 1: The store, the routes and the commands choose

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_transfer.py** (new): the store, route and command rows of the table.
- [x] **system-diagnostics/scripts/observation_import_apply.py** (new, split from `observation_fields.py`) and **observation_store.py**: preview, picked projects and labels.
- [x] **system-diagnostics/scripts/observation_transfer.py** (new) and **observation_routes.py**: the export choices, the new parameters and the health flag.
- [x] **system-diagnostics/scripts/observation_cli_transfer.py** (new) and **observation_cli.py**: the `export` and `import` commands.
- [x] **system-diagnostics/scripts/observation_pull.py** and **observation_cli_remote.py**: `pull --project`.
- [x] **system-diagnostics/references/**: the contract, the workflow and the command reference.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --jobs 5 --tests system-diagnostics/tests`

## Milestone 2: The HUD asks before it exports or imports

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/assets/hud_transfer.js** (split when it needs a second file): the export panel and the import preview.
- [x] **system-diagnostics/assets/hud_drawer.js** and **hud_drawer_render.js**: the panel's place and the checkbox on a card while Chosen is on.
- [x] **system-diagnostics/tests/test_observation_hud_transfer.py** (new): both panels and the older store, in headless Chrome.
- [x] **Live check**: export one project from a real store and import it into an empty one, in the browser. Then resolve OBS-057 in the linked store.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
