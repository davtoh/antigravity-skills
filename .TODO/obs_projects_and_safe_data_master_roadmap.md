# Master Roadmap: Observations You Can Trust, Move and Separate by Project

> Origin: `/frontier-architect audit` of the skills with the linked observation store, 2026-12-23 (58 observations, 17 active, 14 of them about the skills). Use `plan_engine.py status|next`; only Milestone 1 is active, later ones are *Deferred to Next Turn / Milestone*.

Goal: the tools stop hiding data without saying so, an export can be imported again, notes from different sites and projects stay apart, and the store has a backup.

Related plans: `obs_hud_shots_recording_and_extension_master_roadmap`, `obs_hud_shot_viewer_plan` (both completed).

## Decisions (user, 2026-12-23)

| ID | Decision |
| :--- | :--- |
| D1 | Scope: the bugs first, then project label, filter, selective export and import, and backup (OBS-055 to OBS-058). |
| D2 | One store with project labels set by rules from the site; the rest is Unsorted. A separate store stays possible for confidential work and is never enforced. |
| D3 | A full recording continues in a new linked part, up to 5 parts (250 events). Then it stops and says so. A stored trace is never pushed out silently. |
| D4 | OBS-052, OBS-053, OBS-054 and OBS-056 are triaged in the store. Each is resolved only after its verified fix. |

## Audit findings (Symptom-to-Root-Cause Matrix)

| P | ID | Symptom | Root cause | Missed by | Milestone |
| :--- | :--- | :--- | :--- | :--- | :--- |
| P1 | OBS-053 | A store cannot import its own export (169 KB export, answer 413) | `observation_routes.py` `_import` uses the 64 KB limit of one record for the bundle; the generated bridges read at most 64 KB; `observation_fields.MAX_IMPORT_ITEMS` then refuses more than 200 entries | tests | 1 |
| P1 | A1 | `brief`, `audit-brief` and `observations list` say there are no observations in a repository linked to a store | only `plan_observations.py` (`advance`) reads the link | tests | 1 |
| P1 | A2 | `audit-brief` shows a finished audit as `UNAVAILABLE` when it has findings | `audit_brief.audit_summary` maps `DEFECTS_FOUND` to unavailable, and `test_audit_brief.py` expects that | tests | 1 |
| P2 | A3 | `observations list` prints 20 rows and does not say there are more | `observation_cli._list` applies `--limit` 20 with no note | tests | 1 |
| P2 | OBS-056 (part) | The drawer and its search cover 50 entries and do not say so | `hud_drawer.js` ignores `truncated` in the list answer | tests | 1 |
| P2 | A4 | `audit` imports Python files from git-ignored folders | `static_auditor._find_py_files` skips a fixed list of names, not what git ignores | tests | 1 |
| P1 | OBS-054 | The same note from two sites becomes one observation | `H.pagePath` drops the site and `make_fingerprint` never sees it | tests | 2 |
| P2 | OBS-052 | A long recording loses its start; the 11th trace removes the first | `H.pushTimeline` keeps 50 events, `normalize_traces` keeps the last 10; neither reports it | tests | 3 |

## Milestone 1: Honest limits and a working import (OBS-053, A1 to A4, part of OBS-056)

- [x] **.TODO/step_1_honest_limits_and_import.md**: complete the child plan.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`

## Milestone 2: An observation knows its site (OBS-054)

*Deferred to Next Turn / Milestone.* Depends on Milestone 1. Write the child plan first.

- [x] **system-diagnostics/scripts/observation_site.py** (new; `observation_store.py` and `observation_fields.py` are at 349 and 348 lines and must not grow): clean the `site` value (scheme, host, port; no user, path or query) and hold the matching rule. Two known, different sites never merge. An entry without a site still matches as today and takes the site of the new record. A record without a site matches the most recent entry with the same text.
- [x] **system-diagnostics/assets/hud_core.js**, **hud_requests.js** and **hud_capture_pick.js**: send `site`; an agent screenshot request is offered only on its own site when the site is known.
- [x] **system-diagnostics/scripts/observation_merge.py**, **observation_identity.py** and **observation_cdp_capture.py**: import, pull and tab matching use the same rule.
- [x] **system-diagnostics/scripts/observation_queries.py** and the export: leave `site` out of an export unless asked, because it can identify a client.
- [x] **system-diagnostics/references/observation-connector-contract.md** and its schema: `site` as an additive field; a client that does not send it keeps working.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: Recordings continue in parts (OBS-052, decision D3)

*Deferred to Next Turn / Milestone.* Write the child plan first.

- [x] **system-diagnostics/assets/** (new module after `hud_record_opts.js`): when the timeline is full, close the part and open the next one with a shared recording group, a part number and a continuous clock. Stop after 5 parts and say so. The perf wrapper and the extension tap keep working across parts.
- [x] **system-diagnostics/scripts/observation_traces.py** and the contract: additive `group` and `part` fields; adding a trace to a full observation is refused with a clear message instead of dropping the oldest. Decide in the child plan how a 5-part recording fits next to existing traces under the limit of 10.
- [x] **system-diagnostics/assets/hud_attach.js**: save parts one request at a time (64 KB each) and name any part that was not saved.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 4: Project labels and a filter that searches the whole store (OBS-055, OBS-056, decision D2)

*Deferred to Next Turn / Milestone.* Depends on Milestone 2. Write the child plan first.

- [x] **Approval**: show the user where the project filter sits in the drawer and what a card shows (new control), and record the answer before any edit.
- [x] **system-diagnostics/scripts/observation_projects.py** (new): rules from site to project kept in the store's `.diagnostics/`, `Unsorted` as the default, several sites per project, and a CLI command that lists, sets and applies labels in bulk with a preview.
- [x] **system-diagnostics/scripts/observation_routes.py** and **observation_queries.py**: `project`, `page` and text filters done by the store, with the total count, so older entries are found.
- [x] **system-diagnostics/assets/** drawer modules: start on the current project, All one click away, the site only on hover or when the list has more than one.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 5: Choose what to export and import (OBS-057)

*Deferred to Next Turn / Milestone.* Depends on Milestones 1 and 4. Write the child plan first.

- [ ] **Approval**: show the user the export choices and the import preview (new controls), and record the answer before any edit.
- [ ] **system-diagnostics/scripts/observation_routes.py** and the CLI: export by project, page or chosen IDs; the current project is the default in the HUD.
- [ ] **system-diagnostics/scripts/** (new import preview module): count new, updated and skipped entries per project without saving; import only what the user picked.
- [ ] **system-diagnostics/scripts/observation_pull.py**: the same project choice for `pull`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 6: Backup and a tested restore (OBS-058)

*Deferred to Next Turn / Milestone.* Write the child plan first.

- [ ] **system-diagnostics/scripts/observation_backup.py** (new): `observations backup --out <folder>` writes the catalog and the images with a manifest of hashes, never the access token, and warns that screenshots can show personal data.
- [ ] **system-diagnostics/scripts/observation_backup.py**: `observations restore` checks the hashes, refuses to replace a store that has entries unless the user confirms, and shows a preview.
- [ ] **system-diagnostics/tests/test_observation_backup.py** (new): back up, delete the temporary store, restore, compare entries and image bytes; no token in the backup.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Out of scope (stay open in the store)

OBS-035, OBS-036, OBS-044, OBS-047, OBS-050, OBS-051 and OBS-059 (HUD cards, recording and extension ideas), and OBS-038, OBS-039 and OBS-040 (checks of another product).
