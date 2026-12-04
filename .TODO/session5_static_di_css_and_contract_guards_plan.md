# Session 5 Static DI, `[hidden]` CSS Specificity & DOM/Global Contract Guards Plan

> **Related Plan**: `Related plan: session5_concurrency_rbac_dvr_layouts_and_hub_ux_master_roadmap` (Strict 1-Repo-Per-Plan: this plan edits only `system-diagnostics` and `frontier-architect` tests inside the skills repository).
> **Goal**: Close the static tooling blind spots surfaced during the post-Session 4 `intelligent_tracker` audit (`AUD-06`–`AUD-11`) so `diagnose.py scan` and `diagnose.py surface --verify` automatically catch router DI bypasses, `#id` `display` rules overriding `[hidden]`, missing JS DOM IDs, and `typeof window.<name>` calls to undefined globals.

---

## Public Surface & Modularity Guardrails
- Keep every modified script under `350L` soft ceiling (`<= 40L`/function) and ensure zero regressions across `system-diagnostics` and `frontier-architect` unit suites.
- Portable POSIX paths relative to the skills repository root; zero local file URIs or absolute paths.

---

## Milestone 1: Router DI AST Guard & JS DOM/Global Reference Parity

- [x] **system-diagnostics/scripts/cross_module_rules.py**: Add a static AST rule (`ROUTER_BARE_DI_LOOKUP`) scanning FastAPI router modules (`**/routers/*.py`) for bare `get_db()`, `get_camera_pool()`, or `get_scenario_mgr()` calls outside `Depends(...)` / `app.state` / test helpers (`AUD-07`).
- [x] **system-diagnostics/scripts/surface_contracts.py**: Flag literal `#id` selectors inside `document.getElementById('...')` and `document.querySelector('#...')` that do not exist in any scanned HTML file (catching stale selectors like `#btn-play-pause`, `AUD-11`), and flag `typeof window.<name>` checks whose `<name>` is never defined as a `window.*` global (catching `window.switchCamera`, `AUD-08`).
- [x] **system-diagnostics/tests/test_surface_contracts_session5.py**: Add unit tests verifying `ROUTER_BARE_DI_LOOKUP`, missing `#id` lookup detection, and undefined `typeof window.<name>` detection without false positives on dynamic template literals or intentional optional feature checks.
- [x] **Verifier (Milestone 1)**:
  - [x] `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`

---

## Milestone 2: CSS `[hidden]` Specificity Guard & Cross-Skill Verification

- [ ] **system-diagnostics/scripts/surface_contracts.py**: Add a CSS/JS cross-contract rule (`HIDDEN_ATTR_SPECIFICITY_OVERRIDE`) flagging `#id` CSS rules that declare `display: block|flex|grid|inline-block` without a matching `#id[hidden]` (or `.class[hidden]`) override whenever JS assigns `.hidden = true` to that element (`AUD-09`).
- [ ] **system-diagnostics/tests/test_surface_contracts_session5.py**: Add fixture tests covering `#live-stream-img { display: block; }` + `img.hidden = true` failure vs passing when `#live-stream-img[hidden] { display: none; }` is present.
- [ ] **frontier-architect/tests/**: Verify plan discovery and skill test suite compatibility after adding the new static rules.
- [ ] **Verifier (Milestone 2)**:
  - [ ] `python -m unittest discover -s system-diagnostics/tests -p "test_*.py"`
  - [ ] `python -m unittest discover -s frontier-architect/tests -p "test_*.py"`
  - [ ] `python system-diagnostics/scripts/diagnose.py audit --path system-diagnostics/scripts/cross_module_rules.py system-diagnostics/scripts/surface_contracts.py --max-lines 350 --max-fn-lines 40`
