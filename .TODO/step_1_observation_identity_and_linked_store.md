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

Added by the review gate (2026-12-17; all reproduced against milestone 1's commit, fixed in the working tree as part of milestone 3, tests in `system-diagnostics/tests/test_observation_pull_edits.py`):

| Scenario | Expected |
| :--- | :--- |
| Local wording edited, source changes only status, links or traces, pull | local wording stays |
| Edited on both sides, pull | local wording stays, listed in `conflicts` |
| Edited at the source between export and import, then pull | edit taken |
| Pull from a third machine with a stale copy | old wording does not come back, also in the store that logged it |
| Local edit the fingerprint ignores (number, extra element), source edits too | conflict, local stays |
| Two sources both edited | conflict, first one taken stays |
| Records without uids that share `first_seen` | all kept, never merged into each other |
| Source edits one finding and logs a new one with the old wording | both kept, links point at the right one |
| Linked store holds none of the cited IDs | `advance` says it may be the wrong store |

## Milestone 1: Permanent identity, safe import and pull (OBS-019)

- [x] **system-diagnostics/scripts/observation_identity.py** (new): create a uid, match a candidate per the order above, remap `related_ids` from an old-to-new ID map.
- [x] **system-diagnostics/scripts/observation_store.py** and **observation_queries.py**: new entries get a uid; the catalog keeps the highest ID ever used so deleted IDs are not reused.
- [x] **system-diagnostics/scripts/observation_fields.py**: import uses the matcher and remaps links after all IDs are known; the result lists dropped links.
- [x] **system-diagnostics/scripts/observation_merge.py** and **observation_pull.py**: pull uses the same matcher and remap; the list route exposes `uid` so unchanged items are still skipped.
- [x] **system-diagnostics/tests/test_observation_identity.py** (new): every import, pull and ID row of the table, written first and failing on the current code.
- [x] **system-diagnostics/references/observation-connector-contract.md**: document `uid`, the match order and link remapping.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: `advance` reads the linked store (OBS-022)

- [x] **frontier-architect/scripts/plan_observations.py** (new): move `find_unresolved_observations` and its banner out of `plan_cli_helpers.py`; resolve the store from `FRONTIER_OBS_STORE`, then the one-line file `.diagnostics/observation_store`, then the repository itself.
- [x] **frontier-architect/scripts/plan_engine.py**: use it; the banner prints `--path <store>` so its commands work as pasted.
- [x] **frontier-architect/tests/test_plan_engine_obs_gate.py**: linked store, env override, missing store, and the current default.
- [x] **system-diagnostics/references/observations.md**: how to link a store (the path is per machine and never committed).
- [x] **OBS-022**: resolve with `diagnose.py observations resolve --id <ID> --resolution "..." --commit <sha> --path <store>` once verified, then confirm with `observations list`.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_engine*.py"`

## Milestone 3: Pull asks when it cannot prove which side is newer (OBS-019)

Decided with the user (2026-12-17) after three review rounds failed on cases where pull guesses. Pull changes wording only when `revisions` prove the source is newer. Otherwise a person chooses: ours, theirs, both or skip. The uncommitted pull fixes (`observation_revisions.py`, `origin_id`, one-to-one matching) belong to this milestone, not to milestone 2's commit.

| Scenario | Expected |
| :--- | :--- |
| Source history contains a local revision of the current wording | source wording taken, no question |
| Local history contains the source's last revision | nothing to do, no question |
| Same wording, separate histories | joined without a question; edits built on either history are still recognized |
| Anything else (store without revisions, different numbers or elements, both edited) | never changed silently: asked in a terminal, listed otherwise |
| Ours | local wording stays and counts as newer than both; not asked again until the source's wording changes |
| Theirs | source wording taken; the replaced message and elements are kept in `history` |
| Both | local stays; the source's wording becomes a new observation with its own uid, linked to the local one |
| Skip, or no terminal, `--json`, `brief --pull`, `audit-brief --pull` | wording unchanged, pair listed with both texts, asked again next time |
| Ctrl+C or a failed fetch during the questions | nothing written |
| Edited by an older copy of this code (a server left running during the upgrade), which adds nothing to `revisions` | noticed through `wording_key`, never replaced silently |
| `--resolve` for an ID that is not in conflict, or whose source changed since it was listed | refused, nothing written |

- [x] **system-diagnostics/tests/test_observation_pull_choice.py** (new): every row above, plus defects 1 to 3 and notes a and d of the third review, written first and failing on the current code.
- [x] **system-diagnostics/scripts/observation_revisions.py**: remove the guesses (`untouched`, same fingerprint with different wording); remember every revision that stands for the current wording, so a join keeps both.
- [x] **system-diagnostics/scripts/observation_choice.py** (new): apply ours, theirs or both to a pair; build the two-sided view shown to the user.
- [x] **system-diagnostics/scripts/observation_pull.py** and **observation_cli_remote.py**: ask in a terminal before the single save; `--resolve OBS-004=ours|theirs|both@<source revision>` (repeatable); without a terminal print that command ready to paste.
- [x] **system-diagnostics/references/observation-connector-contract.md**, **observations.md** and **cli-reference.md**: the rule, the choices and the flag; an agent never chooses without the user's instruction.
- [x] **OBS-019**: after a passing independent review that includes random runs over stores with and without revisions, resolve it as in milestone 2.

Out of scope: buttons in the HUD, merging two texts line by line, and changing file import (it stays an explicit replace).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
