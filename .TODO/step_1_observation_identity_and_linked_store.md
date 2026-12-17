# Step 1: Observation Identity and Linked Store (OBS-019, OBS-022)

Parent: `obs_hud_trust_and_agent_capture_master_roadmap`, Milestone 1.

## Architectural Pre-Flight

- **Reproduced (2026-12-17):** two stores with their own OBS-001 and OBS-002; importing B into A gives imported 0, updated 2, and A's messages are lost. Cause: `apply_import_candidates` (`system-diagnostics/scripts/observation_fields.py#L239-L259`) falls back to the bare `OBS-NNN`.
- **Invariants:** IDs stay `OBS-NNN`; wire contract v1 stays readable by old clients (new fields are additive); old catalogs load without a migration step; re-importing an export, including after a message edit, still updates instead of duplicating.
- **Match order:** same `uid`; then same fingerprint, even with two different uids (see the table); then, when either side has no uid, same ID **and** same `first_seen` (it survives edits, so it identifies older records). Never the ID alone. Two different uids never match through the ID.
- **Budgets:** `observation_store.py` is at 331 lines and `plan_cli_helpers.py` at 319: new logic goes in new modules.

| Scenario | Expected |
| :--- | :--- |
| Two machines, same IDs, different content | all imported with new IDs, nothing overwritten |
| Own export re-imported, nothing changed | skipped |
| Own export, message edited on either side, with uid | updated, no duplicate |
| Same, record from before uids | updated through ID + `first_seen` |
| Same finding logged on two machines (same fingerprint, different uids) | merged into one, as today |
| Imported entry links to OBS-002, which becomes OBS-014 here | link rewritten to OBS-014 |
| Imported entry links to an ID absent from the bundle | link dropped and reported, never pointed at a local observation |
| Newest observation deleted, then one added | new ID, the deleted one is not reused |
| Plan cites an active observation in the linked store | `advance` warns, with that store's path |
| Linked store missing or unreadable | `advance` says so and continues |

## Milestone 1: Permanent identity, safe import and pull (OBS-019)

- [x] **system-diagnostics/scripts/observation_identity.py** (new): create a uid, match a candidate per the order above, remap `related_ids` from an old-to-new ID map.
- [x] **system-diagnostics/scripts/observation_store.py** and **observation_queries.py**: new entries get a uid; the catalog keeps the highest ID ever used so deleted IDs are not reused.
- [x] **system-diagnostics/scripts/observation_fields.py**: import uses the matcher and remaps links after all IDs are known; the result lists dropped links.
- [x] **system-diagnostics/scripts/observation_merge.py** and **observation_pull.py**: pull uses the same matcher and remap; the list route exposes `uid` so unchanged items are still skipped.
- [x] **system-diagnostics/tests/test_observation_identity.py** (new): every import, pull and ID row of the table, written first and failing on the current code.
- [x] **system-diagnostics/references/observation-connector-contract.md**: document `uid`, the match order and link remapping.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: `advance` reads the linked store (OBS-022)

- [ ] **frontier-architect/scripts/plan_observations.py** (new): move `find_unresolved_observations` and its banner out of `plan_cli_helpers.py`; resolve the store from `FRONTIER_OBS_STORE`, then the one-line file `.diagnostics/observation_store`, then the repository itself.
- [ ] **frontier-architect/scripts/plan_engine.py**: use it; the banner prints `--path <store>` so its commands work as pasted.
- [ ] **frontier-architect/tests/test_plan_engine_obs_gate.py**: linked store, env override, missing store, and the current default.
- [ ] **system-diagnostics/references/observations.md**: how to link a store (the path is per machine and never committed).
- [ ] **OBS-019, OBS-022**: resolve with `diagnose.py observations resolve --id <ID> --resolution "..." --commit <sha> --path <store>` once verified, then confirm with `observations list`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_engine*.py"`
