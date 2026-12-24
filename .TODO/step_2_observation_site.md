# Step 2: An Observation Knows Its Site (OBS-054)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 2. Start after `audit_1224_small_fixes_backlog`.

Rules: write the failing test before each fix. `observation_store.py` (349 lines) and `observation_fields.py` (335) must not grow past 350: put logic in the new module. HUD assets stay under 300 lines. Tests use temporary stores and `example.test` hosts only.

## Architectural Pre-Flight

- **Cause:** `H.pagePath` drops the origin and `make_fingerprint` uses kind, path, target and message. Reproduced 2026-12-24: the same note from two sites gives one entry.
- **Field:** `site` is scheme, host and port only, lower case, default port removed. User, path and query are never kept. An opaque origin (`null`, `file:`) becomes empty, which means unknown.
- **Fingerprint stays as it is**, so old entries, exports and pulls keep matching. The site is compared next to it: two known, different sites never match. Two entries can therefore share a fingerprint, so a lookup by fingerprint that finds more than one is refused with their IDs instead of picking the first.
- **Unknown site:** an entry without a site matches as today and takes the site of the new record. A record without a site matches the most recently seen entry with that fingerprint.
- **Same uid wins:** import and pull match by `uid` first, whatever the site. The site rule applies to the weaker matches only (fingerprint, ID + `first_seen`).
- **Wording:** `site` is not part of the wording key, so an older store does not see every entry as edited.
- **Privacy:** a site can identify a client. An export leaves it out unless asked. `pull` from a loopback store keeps it.
- **Contract v1:** additive; a client that does not send `site` works as before.

| Scenario | Expected |
| :--- | :--- |
| Same note, two known sites | two entries |
| Same note, same site, twice | one entry, count 2 |
| Old entry without site, new record with site A | one entry, now site A |
| Then the same note from site B | a second entry |
| Entries for A and B, record without site | counts on the most recently seen one |
| `https://Host.example.test:443/x?y` | stored as `https://host.example.test` |
| Address with user and password | stored without them |
| `file:` page, or a malformed site | no site; the record is accepted |
| Resolved entry for A, same note from B | A stays resolved, B is new |
| `--id <fingerprint>` shared by two entries | refused; both IDs are listed |
| Export, default | no `site` in any entry |
| Export with the site asked for, imported elsewhere | sites kept, no merge across sites |
| Agent screenshot request for site A, tab on site B, same path | not offered; the HUD says which page to open |
| The same request without a known site | offered by path, as today |
| CLI capture with two tabs on the same path | the tab of the entry's site |

## Milestone 1: The store keeps sites apart

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_site.py** (new): the store, lookup, import, pull and export rows of the table.
- [x] **system-diagnostics/scripts/observation_site.py** (new): clean the value, compare two sites, find the matching entry for a record.
- [x] **system-diagnostics/scripts/observation_store.py** and **observation_queries.py**: save `site` and use the new match in `add_observation`; an export drops it unless asked; a fingerprint that names two entries is refused.
- [x] **system-diagnostics/scripts/observation_identity.py** and **observation_merge.py**: the same rule for import and pull.
- [x] **system-diagnostics/scripts/observation_routes.py**: `site` in list rows, and the export option.
- [x] **system-diagnostics/references/observation-connector-contract.md** and its schema: the field, the matching rule and the export option.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: The HUD and captures use the site

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/assets/hud_core.js**: `H.buildRecord` sends `site`.
- [ ] **system-diagnostics/scripts/observation_requests.py** and **system-diagnostics/assets/hud_requests.js**: a request carries the site and is offered only there when it is known.
- [ ] **system-diagnostics/assets/hud_capture_pick.js**: the "not found on this page" text does not claim the right page when the site differs.
- [ ] **system-diagnostics/scripts/observation_cdp_capture.py**: `_page_matches` compares the site when it is known.
- [ ] **system-diagnostics/tests/**: the request and tab rows of the table, in the existing request, pick and CDP capture test files.
- [ ] **Live check**: the same note on two local ports becomes two entries. Then resolve OBS-054 in the linked store.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
