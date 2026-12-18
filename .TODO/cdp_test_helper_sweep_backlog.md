# CDP Test Helper Sweep Backlog

Finishes the sweep that moved the Chrome-gated tests onto the shared helpers in `system-diagnostics/tests/_cdp_page.py`: `run_on_page` (one CDP session per probe, always closed, with the slow-runner timeout) and `stop_servers` (shutdown plus `server_close`). Eight observation/CDP tests already use them; the two tests added in PR 17 below still set up sessions and servers by hand, so they miss the Windows CI timeout and the guaranteed close.

### Items

- [x] **system-diagnostics/tests/test_observation_hud_requests.py**: Replace the hand-made `CDPSession(await connect_ws(...))` per test (`_run`, about L93-97) with `run_on_page`, and the manual server shutdown in `tearDownClass` (about L86-89) with `stop_servers`. Keep the headless Chrome launch and the `skipUnless(_chrome_available())` gates, and keep every assertion unchanged.
- [x] **system-diagnostics/tests/test_observation_hud_capture_look.py**: Replace the manual `shutdown()` and `server_close()` of the font server in `tearDownClass` (about L146-149) with `stop_servers`, and move any page probe that opens its own CDP session onto `run_on_page`. Keep the `skipUnless` gates and assertions unchanged.
- [x] **system-diagnostics/tests/**: Confirm no other Chrome-gated test still opens `CDPSession`/`connect_ws` or stops an `HTTPServer` by hand (`git grep -n "connect_ws\|server_close" system-diagnostics/tests`); move any hit onto the helpers or record why it cannot use them.

### Evidence (2026-12-18)

- `test_observation_hud_requests.py`: `run_page` goes through `run_on_page` (the probe keeps the session on `self.cdp` for `ev`/`load`); `tearDownClass` calls `stop_servers(cls.main)`, which also fixes a listening socket that was never released (the old code only called `shutdown`).
- `test_observation_hud_capture_look.py`: the font server stops via `stop_servers(cls.far)`; its page probes already went through `HudPageMixin` (`test_observation_hud_capture_xml.py`), which uses `run_on_page`.
- Sweep: `test_observation_hud_e2e.py` (Chrome-gated, drives Chrome through the `cdp_inspect.py` subprocess) now stops its server via `stop_servers`. Remaining `git grep` hits are out of scope: `_cdp_page.py` (the helper itself), `test_cdp_close_and_timeouts.py` / `test_cdp_inspect_lifecycle.py` / `test_cdp_transport.py` (mocked unit tests of the transport and helpers), and `test_observation_fetch.py` / `_obs_stub.py` (no Chrome; they already call `shutdown` + `server_close`, which is what `stop_servers` does).
- Verifier: 154 tests, OK, 0 skipped (Chrome present), 101 s on macOS.

## Milestone 1: Work through the backlog

- [x] **.TODO/cdp_test_helper_sweep_backlog.md**: Land every backlog item above and record evidence.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_hud_*.py"`
