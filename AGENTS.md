# AGENTS.md — edge-vlm

> M1+M2 done (server, virtual device, admin web UI, v0.2.5 + E-05 local text analysis; 110 tests pass as of 2026-10-29). **M3 (Android) and M4 (camera/local VLM) are out of scope for this repository: another developer has already implemented them.** Do not implement or rebuild them here. Next work is server/web upkeep and integration validation with the external implementation (M5); external validation remains unverified. Do not build unsolicited infrastructure. Management UI was replaced at v0.2; previous versions are recoverable via `git tag v0.1` / `v0.2`. UI changelog lives in `README.md` — do not duplicate it here.

## Source of truth (in order)

1. `docs/edge_vlm_websocket_protocol_v1.0.md` — wire contract (endpoints, envelope, ACK, errors, timeouts). Wins on any conflict.
2. `docs/edge_vlm_mvp_requirements_v1.0.md` — product behavior (AND/SRV/WEB/NFR IDs).
3. `docs/implementation-plan.md` — repository gates: M1 → M2 → external integration validation/M5. M3/M4 implementation gates do not apply here (E-04); retain their requirements as external integration acceptance criteria. Never assume external validation passed without evidence.
4. Spec change needed? Do not edit code first: append proposal + affected tests to `docs/decisions.md` (existing records E-01…E-08) and ask the user.

## Environment & stack

- E-21 operational settings live in root `runtime-config.json` (`EDGE_VLM_RUNTIME_CONFIG_PATH` override), independently of LLM connection `config.json`. Four `prompts/*.md` files supply static LLM system prompts. Policy and prompt contents are cached at import/startup; restart after changes. Relative prompt paths resolve against the runtime JSON directory. Invalid runtime policy/prompt files fail startup with a sanitized error. Existing explicit MONITOR/AGENT env overrides remain supported. New Job defaults do not modify existing DB Jobs. See `docs/runtime-configuration.md`.

- Always use `.venv` (Python 3.12.3 in this environment); never install into the system Python; keep `server/requirements.txt` minimal and stable.
- FastAPI, single Uvicorn worker (`--workers 1`), SQLite (`data/`, gitignored). Vanilla HTML/CSS/JS served by the same process (`/` → `web/`, `/static`); no SPA framework, no MQTT/Redis/Kafka/broker.
- **No dotenv loader**: `server/app/config.py` reads `EDGE_VLM_*` env vars at import time only. `.env.example` is just a template — export the vars on the command line every run. `EDGE_VLM_REQUIRE_ADMIN_AUTH=true` is the default; set false for local dev only.
- Config values (`DB_PATH`, admin creds…) are module-level constants; tests monkeypatch them and then `importlib.reload(main)` — so import `server.app.main` *inside* fixtures after patching, as `server/tests/conftest.py` does.
- E-05/E-06 history analysis uses an existing OpenAI-compatible local LLM per `docs/LLM서버연동명세서.md`; never start models or use public OpenAI endpoints. Root `config.json` configures the endpoint/model/options; `EDGE_VLM_CONFIG_PATH` can select another file. Export the key variable named by `llm.api_key_env` before server startup. Explicit legacy `LOCAL_LLM_BASE_URL`/`LOCAL_LLM_TIMEOUT_SEC` env values override JSON. JSON/env are read at import time; restart after changes. The SDK key stays server-side and out of JSON; history analysis is text-only and independent of device queries.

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

## Verification by change impact

Choose checks by the behavior affected, not the number of edited lines or the file name. Use the smallest scope that can detect a meaningful regression; a one-line authentication change can require the full suite, while a label in a shared JS file does not.

| Change | Required checks | Full Python suite? |
|---|---|---|
| Documentation, comments, task/progress records | Review content/links and `git diff --check` | No |
| Labels, placeholders, colors, spacing, simple CSS | Review changed output; run `node --check web/app.js` only if JS changed. Check the affected screen when layout/wrapping/visibility could change | No |
| UI behavior: ordering, polling, dialogs, reset, streaming | JS syntax check, relevant existing UI/API tests, and a focused browser/DOM check of the affected flow. Layout changes: desktop and mobile | No, unless backend impact also warrants it |
| Isolated API/service/simulator logic or valid configuration-value change | Relevant test functions/files; configuration values also need parsing/type checks. Add a focused regression test for meaningful new behavior/bug fixes | No, if the impact is understood and isolated |
| Authentication/security, wire validation/ACK/query state machine, DB schema/migration, startup/recovery, shared backend configuration loader, dependencies, broad refactor | Relevant focused tests first, then `.venv/bin/python -m pytest server/tests/ -q`. Include JS/browser checks only when the UI is affected | Yes |

- Full suite is also required for milestone completion, release verification, or an explicit user request. Current baseline: 110 passed, with local LLM APIs mocked.
- Examples of focused runs: `.venv/bin/python -m pytest server/tests/test_analysis.py -q`, `.venv/bin/python -m pytest server/tests/test_heartbeat.py -q`, or `.venv/bin/python -m pytest server/tests/test_m1_protocol.py -k test_P05 -q`.
- Do not add automated tests that only pin wording/colors or duplicate implementation. For logic changes, prefer tests of observable behavior and reproduce the bug before fixing it.
- Run relevant checks once after the final code change. Do not repeat them solely for test-result documentation edits or broaden testing after success without a new change, failure, or unresolved concern.
- Escalate scope when a failure or uncertain dependency indicates wider impact; preserve failures and investigate rather than skipping tests.
- Real LLM/device/network checks are needed for changes to connection/compatibility or explicit integration requests, not for every label/UI edit. Use synthetic data and report checks that were not run honestly.

## Wire contract — do not invent

- E-20 SMS extension is approved by the user's server implementation request. `docs/edge_vlm_sms_protocol_v1.0.md` defines negotiated `sms_v1`, `sms_send`/`sms_result`, SMS request IDs and commit ACKs. Its recipient/body and result retry exceptions apply only to SMS; the legacy rules below remain unchanged for other types. Direct Agent SMS is implemented; monitoring-triggered SMS actions remain unimplemented and actual Android/SIM integration acceptance remains unverified as recorded in TASKS.md.

- Paths are exact: `WS /ws/v1/devices/{device_id}`, `GET /api/v1/devices`, `GET /api/v1/reports?device_id=..&limit=50`, `POST /api/v1/devices/{device_id}/queries`, `GET /api/v1/queries/{request_id}`, `GET /health`. No shortcuts like `/api/query`. Admin-auth'd `POST /api/v1/auth/login`, `DELETE /api/v1/messages` also exist.
- Envelope always: `protocol_version:"1.0"`, `type`, `message_id` (UUIDv4, kept on retry), `device_id` (`^[A-Za-z0-9_-]{1,64}$`, must match URL), `timestamp` (tz-aware), `request_id` (UUID for query-family else `null`), `payload` (object).
- Limits: 64 KiB UTF-8 bytes per message (close 1009 if over); `text` 1–4000 chars, `prompt` 1–2000 chars, `timeout_sec` 1–120 (default 60). Unknown fields ignored; missing/type errors, bad version → `error`, never add new types/codes.
- `hello` within 5s of connect; no `report`/`event`/`query_result` before `hello_ack`. Duplicate `device_id` connection: kill old with 1008. Unregistered `device_id` steps: auth fails → close; query POST → `404 + DEVICE_OFFLINE` (judgment call, see README) vs offline device `409`.
- `report`/`event`: server ACKs only **after** SQLite COMMIT; dedup on `UNIQUE(device_id, message_id)`, resend-ACK `status:duplicate`. Device keeps unacked messages in a persistent queue (keep `event` over old `report` at capacity), same `message_id` on retry. `status` follows `hello_ack.heartbeat_interval_sec` from `config.json` server settings (currently 60s; fallback 30s), snapshot persisted in `device_status`, best-effort, never retransmitted.
- Query: `POST` returns `202 + request_id` immediately (never block on VLM); browser polls `GET` every 1s. States `pending→accepted→completed|failed|timed_out`, terminal states immutable. Device `ack(query)` ≤5s (acceptance only), one concurrent query per device (excess → `query_result error DEVICE_BUSY`), `capture_mode:fresh_frame` only, check `expires_at` before inferring, late results ignored. Offline at POST → `409 DEVICE_OFFLINE`; mid-query disconnect → `failed/DEVICE_OFFLINE`; no result in timeout → `timed_out/QUERY_TIMEOUT`; never auto-retry `query` after reconnect.
- Connection mgmt: in-memory `device_id→socket` only (never DB); restart resets all to `offline` and fails pending queries (no durable retry queue). Client reconnect: exponential backoff + jitter (cap 30s). WS Ping/Pong per protocol doc defaults: server Ping 20s / Pong timeout 20s (configurable server-side).

## Security / scope guards

- `Authorization: Bearer <device_token>` on WS upgrade only (never query string); store hash not plaintext; never log tokens, headers, images, or raw prompts. `ws://` localhost only; real networks require WSS/HTTPS + admin auth (default-on, separate from device tokens).
- Text-only payloads. No image/base64/video/audio upload — verify with traffic capture. VLM output is suspicion text, never a safety guarantee (surface in UI).
- Secrets (`.env`, tokens, keys, captures) never committed; only `.env.example` with placeholders.

## Multi-agent workflow

Follow this process strictly.

**1. Prepare**
- Read `TASKS.md` and `PROGRESS.md` before starting work to pick up context from previous agents.
- Map your assigned task to requirement/protocol IDs (P-xx / SRV-xxx / AND-xxx).

**2. Code & git rules**
- **Patch, don't rewrite**: edit only the parts you need; never overwrite whole files (avoids truncation and losing other agents' work).
- **Type hints** on every function and method.
- **Don't delete** existing behavior or other agents' changes; check blast radius before large edits.
- **TDD for behavior changes**: write a focused failing test first where useful, then verify at the scope defined above. Documentation and cosmetic changes do not require new tests. Never delete or skip failing tests just to pass.

**3. Hand off**
- Update your task status in `TASKS.md`.
- Record key changes, test pass/fail results, and repro commands in `PROGRESS.md`.
- Mark unverified work as `not run` and leave clear known issues / open risks for the next agent. Only move to the next milestone gate after passing the current one.
