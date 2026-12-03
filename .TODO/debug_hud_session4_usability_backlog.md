# Debug Observation HUD Session 4 Usability Backlog (`system-diagnostics`)

> **Scope Note**: These `8` Session 4 observations (`OBS-101`–`103`, `OBS-109`, `OBS-111`–`112`, `OBS-131`–`132`) target the **local DevTools Debug Observation HUD** (`system-diagnostics` skill assets), **not** `intelligent_tracker` application code. Execute in the skills repository (`system-diagnostics/`) and resolve back on the host after landing.
> **Related plan**: `session4_runtime_hardening_studio_dvr_and_timestamps_master_roadmap`

---

## Tracked Observations (`OBS-101`–`103`, `109`, `111`–`112`, `131`–`132`)

| ID | Kind | Page Logged | Requested UX Improvement |
| :--- | :--- | :--- | :--- |
| `OBS-101` | idea | `/#videos` | **Description Length Indicator & Save Guard**: Show live character count vs backend cap on Debug Observation description `<textarea>`, prevent silent truncation on save, and evaluate raising the field cap safely within the 64 KB payload budget. |
| `OBS-102` | idea | `/#videos` | **`rel-input` Exact Closed-ID Lookup**: Keep autocomplete suggestions scoped to active observations, but when typing an exact ID (e.g. `OBS-000`), show its preview even if resolved/closed. |
| `OBS-103` | idea | `/#live` | **One-Click Copy ID Chip**: Add a quick copy button on `.fh-item-head` (`OBS-XXX`) so operators can copy an ID into `rel-input` on a follow-up card. |
| `OBS-109` | idea | `/#live` | **Trace Step Cap & Append-on-Record**: Evaluate the 50-step recording trace cap and append new trace recordings to an observation rather than overwriting prior attached recordings (letting the operator delete individual attachments). |
| `OBS-111` | idea | `/#live` | **Preserve Resolution Context on Re-Open / Link New**: Avoid wiping prior `resolution`/`commit` context on re-open, or offer a `"Create Linked Follow-Up"` action referencing `OBS-XXX`. |
| `OBS-112` | idea | `/#live` | **Group / Filter Registered Observations by Page**: Add a `page` group/filter control alongside `data-da="sort"` (e.g. `#live`, `#videos`, `#studio`) so operators can test/review one tab at a time. |
| `OBS-131` | idea | `/#live` | **Focus Target Card on `jump-rel` Click**: Clicking a `data-da="jump-rel"` chip should scroll to and focus/highlight the destination observation card. |
| `OBS-132` | idea | `/#live` | **`Link New` Action**: Beside `data-da="link-rel"`, add a `"Link New"` action that opens `"Debug Observation"` pre-linked to the source card (or attaches the link to a currently open draft). |

---

## Milestone 1: Land Session 4 DevTools HUD Usability Improvements *(Active)*

- [ ] **system-diagnostics/assets/hud_core.js**: Add description character-limit counter & validation guard (`OBS-101`), append trace attachments instead of overwriting (`OBS-109`), and preserve/link follow-ups (`OBS-111`, `OBS-132`).
- [ ] **system-diagnostics/assets/hud_drawer.js**: Add one-click copy `OBS-XXX` button (`OBS-103`), exact-ID resolved preview in `rel-input` (`OBS-102`), page filter/grouping alongside `data-da="sort"` (`OBS-112`), focus/highlight on `jump-rel` click (`OBS-131`), and `"Link New"` button (`OBS-132`).
- [ ] **system-diagnostics/scripts/observation_routes.py**: Verify/adjust description storage limit within 64 KB contract (`OBS-101`) and trace attachment list serialization (`OBS-109`).
- [ ] **system-diagnostics/tests/test_observation_hud_ux.py**: Extend unit and Node HUD driver coverage for `OBS-101`–`103`, `109`, `111`–`112`, `131`–`132`.

## Verifier
- `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
