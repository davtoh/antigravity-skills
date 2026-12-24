# Step 4: Project Labels and a Filter That Searches the Whole Store (OBS-055, OBS-056)

Parent: `obs_projects_and_safe_data_master_roadmap`, Milestone 4 (decision D2).

Rules: write the failing test before each change. `observation_store.py` (349 lines) must not grow, `observation_cli.py` (319) must stay under 350, `hud_drawer_render.js` (298) must stay under 300. Tests use temporary stores and `example.test` only.

## Approval (user, 2026-12-24)

| Question | Answer |
| :--- | :--- |
| Where the filter sits | its own row above the search row: a project list and an **All** button |
| What a card shows | the short host before the path only when the list has more than one site; the full site and the project on hover |
| Start when no rule names the page's site | All, as today |

## Architectural Pre-Flight

- **Rules file:** `.diagnostics/observation_projects.json` in the store: `{"schema": 1, "rules": {"<site>": "<project>"}}`. A site has one project; a project can have many sites. A damaged file is an error in the command line and is never overwritten; the list route answers as if there were no rules and says so in `projects_error`.
- **Project of an entry:** its own label (`project`, set in bulk by the user), else the rule of its site, else `Unsorted`. It is worked out when read, so changing a rule moves every entry of that site at once.
- **Names:** 1 to 60 printable characters. `all`, `unsorted` and a leading `@` are reserved. A name that differs only in case from a known one takes the known spelling.
- **Private:** a project name can identify a client, like a site. An export leaves it out unless `?site=1`. Import, pull, `POST` and `PATCH` ignore it (choosing projects there is Milestone 5).
- **Route:** `GET /observations` takes `project` (a name, `Unsorted`, or `@site` with `site=<origin>`), `page` and `q`. The answer adds `project` (the filter used, empty for all), `projects` (name and count, before the project filter) and `pages` (of that project). Rows add `project`.
- **Older stores** ignore the new filters and send no `projects`. The drawer then hides the project row and filters the loaded entries as today.
- **Page key** is worked out in two languages (`H.drawerUi.pageKey` and Python): one table of cases tests both.
- **Late answers:** the search waits 250 ms after the last key, and an answer that a newer request replaced is dropped.
- **Command line:** `observations projects` lists. With `--project` and `--site` it sets rules, with `--project` and IDs or `--page` it labels entries. Both only show the result until `--apply`. The project `Unsorted` removes a rule or a label. Listing follows the store link; `--apply` needs `--path` when the link names another folder.

| Scenario | Expected |
| :--- | :--- |
| No rules file | every entry is Unsorted, the drawer starts on All |
| Two sites in one project | both sites' entries under that project |
| Entry without a site, labelled by ID | in that project |
| Entry with a label and a site rule | the label wins |
| Preview without `--apply` | nothing written |
| Damaged rules file | command exits 2 and keeps the file; the list still loads |
| 60 entries, the match is the oldest | found by text, page and project |
| Page's site has a rule | the drawer starts on that project; All shows every entry |
| Page filter, then another project | the page filter goes back to All pages |
| Jump to a linked entry outside the filter or the 50 loaded | filters cleared, the entry found and focused |
| Slow answer to an earlier search | dropped |
| Badge on the Observations button while filtered | still counts every active entry |

## Milestone 1: The store knows projects and filters

*Active Execution Target.*

- [x] **system-diagnostics/tests/test_observation_projects.py** (new): the store, route and command rows of the table.
- [x] **system-diagnostics/scripts/observation_projects.py** (new) and **observation_queries.py**: rules, project of an entry, project, page and text filters.
- [x] **system-diagnostics/scripts/observation_routes.py** and **observation_store.py**: the new filters and fields; an export leaves the project out.
- [x] **system-diagnostics/scripts/observation_cli_projects.py** (new) and **observation_cli.py**: the `projects` command, and `list` with `--project`, `--page` and `--search`.
- [x] **system-diagnostics/references/**: the contract, the workflow and the command reference.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: The drawer filters by project

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/assets/hud_projects.js** (new, before `hud_drawer.js`): the project row, the request, the status text and the site on a card.
- [ ] **system-diagnostics/assets/hud_drawer.js**, **hud_drawer_render.js** and **hud_drawer_actions.js**: filters asked from the store, late answers dropped, jump to an entry that is not loaded.
- [ ] **system-diagnostics/tests/test_observation_hud_projects.py** (new): the drawer rows of the table, in headless Chrome.
- [ ] **Live check**: a real store with two sites and over 50 entries, in the browser. Then resolve OBS-055 and OBS-056 in the linked store.

Verifier: `sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast`
