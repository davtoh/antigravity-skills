# Step 3: Recordings Continue in Parts (OBS-052)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 3 (decision D3).

Rules: write the failing test before each fix. `observation_store.py` (349 lines) and `observation_fields.py` (339) must not pass 350, `hud_core.js` and `hud_attach.js` must stay under 300. Tests use temporary stores and `example.test` only.

## Architectural Pre-Flight

- **Cause:** `H.pushTimeline` drops an event once 50 are kept, and `normalize_traces` keeps the last 10 traces. Neither says so.
- **Shape of a part:** each part is an ordinary trace with its own `recording_id`, so older stores and readers keep working. Part 1 keeps the plain ID (`rec-abc123`), later ones add `-p2` to `-p5`. When a recording has more than one part, each part carries `group` (the plain ID) and `part` (1 to 5). A recording with one part looks exactly as today.
- **Request header:** `X-Debug-Recording-Id` stays the plain ID for the whole recording, so the extension tap needs no restart. Correlation matches the ID or the `group`.
- **Limit of 10 traces stays and counts parts** (the open question of the roadmap): two full recordings fit in one observation. Counting recordings instead would allow 50 traces in one entry. A trace over the limit is refused, and the user removes one or logs a linked observation.
- **Import and pull:** measured 2026-12-24, a 5-part recording with click timing exports as 70 KB, and import refuses entries over 64 KB. A stored entry gets its own limit of 1 MiB there. One request to `POST /observation` or `PATCH` keeps 64 KB.
- **Reading:** `observations show` prints only the newest trace, which would be the last part. It must print the whole recording in part order.
- **Stop:** the 251st event ends the recording, not the 250th, so the last click still gets its timing. The last part says `window.full: true`.
- **Per-type limits (OBS-020)** no longer drop events in the HUD: nothing is dropped until the recording stops. The store keeps them for a client that sends more than 50 events in one trace.
- **Saving:** a new observation is posted with the first trace only, and the others follow with one `PATCH` each. After a deduplicated `POST` the first trace is sent again too, because the store keeps the old one and today drops the new one silently.

| Scenario | Expected |
| :--- | :--- |
| 50 events or fewer | one trace, no `group` or `part`, as today |
| 51 events | two parts: 50 and 1; `t` keeps counting from the first Record |
| 251 events | five full parts, recording stopped, the status line says so |
| Click in part 1, its request ends in part 2 | the click in part 1 gets its timing |
| Extension: page requests during part 2 | recorded, with the plain ID in the header |
| 11th trace by `add_trace`, `traces` or `POST` | `400` with the limit in the message, nothing changed |
| Same `recording_id` added again at 10 traces | replaces it, accepted |
| Remove one trace, then add one | accepted |
| Export and import of an entry of 70 KB | imported, parts kept |
| Entry over 1 MiB in a bundle | refused by name, nothing saved |
| Backend exception during part 1 of 3 | correlated |
| Third part refused while saving | parts 1 and 2 stored, the others named and kept in the dialog for a retry |
| Same note logged twice with two recordings | one entry with both recordings |
| `group` or `part` with a wrong type or value | refused |

## Milestone 1: The store refuses, keeps and shows parts

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_trace_parts.py** (new): the store, import, pull, correlation and show rows of the table.
- [x] **system-diagnostics/scripts/observation_traces.py**: `group` and `part`; refuse over the limit; both fields in list rows; the events of a whole recording.
- [x] **system-diagnostics/scripts/observation_import.py**, **observation_store.py** and **observation_merge.py**: the entry limit of 1 MiB for import and pull.
- [x] **system-diagnostics/scripts/observation_correlate.py** and **observation_cli.py**: match the group; show every part.
- [x] **system-diagnostics/references/observation-connector-contract.md** and its schema: the fields, the refusal and the entry limit.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: The HUD records and saves parts

*Deferred to Next Turn / Milestone.*

- [x] **system-diagnostics/assets/hud_record_parts.js** (new, after `hud_record_opts.js`): open the next part when the current one is full, stop after five.
- [x] **system-diagnostics/assets/hud_recorder.js**, **hud_record_opts.js**, **hud_record_perf.js** and **hud_core.js**: hand over all parts on Stop, count events over all parts, keep timing for clicks of earlier parts, new text in the Record menu.
- [x] **system-diagnostics/assets/hud_attach.js** (or a new module after `hud_parking.js` if it passes 300 lines): save one trace per request, name what was not saved and keep it for a retry.
- [x] **system-diagnostics/tests/**: the HUD rows of the table, and the extension row in `test_observation_extension_record.py`.
- [x] **Live check**: record over 250 events on a local page, log it, read it back with `observations show`. Then resolve OBS-052 in the linked store.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
