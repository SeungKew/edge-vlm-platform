# AGENTS.md — edge-vlm

FastAPI + SQLite server, Python virtual device, and vanilla-JS admin web for a phone-based VLM monitoring system. M1/M2 are implemented. **M3 (Android app) and M4 (camera/local VLM) are external components and out of scope for this repo (E-04)** — never implement or rebuild them here. Next work is server/web upkeep plus external integration validation (M5), which remains unverified: never claim device/Android/VLM acceptance without evidence. Baseline: 744 pytest tests pass (2026-11-01), with the local LLM mocked.

## Source of truth (in order)

1. `docs/edge_vlm_websocket_protocol_v1.0.md` — wire contract; wins on any conflict.
2. `docs/edge_vlm_mvp_requirements_v1.0.md` — product behavior (AND/SRV/WEB/NFR IDs).
3. `docs/implementation-plan.md` — gates: M1 → M2 → external validation/M5 (M3/M4 gates do not apply here).
4. `docs/decisions.md` — accepted records E-01…E-27; read the relevant E-xx before changing behavior.
5. Extension/operations docs: `docs/edge_vlm_sms_protocol_v1.0.md` (E-20), `docs/edge_vlm_photo_protocol_v1.0.md` (E-23), `docs/runtime-configuration.md` (E-21), `docs/agent.md` + `docs/agent-tools.md` (tool schemas), `docs/monitor-jobs.md`, `docs/monitor-acceptance.md` (J7 results + external acceptance), `docs/LLM서버연동명세서.md`.
6. `docs/development.md` — server/web/simulator implementation detail, requirement→test map, run/diagnostic notes (moved out of the public README).

`README.md` at the repository root is the **public** overview/install/run document. Keep internal development detail in `docs/development.md`, not in `README.md`.

Need a spec change? Do not edit code first: append a proposal + affected tests to `docs/decisions.md` and ask the user.

## Layout

- `server/app/main.py` — FastAPI app, admin REST, device WS endpoint, lifespan/sweeper. Monitor/photo routers are registered from `monitor_jobs.py`, `monitor_alerts.py`, `photos.py`.
- `server/app/protocol.py` envelope/payload validation; `db.py` SQLite schema; `connections.py` in-memory `device_id→socket`; `queries.py`; `auth.py`; `provision.py` CLI.
- Feature services: `analysis.py` (history analysis), `agent*.py` (Agent + tools), `monitor_*.py` (J1–J7), `sms.py`, `photos.py`.
- `simulator/virtual_device.py` — CLI virtual device with fault-injection modes.
- `web/` — vanilla HTML/CSS/JS served by the same process at `/` and `/static`; no SPA framework, no broker.
- `server/tests/` — pytest. `server/tests/browser/*.js` are CDP UI checks; `live_*.py` are opt-in real-LLM acceptance scripts.
- SQLite schema uses `CREATE TABLE IF NOT EXISTS`; new columns go in the additive `MONITOR_EVALUATOR_COLUMNS` map in `db.py` (no migration tool).
- Single Uvicorn worker is mandatory: sockets and APScheduler live in process memory.

## Commands

```bash
# setup
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
cp .env.example .env   # placeholders only, never real secrets

# provision a device — token printed ONCE, only the hash is stored
EDGE_VLM_DB_PATH=./data/edge_vlm.db .venv/bin/python -m server.app.provision --device-id phone001

# server (single worker is fixed)
EDGE_VLM_DB_PATH=./data/edge_vlm.db EDGE_VLM_ADMIN_USERNAME=admin EDGE_VLM_ADMIN_PASSWORD=<pw> \
  .venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1

# virtual device (separate terminal)
.venv/bin/python -m simulator.virtual_device --server ws://127.0.0.1:8000 \
  --device-id phone001 --token <TOKEN> --reports 2 --event
# fault-injection modes: --mode normal|camera-fail|vlm-fail|busy|always-busy|slow|no-ack|no-result|no-hello
```

Use `.venv` (Python 3.12.3 here); never install into the system Python. There is no CI or lint/typecheck config — pytest, `node --check`, and the Chromium harness are the checks.

## Verification

- Full suite: `.venv/bin/python -m pytest server/tests/ -q` (744 passed, ~38s; LLM APIs are mocked, no key or network needed; the one warning is the Starlette TestClient/httpx deprecation).
- Focused: `.venv/bin/python -m pytest server/tests/test_photos.py -q`, or `... -k test_P05` (tests are named after protocol/requirement IDs).
- UI: `node --check web/app.js`; browser checks with
  `.venv/bin/python server/tests/agent_ui_browser.py [--monitor|--dashboard|--photos] [--dark]`.
  It drives an installed Chromium/headless shell over CDP (no Playwright package), renders the real HTML/CSS/JS with mocked API/SSE, and writes screenshots to `/tmp/edge-vlm-*-ui-*.png`.
- Opt-in live acceptance (real local Qwen, temp DB, synthetic WS; prompts for the key with getpass): `.venv/bin/python server/tests/live_agent_browser.py` and `python -m server.tests.live_monitor_agent`. Never point these at the operational DB or commit keys.
- Choose scope by behavior, not diff size (repo convention):
  - docs/comments/task records → content review + `git diff --check`
  - copy/CSS → inspect the affected screen; `node --check` only if JS changed
  - UI behavior → syntax check, relevant UI/API tests, focused browser flow (desktop + mobile when layout changes)
  - isolated API/service/config-value change → relevant tests; add a regression test for meaningful new behavior
  - auth/security, wire/ACK/query state machine, DB schema, startup/recovery, shared config loader, dependencies, broad refactor → focused tests, then the full suite
  - full suite also for milestone/release verification or when asked.
- Do not add tests that only pin wording/colors. Reproduce a bug before fixing it. Never delete or skip failing tests. Report unrun checks as `not run`. Run the relevant checks once after the final change; don't re-run them just to update test-result notes.

## Config / runtime gotchas

- No dotenv: `server/app/config.py` reads `EDGE_VLM_*` env at import time; `.env.example` is only a template. Restart after any config change.
- Two root configs: `config.json` (LLM endpoint/model/options, `server.heartbeat_interval_sec`) and `runtime-config.json` (monitor/scheduler/Agent/SMS policy + prompt paths). Overrides: `EDGE_VLM_CONFIG_PATH`, `EDGE_VLM_RUNTIME_CONFIG_PATH`. The LLM key is read only from the env var named by `llm.api_key_env`; never put keys in JSON.
- `runtime-config.json` and `prompts/*.md` are validated/cached at startup; invalid values fail startup with a sanitized error. Relative prompt paths resolve against the runtime JSON's directory. Explicit `EDGE_VLM_MONITOR_*` / `EDGE_VLM_AGENT_*` env values still override JSON.
- Tests monkeypatch module-level constants (`DB_PATH`, admin creds) and then `importlib.reload(main)`, so import `server.app.main` inside fixtures (see `server/tests/conftest.py`).
- `EDGE_VLM_REQUIRE_ADMIN_AUTH` defaults to true; only disable for local dev.
- When changing anything under `web/`, bump the `?v=` query for that asset in `web/index.html` — stale browser caches have caused reported "fix not applied" bugs.
- User-facing docs and UI text are Korean; keep new strings Korean.

## Wire contract — do not invent

- Exact paths: `WS /ws/v1/devices/{device_id}`, `GET /api/v1/devices`, `GET /api/v1/reports?device_id=..&limit=50`, `POST /api/v1/devices/{device_id}/queries`, `GET /api/v1/queries/{request_id}`, `GET /health`. Also: `POST /api/v1/auth/login`; admin-auth'd: `DELETE /api/v1/messages`, `POST /api/v1/analysis`, `POST /api/v1/agent`. Monitor/photo endpoints are documented in their own docs (photo PUT authenticates the device token, not admin). No aliases like `/api/query`, and no new message types or error codes outside the documented negotiated extensions.
- Envelope always: `protocol_version:"1.0"`, `type`, `message_id` (UUIDv4, reused on retry), `device_id` (`^[A-Za-z0-9_-]{1,64}$`, must match URL), tz-aware `timestamp`, `request_id` (UUID for query family, else `null`), object `payload`.
- Limits: 64 KiB UTF-8 per message (close 1009 if over); `text` 1–4000 chars, `prompt` 1–2000, `timeout_sec` 1–120 (default 60).
- `hello` within 5s; no `report`/`event`/`query_result` before `hello_ack`. A duplicate `device_id` connection evicts the old one with 1008.
- `report`/`event`: ACK only after the SQLite COMMIT; dedup on `UNIQUE(device_id, message_id)` with `status:duplicate` on resend. `status` snapshots are best-effort and never retransmitted.
- Query: POST returns `202 + request_id` immediately; one concurrent query per device (excess → `DEVICE_BUSY`); `capture_mode:fresh_frame` only; terminal states immutable; registered-offline POST → `409`, unregistered device → `404 + DEVICE_OFFLINE` (judgment call, see `docs/development.md`), mid-query disconnect → `failed/DEVICE_OFFLINE`, timeout → `timed_out/QUERY_TIMEOUT`; never auto-retry a query after reconnect.
- Connections live only in memory; restart marks all devices offline and fails pending queries (no durable retry queue). Client reconnect uses exponential backoff + jitter (cap 30s).
- SMS and photos are negotiated optional extensions (`sms_v1`, `photo_v1`); read their protocol docs before touching them.

## Security / scope guards

- Device auth is `Authorization: Bearer <device_token>` on the WS upgrade (and E-23 request-bound photo PUT); tokens are hashed, never logged, never placed in query strings.
- WS payloads stay text-only. The only image path is E-23's authenticated raw-JPEG HTTPS PUT/GET (≤2 MiB, long edge ≤1280 px, 5-minute retention); no base64/video/audio upload.
- Never log tokens, headers, raw prompts, SMS recipients/bodies, or images. Secrets and captures stay out of git (`.env.example` only).
- `ws://` is for localhost; real deployments need WSS/HTTPS plus admin auth. Use only the configured local OpenAI-compatible endpoint — never call public OpenAI or start model servers. VLM output is suspicion text, never a safety guarantee — the UI must keep saying so.
- Do not build unsolicited infrastructure (brokers, extra services, Android/VLM code).

## Multi-agent workflow

1. Read `TASKS.md` and `PROGRESS.md` first; map work to P-xx / SRV-xxx / WEB-xxx / E-xx IDs.
2. Patch, don't rewrite. Type hints on every function/method. Don't delete other agents' behavior; check blast radius. The working tree often has uncommitted work from other agents — never revert or clean it.
3. TDD for behavior changes: write a focused failing test first where useful.
4. Hand off: update task status in `TASKS.md`, record changes/tests/repro commands and known risks in `PROGRESS.md`, and mark unverified work `not run`.
