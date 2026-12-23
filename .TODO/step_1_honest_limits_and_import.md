# Step 1: Honest Limits and a Working Import (OBS-053, A1 to A4, part of OBS-056)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 1. Finding IDs A1 to A4 come from the parent's matrix.

Rules: write the failing test before each fix. No script over 350 lines and no function over 40; HUD assets stay under 300 lines. No client data in files, fixtures or messages. Tests use temporary stores only, never the linked one.

## Architectural Pre-Flight

- **Invariants:** wire contract v1 stays compatible (additive changes only); the 64 KB limit stays for every single-record route; loopback and token checks run before a body is accepted; write commands (`add`, `triage`, `resolve`, `pull` and the like) never follow the store link.
- **Import limit:** one new constant for a bundle, 8 MiB, the size the bridges already allow for a screenshot. The route and the generated bridges use it for `POST /observations/import` only. Each entry is still checked against the record limit. The 200-entry limit goes up to 5000, so size is the limit that matters in practice.
- **Existing bridges:** a `diagnostic_bridge.py` generated earlier keeps its 64 KB read, cuts the body and would answer `invalid_json`. The docs say to run `observations install --write --force` again.
- **Store link:** the order is the one `advance` uses: `FRONTIER_OBS_STORE`, then `.diagnostics/observation_store`, then the repository. The output names the linked store. A linked store that cannot be read is `UNAVAILABLE(reason)`, never "no observations". `frontier-architect` must also work without `system-diagnostics`, so each skill keeps its own resolver, and one test runs the same cases against both.
- **Audit status:** `unavailable` means "did not run". An audit with findings is `ok` and lists the count per type. Tools that did not run (`not_run`, for example a missing `ruff`) are named in the same section as UNVERIFIED.

| Scenario | Expected |
| :--- | :--- |
| Export a store over 64 KB, import it into an empty one by route | 200, all entries imported |
| The same through the FastAPI, Flask and Django bridges | 200, all entries imported |
| Import body over 8 MiB | 413 that names the bundle limit |
| One entry over 64 KB inside a small bundle | 400 that names the entry; nothing saved |
| Bundle with 201 entries | imported |
| `POST /observation` with a 65 KB body | still 413 |
| `brief`, `audit-brief`, `observations list` or `show` in a linked repository | entries of the linked store, and the store is named |
| The link points to a missing folder | `UNAVAILABLE` with the reason in a brief; exit 2 for `list` |
| No link and no catalog | "no observations", as today |
| `observations triage` in a linked repository without `--path` | does not write to the linked store; the error names it and the `--path` to use |
| Audit with 36 budget findings, `ruff` missing | section `ok`, counts per type, `ruff` named as not run |
| Audit that crashes or prints no JSON | `UNAVAILABLE`, as today |
| `observations list` with 58 entries, limit 20 | 20 rows, then "20 of 58 shown; use --limit 0 for all" |
| The same with `--json` | stdout stays a plain list; the note goes to stderr |
| Drawer with more than 50 entries | "50 of N", and the search says it covers the loaded ones only |
| `audit` in a repository with a git-ignored folder of Python files | that folder is neither read nor imported |
| `audit` outside a git repository | works as today |

## Milestone 1: A store can import its own export (OBS-053)

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_import_size.py** (new): the import rows of the table, by route and by each generated bridge.
- [x] **system-diagnostics/scripts/observation_routes.py** and **observation_fields.py**: bundle limit and entry limit; the error names the limit and, for one large entry, its ID. `observation_fields.py` is at 348 lines: change values in place or move code out first.
- [x] **system-diagnostics/scripts/connector_templates_obs.py**: `_max_body_read` allows the bundle size for `POST /observations/import` only.
- [x] **system-diagnostics/references/observation-connector-contract.md** and **observations.md**: the new limit, and that older bridges must be generated again.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_connector_*.py"`

## Milestone 2: The audit reads the linked store and reports findings as findings (A1, A2)

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/tests/test_observation_link.py** (new): the link rows of the table, plus the same resolver cases run against `frontier-architect/scripts/plan_observations.py`.
- [ ] **system-diagnostics/scripts/observation_link.py** (new): resolve the store, say where the link came from, raise a clear error when it cannot be read.
- [ ] **system-diagnostics/scripts/brief_sections.py** and **audit_brief.py**: observations and counts come from the resolved store and name it.
- [ ] **system-diagnostics/scripts/observation_cli.py**: `list` and `show` follow the link; write commands do not, and name the linked store when the ID is not found.
- [ ] **system-diagnostics/scripts/audit_brief.py** and **tests/test_audit_brief.py**: the audit status rule above; replace the test that expects `unavailable` for `DEFECTS_FOUND`.
- [ ] **system-diagnostics/references/observations.md**, **frontier-architect/references/connector-integration.md** and **audit-recipe.md**: which commands follow the link ("Only `advance` reads the link" is no longer true).

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_*brief*.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py" && sh frontier-architect/scripts/py.sh -m unittest discover -s frontier-architect/tests -p "test_plan_engine_obs_gate.py"`

## Milestone 3: No silent limits, and the audit skips ignored folders (A3, A4, part of OBS-056)

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/scripts/observation_cli.py**: the "20 of 58 shown" note, on stderr with `--json`.
- [ ] **system-diagnostics/scripts/observation_routes.py** and the contract: additive `total` in the list answer.
- [ ] **system-diagnostics/assets/hud_drawer.js**: show "50 of N" and use `total` for the count badge; an older store without `total` shows "50+" when `truncated` is true. Filtering the whole store is Milestone 4 of the parent.
- [ ] **system-diagnostics/scripts/static_auditor.py**: leave out what git ignores (one `git ls-files --cached --others --exclude-standard` call), and keep the fixed list when git is missing.
- [ ] **system-diagnostics/tests/**: a test for each row of the table that belongs to this milestone.
- [ ] **ARCHITECTURE.md**: the new module and the changed limits.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
