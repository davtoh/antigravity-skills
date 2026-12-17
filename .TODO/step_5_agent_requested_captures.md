# Step 5: Agent-Requested Captures (OBS-017)

Parent: `obs_hud_trust_and_agent_capture_master_roadmap`, Milestone 5. Decisions D2, D3, D4 in the parent apply as written.

## Architectural Pre-Flight

- **Flow:** the agent runs `diagnose.py observations request-capture`, which queues a request on the store server and waits. The HUD polls, checks the page, asks the user, claims the request, captures with the existing `H.capture` code, uploads through the existing screenshot route, and completes the request. The CLI reads the outcome.
- **State lives on disk:** `.diagnostics/capture_requests.json`, written atomically (per-process temp name) under an exclusive lock file `capture_requests.lock` that serializes threads and worker processes, so two tabs on two workers cannot both claim; a lock older than 2 s is taken over. The FastAPI and Flask bridges run inside the app process, so an in-memory queue would split across workers. Expiry is computed when a request is read; nothing runs in the background.
- **Routes:** a new `/capture-requests` prefix, GET and POST only (the test stub serves only those). The existing gates apply unchanged: enabled flag, loopback only, token when required.

| Route | Success | Errors |
| :--- | :--- | :--- |
| `POST /capture-requests` `{obs_id, selector?, full?, note?}` | `201` request | `400 invalid_record`, `404 not_found`, `409 request_pending`, `409 shot_cap`, `429 rate_limited` |
| `GET /capture-requests/next` | `200 {request: {...} \| null}` (oldest live pending one) | none |
| `GET /capture-requests/{rid}` | `200` request, with expiry applied | `404 not_found` |
| `POST /capture-requests/{rid}/claim` | `200` request, status `claimed` | `404`, `409 request_closed`, `409 shot_cap` |
| `POST /capture-requests/{rid}/complete` `{outcome: captured \| denied \| failed, shot?, message?}` | `200` request | `400 invalid_record`, `404`, `409 request_closed` |

- **Request record:** `request_id` (`REQ-` plus 8 hex characters), `obs_id`, `page_path` (copied from the observation), `full`, `targets` (the selectors to capture: the given one, or the observation's picked elements; empty when `full`), `note`, `status` (`pending`, `claimed`, `captured`, `denied`, `failed`, `expired`, `refused`), `created_at`, `expires_at` (created + 120 s, epoch seconds), `expires_in` (seconds left, claim grace included), `result` (`{n, tier, message}` or `{message}`).
- **Limits (D4), enforced by the server:** one live request (pending or claimed) at a time; at most 5 created in any 60 s; refused at creation and again at claim when the observation already has 5 shots, so an agent request never deletes a shot. With neither `selector` nor `full`, the observation's own picked elements are captured, like Shot picked.
- **Expiry:** a pending request expires 120 s after creation. A claimed one gets 30 s more to finish uploading, then expires. Records older than 10 minutes are pruned on write.
- **Approval (D2), held in the HUD:** Allow once, Allow for this session, Deny. Session approval is a variable in the page, so it ends on reload. Nothing is captured without one of these; a tab that is hidden does not poll, so a user who is away lets the request expire.
- **Wrong page (D3):** when the path or the selector does not match, the HUD names the page to open and does not claim; the request stays pending until it matches or expires. The HUD never navigates.
- **Several tabs:** each tab on the right page shows the prompt; the first Allow claims, the others get `409 request_closed` and drop the prompt.
- **Out of traces:** polling goes through `H.req`, which uses the unwrapped fetch, and never calls `H.log`.
- **Prompt UI (new, small):** a fixed banner at the top of the viewport, styled with the HUD classes, shown only while a request is waiting. It names the observation, what will be captured, the agent's note, and the three choices or the page to open.
- **Budgets:** `observation_routes.py` is at 252 lines; the queue logic goes in the new module and the router gains one delegate call.
- **Known risk, out of scope:** the generated bridges read at most 64 KB of body, so large PNG uploads through a bridge (not the sidecar) may already be truncated. This affects every capture, not only agent ones.

| Scenario | Expected |
| :--- | :--- |
| Create with a request already pending | `409 request_pending` |
| Sixth create within 60 s | `429 rate_limited` |
| Observation with 5 shots, at create or at claim | `409 shot_cap`, request `refused` |
| Unknown observation | `404 not_found` |
| `selector` and `full` both given | `400 invalid_record` |
| Read a pending request after 120 s | status `expired`; it no longer blocks a new request |
| Claim a claimed, completed or expired request | `409 request_closed` |
| Complete `captured` without a claim | `409 request_closed` |
| Token required and missing | `401 unauthorized` on every new route |
| CLI: captured, denied, expired, refused, server down | prints the outcome; exit 0, 3, 3, 3, 1 |
| HUD on another page, or selector missing | banner names the page, no claim, request stays pending |
| Allow once, then a second request | second request asks again |
| Allow for session, then a second request | captured without asking; reload asks again |
| Deny | request `denied`, nothing captured |
| Tab hidden | no polling |
| Recording running while the HUD polls | no poll entries in the trace |

## Milestone 1: Request queue on the server

- [x] **system-diagnostics/scripts/observation_requests.py** (new): records, limits, expiry, pruning, file store with lock, and the five route handlers.
- [x] **system-diagnostics/scripts/observation_routes.py**: delegate `/capture-requests` routes, add them to `ROUTES` and the new codes to `ERROR_CODES`.
- [x] **system-diagnostics/references/observation-connector-contract.md**: route rows, error codes, limits.
- [x] **system-diagnostics/tests/test_observation_requests.py** (new): the server rows above, through `handle()` and the HTTP stub.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 2: `request-capture` CLI

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/scripts/observation_cli_request.py** (new) and **observation_cli.py**: `observations request-capture --id <ID> [--selector S | --full] [--note N]`; creates, polls once a second until the request ends, prints the outcome (`--json` for the record).
- [ ] **system-diagnostics/tests/test_observation_cli_request.py** (new): the CLI rows above against the stub server.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 3: HUD prompt

*Deferred to Next Turn / Milestone.*

- [ ] **system-diagnostics/assets/hud_requests.js** (new) and **system-diagnostics/scripts/observation_assets.py**: poll while visible, page and selector check, banner, D2 choices, claim, capture, upload, complete. A manual shot taken between claim and upload can bring the observation to 5, and the upload would then drop the oldest: re-check the count before uploading and complete `failed` instead (or add a refuse-instead-of-evict upload flag).
- [ ] **system-diagnostics/tests/test_observation_hud_requests.py** (new): the HUD rows above in headless Chrome (skip when Chrome is absent).
- [ ] **system-diagnostics/references/observations.md**: agent captures, limits and privacy.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`

## Milestone 4: Live check on the host app (user present)

*Deferred to Next Turn / Milestone.*

- [ ] **Live check on the host app**: allow once, allow for session, deny, wrong page, expiry; then resolve OBS-017 with `diagnose.py observations resolve` if all pass.

Verifier: `sh frontier-architect/scripts/py.sh -m unittest discover -s system-diagnostics/tests -p "test_observation_*.py"`
