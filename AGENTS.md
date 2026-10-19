# AGENTS.md — edge-vlm

> M2 done (2026-10-14): + `web/` admin UI served same-process (`/`), 30 tests. M2 ext (2026-10-19): keyset paging + history wipe (E-01/E-02) + **v0.2 control-room dashboard** — device cards w/ live status, merged timeline, critical alarm banner+WebAudio, 5s REST polling (E-03 status snapshot table + additive `status` field on devices). v0.2.1 (2026-10-19): absolute timeline clock (MM-DD HH:mm:ss) + persistent warning/critical alert panel (localStorage; dismissed by admin only; restored without beep). v0.2.2 (2026-10-19): side-by-side query/answer with fixed-height inner-scroll answer box (successful completion shows answer only, no status text). v0.2.3 (2026-10-19): query card at full timeline width (own row under devices+alerts), answer box compact 180px. v0.2.4: answer box raised to card top (beside the h2, via grid row span). v0.2.5: topbar clock MM-DD HH:mm (minute precision, no server calls). 47 tests. Older UI replaced; return to v0.1 via git tag if needed. Start at M3; do not build real VLM / infra until gated.

## Source of truth (in order)

1. `docs/edge_vlm_websocket_protocol_v1.0.md` — wire contract (endpoints, envelope, ACK, errors, timeouts). Wins on any conflict.
2. `docs/edge_vlm_mvp_requirements_v1.0.md` — product behavior (AND/SRV/WEB/NFR IDs).
3. `docs/implementation-plan.md` — M1→M5 gates. Never skip ahead without passing current gate.
4. Spec change needed? Do not edit code first: append proposal + affected tests to `docs/decisions.md` and ask user.

## Stack / layout

- Server: Python 3.11+, FastAPI, single Uvicorn worker, SQLite, pytest. Static vanilla HTML/CSS/JS served by same process (M2). No SPA framework, no MQTT/Redis/Kafka/Broker.
- Target layout: `server/app/ + server/tests/`, `simulator/` (virtual device, M1), `web/` static (M2), `android/` Kotlin + CameraX + OkHttp (M3+ only).
- Time: ISO-8601 with timezone on wire, UTC internally.

## Wire contract — do not invent

- Paths are exact: `WS /ws/v1/devices/{device_id}`, `GET /api/v1/devices`, `GET /api/v1/reports?device_id=..&limit=50`, `POST /api/v1/devices/{device_id}/queries`, `GET /api/v1/queries/{request_id}`, `GET /health`. No shortcuts like `/api/query`.
- Envelope always: `protocol_version:"1.0"`, `type`, `message_id` (UUIDv4, kept on retry), `device_id` (`^[A-Za-z0-9_-]{1,64}$`, must match URL), `timestamp` (tz-aware), `request_id` (UUID for query-family else `null`), `payload` (object).
- Limits: 64 KiB UTF-8 bytes per message (close 1009 if over); `text` 1–4000 chars, `prompt` 1–2000 chars, `timeout_sec` 1–120 (default 60). Unknown fields ignored; missing/type errors, bad version → `error`, never add new types/codes.
- `hello` within 5s of connect; no `report`/`event`/`query_result` before `hello_ack`. Duplicate `device_id` connection: kill old with 1008.
- `report`/`event`: server ACKs only **after** SQLite COMMIT; dedup on `UNIQUE(device_id, message_id)`, resend-ACK `status:duplicate`. Device keeps unacked in persistent queue (keep `event` over old `report` at capacity), same `message_id` on retry. `status` is best-effort, never retransmitted.
- Query: `POST` returns `202 + request_id` immediately (never block on VLM); browser polls `GET` every 1s. States `pending→accepted→completed|failed|timed_out`, terminal states immutable. Device `ack(query)` ≤5s (acceptance only), one concurrent query per device (excess → `query_result error DEVICE_BUSY`), `capture_mode:fresh_frame` only, check `expires_at` before inferring, late results ignored. Offline at POST → `409 DEVICE_OFFLINE`; mid-query disconnect → `failed/DEVICE_OFFLINE`; no result in timeout → `timed_out/QUERY_TIMEOUT`; never auto-retry `query` after reconnect.
- Connection mgmt: in-memory `device_id→socket` only (never DB); restart resets all to `offline` and fails pending queries (no durable retry queue). Backoff with jitter (cap 30s), server Ping 20s / Pong timeout 20s.

## Security / scope guards

- `Authorization: Bearer <device_token>` on WS upgrade only (never query string); store hash not plaintext; never log tokens, headers, images, or raw prompts. `ws://` localhost only; real nets require WSS/HTTPS + admin auth (default-on, separate from device tokens).
- Text-only payloads. No image/base64/video/audio upload — verify with traffic capture. VLM output is suspicion text, never a safety guarantee (surface in UI).
- Secrets (`.env`, tokens, keys, captures) never committed; only `.env.example` with placeholders.

## Workflow

- Per task: map req/protocol IDs → write failing test → minimal impl → full suite → update README with repro commands → commit-ready state. P-01~P-15 IDs map 1:1 to protocol §12.2; never redefine them. M1 needs one automated test per P-item covering 409/401/hello-timeout/bad-payload/oversize/duplicate/restart-reconnect.
- Never delete/skip failing tests to pass. Report unverified work as `미실행`, plus: changed files, req/protocol mapping, exact commands with pass/fail, open risks/decisions, next gate only if current gate passed.
