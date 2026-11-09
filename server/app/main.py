"""FastAPI single-worker server (M1). WS /ws/v1/devices/{id} + REST /api/v1/* + /health."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import Depends, FastAPI, Header, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import auth, config, protocol
from .connections import ConnectionManager
from .db import Database, utcnow_iso
from .analysis import AnalysisError, AnalysisRequest, AnalysisService, validate_configuration
from .agent import AgentService
from .queries import QueryError, QueryService
from .monitor_jobs import MonitorService, build_router
from .monitor_events import EventMonitor
from .monitor_periodic import PeriodicMonitor
from .monitor_alerts import build_alert_router
from .agent_monitor import AgentRequest
from .sms import SmsService
from .monitor_sms import MonitorSms
from .photos import PhotoError, PhotoService, build_photo_router, NO_STORE
from .agent_tools import ToolError
from .history_cleanup import CleanupConfirmation, HistoryCleanup
from .event_alarms import build_event_alarm_router

log = logging.getLogger("edge-vlm")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

db: Database | None = None
manager = ConnectionManager()
query_service = QueryService(manager)
sms_service = SmsService(manager)
photo_service = PhotoService(manager)
history_cleanup_service = HistoryCleanup()
analysis_service = AnalysisService()
agent_service = AgentService(analysis_service.lock, query_service, sms_service)
_sweeper_task: asyncio.Task | None = None
event_monitor: EventMonitor | None = None
periodic_monitor: PeriodicMonitor | None = None
monitor_sms: MonitorSms | None = None


def get_db() -> Database:
    assert db is not None
    return db


async def _sweeper() -> None:
    while True:
        try:
            assert db is not None
            n = db.sweep_timeouts()
            sms_service.sweep(db)
            await photo_service.sweep(db)
            if n:
                log.info("query_timeout_sweep count=%d", n)
        except asyncio.CancelledError:
            raise
        except Exception:  # never kill the loop
            log.exception("sweeper error")
        await asyncio.sleep(0.5)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global db, _sweeper_task, event_monitor, periodic_monitor, monitor_sms
    import os

    os.makedirs(os.path.dirname(os.path.abspath(config.DB_PATH)) or ".", exist_ok=True)
    db = Database(config.DB_PATH)
    for role, digest in config.PROMPT_HASHES.items():
        log.info("prompt_loaded role=%s sha256=%s", role, digest)
    db.reset_for_startup()  # P-15: all offline, unfinished queries failed
    await photo_service.startup(db)
    MonitorService(db).expire()  # J1: persisted active/paused Jobs that ended while stopped
    monitor_sms = MonitorSms(db, sms_service)
    monitor_sms.start()
    _sweeper_task = asyncio.create_task(_sweeper())
    event_monitor = EventMonitor(db, analysis_service.lock)
    worker = event_monitor
    worker.start()
    periodic_monitor = PeriodicMonitor(db, query_service, analysis_service.lock)
    periodic = periodic_monitor
    try:
        periodic.start()
        log.info("startup db=%s", config.DB_PATH)
        yield
    finally:
        await periodic.stop()
        await worker.stop()
        await monitor_sms.stop()
        if _sweeper_task:
            _sweeper_task.cancel()
            try:
                await _sweeper_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="Edge VLM M1", lifespan=lifespan)
app.include_router(build_router(get_db, manager))
app.include_router(build_alert_router(get_db))
app.include_router(build_photo_router(get_db, photo_service))
app.include_router(build_event_alarm_router(get_db))


@app.exception_handler(PhotoError)
async def photo_error(request: Request, exc: PhotoError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, headers=NO_STORE,
                        content={"error_code": exc.code, "message": exc.message})


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    if isinstance(exc, Exception) and exc.__class__.__name__ == "HTTPException":
        raise exc
    log.exception("internal error path=%s", request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error_code": "INTERNAL_ERROR", "message": "Internal server error"},
    )


# ---------------- REST ----------------


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/v1/auth/login")
async def admin_login(body: dict):
    token = auth.login(str(body.get("username", "")), str(body.get("password", "")), get_db())
    return {"token": token}


@app.get("/api/v1/devices", dependencies=[Depends(auth.require_admin)])
async def list_devices(authorization: str | None = Header(default=None)) -> dict:
    store = get_db()
    owner = MonitorService(store).owner(authorization)
    latest = store.latest_device_observations(owner)
    return {"devices": [{**device, "latest_observation": latest.get(device["device_id"]),
                         "photo_supported": await manager.supports(device["device_id"], ws, "photo_v1")
                         if (ws := await manager.get(device["device_id"])) is not None else False}
                        for device in store.list_devices()]}


@app.get("/api/v1/reports", dependencies=[Depends(auth.require_admin)])
async def list_reports(device_id: str | None = None, limit: int = 50, before_id: str | None = None):
    if limit < 1 or limit > 200:
        return JSONResponse(
            status_code=422,
            content={"error_code": "INVALID_PAYLOAD", "message": "limit must be 1..200"},
        )
    if device_id is not None and not DEVICE_ID_RE.match(device_id):
        return JSONResponse(
            status_code=422,
            content={"error_code": "INVALID_PAYLOAD", "message": "Bad device_id"},
        )
    before: int | None = None  # E-01 keyset cursor
    if before_id is not None:
        try:
            before = int(before_id)
        except ValueError:
            before = -1
        if before <= 0:
            return JSONResponse(
                status_code=422,
                content={"error_code": "INVALID_PAYLOAD", "message": "before_id must be a positive integer"},
            )
    return {"reports": get_db().list_reports(device_id, limit, before_id=before)}


@app.delete("/api/v1/messages", dependencies=[Depends(auth.require_admin)])
async def wipe_messages():
    m, q = get_db().wipe_history()  # E-02; devices/tokens preserved
    log.info("history wiped messages=%d queries=%d", m, q)
    return {"deleted_messages": m, "deleted_queries": q}


@app.get('/api/v1/messages/cleanup-preview', dependencies=[Depends(auth.require_admin)])
async def preview_history_cleanup(keep_days: int = Query(default=5, ge=1, le=3650),
                                  authorization: str | None = Header(default=None)) -> JSONResponse:
    return JSONResponse(history_cleanup_service.preview(get_db(), keep_days, authorization), headers=NO_STORE)


@app.post('/api/v1/messages/cleanup', dependencies=[Depends(auth.require_admin)])
async def cleanup_history(body: CleanupConfirmation, authorization: str | None = Header(default=None)) -> JSONResponse:
    result = history_cleanup_service.confirm(get_db(), str(body.preview_id), authorization)
    log.info('history cleanup messages=%d', result['deleted_messages'])
    return JSONResponse(result, headers=NO_STORE)


@app.post("/api/v1/devices/{device_id}/queries", status_code=202, dependencies=[Depends(auth.require_admin)])
async def create_query(device_id: str, body: dict):
    if not DEVICE_ID_RE.match(device_id):
        return JSONResponse(status_code=422, content={"error_code": "INVALID_PAYLOAD", "message": "Bad device_id"})
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not 1 <= len(prompt) <= 2000:
        return JSONResponse(status_code=422, content={"error_code": "INVALID_PAYLOAD", "message": "prompt must be 1..2000 chars"})
    timeout_sec = body.get("timeout_sec", config.QUERY_TIMEOUT_DEFAULT_SEC)
    if not isinstance(timeout_sec, int) or isinstance(timeout_sec, bool) or not 1 <= timeout_sec <= 120:
        return JSONResponse(status_code=422, content={"error_code": "INVALID_PAYLOAD", "message": "timeout_sec must be 1..120"})
    try:
        row = await query_service.submit(get_db(), device_id, prompt, timeout_sec)
    except QueryError as exc:
        return JSONResponse(status_code=exc.status_code, content={"error_code": exc.code, "message": exc.message})
    return {key: row[key] for key in ("request_id", "device_id", "status", "created_at")}


@app.get("/api/v1/queries/{request_id}", dependencies=[Depends(auth.require_admin)])
async def get_query(request_id: str):
    try:
        uuid.UUID(str(request_id), version=4)
    except ValueError:
        return JSONResponse(status_code=422, content={"error_code": "INVALID_PAYLOAD", "message": "Bad request_id"})
    row = get_db().get_query(request_id)
    if row is None:
        return JSONResponse(status_code=404, content={"error_code": "INVALID_PAYLOAD", "message": "Unknown request_id"})
    return {
        "request_id": row["request_id"],
        "device_id": row["device_id"],
        "status": row["status"],
        "answer": row["answer"],
        "error_code": row["error_code"],
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
    }


@app.post("/api/v1/analysis", dependencies=[Depends(auth.require_admin)], response_model=None)
async def analyze_history(body: AnalysisRequest) -> StreamingResponse | JSONResponse:
    try:
        validate_configuration()
    except AnalysisError as exc:
        return JSONResponse(status_code=503, content={"error_code": exc.code, "message": exc.message})
    return StreamingResponse(analysis_service.events(get_db(), body), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/v1/agent", dependencies=[Depends(auth.require_admin)], response_model=None)
async def run_agent(body: AgentRequest, authorization: str | None = Header(default=None)) -> StreamingResponse | JSONResponse:
    try:
        validate_configuration()
    except AnalysisError as exc:
        return JSONResponse(status_code=503, content={"error_code": exc.code, "message": exc.message})
    return StreamingResponse(agent_service.events(get_db(), body, authorization), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------------- Web UI (M2, same process; M1 REST/WS contract unchanged) ----------------

import os as _os

_WEB_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(__file__))), "web")
if _os.path.isdir(_WEB_DIR):
    app.mount("/static", StaticFiles(directory=_WEB_DIR), name="static")


@app.get("/", include_in_schema=False)
async def index():
    idx = _os.path.join(_WEB_DIR, "index.html")
    if _os.path.isfile(idx):
        return FileResponse(idx, media_type="text/html; charset=utf-8")
    return JSONResponse(status_code=404, content={"error_code": "INVALID_PAYLOAD", "message": "Web UI not built"})


# ---------------- WebSocket ----------------


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.startswith("Bearer "):
        return authorization[7:]
    return None


@app.websocket("/ws/v1/devices/{device_id}")
async def device_ws(websocket: WebSocket, device_id: str):
    if not DEVICE_ID_RE.match(device_id):
        await websocket.close(code=4403)
        return
    token = _bearer(websocket.headers.get("authorization"))
    store = get_db()
    if not token or not store.verify_device_token(device_id, token):
        # SS3.2: refuse upgrade on bad token (P-02). No token material in logs.
        await websocket.close(code=4401)
        return
    await websocket.accept()
    old = await manager.register(device_id, websocket)
    if old is not None:
        sms_service.disconnect(store, device_id)
        await photo_service.disconnect(store, device_id)
        try:
            await old.close(code=1008)  # P-13: single active connection
        except Exception:
            pass
        log.info("duplicate connection evicted device=%s", device_id)

    async def _fail_pending_offline() -> None:
        owned = await manager.unregister(device_id, websocket)
        if owned:
            sms_service.disconnect(store, device_id)
            await photo_service.disconnect(store, device_id)
            store.set_offline(device_id)
            n = store.fail_device_queries(device_id)
            log.info("disconnect device=%s failed_queries=%d", device_id, n)

    try:
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=config.HELLO_TIMEOUT_SEC)
        except (asyncio.TimeoutError, WebSocketDisconnect):
            try:
                await websocket.close(code=1008)
            except Exception:
                pass
            await _fail_pending_offline()
            return
        # hello must be first valid message; validate lightly here
        if len(raw.encode("utf-8")) > config.MAX_MESSAGE_BYTES:
            await websocket.close(code=1009)
            return
        try:
            first = json.loads(raw)
        except json.JSONDecodeError:
            await websocket.send_text(json.dumps(protocol.build_error(device_id, "INVALID_JSON", "Malformed JSON", None)))
            try:
                await websocket.close(code=1008)
            except Exception:
                pass
            await _fail_pending_offline()
            return
        if not isinstance(first, dict):
            await websocket.close(code=1008)
            return
        err = protocol.validate_envelope(first, device_id) or (
            None if first.get("type") == "hello" else "INVALID_PAYLOAD"
        )
        perr = protocol.validate_payload("hello", first.get("payload", {})) if err is None else err
        if err is not None or perr is not None or first.get("request_id") is not None:
            code = perr if perr else (err or "INVALID_PAYLOAD")
            await websocket.send_text(
                json.dumps(protocol.build_error(device_id, code, "Invalid hello", first.get("message_id") if isinstance(first, dict) else None))
            )
            try:
                await websocket.close(code=1008)
            except Exception:
                pass
            await _fail_pending_offline()
            return
        extensions = {"sms_v1", "photo_v1"}.intersection(first["payload"].get("capabilities", []))
        ok = await manager.mark_hello(device_id, websocket)
        if not ok:
            await _fail_pending_offline()
            return
        store.set_online(device_id, str(first["payload"].get("app_version")))
        store.touch(device_id)
        hello_ack = protocol.build_hello_ack(
            device_id, config.QUERY_TIMEOUT_DEFAULT_SEC, config.MAX_MESSAGE_BYTES,
            heartbeat_interval_sec=config.HEARTBEAT_INTERVAL_SEC,
        )
        if extensions:
            hello_ack["payload"]["enabled_extensions"] = sorted(extensions)
        await websocket.send_text(json.dumps(hello_ack))
        await manager.mark_hello(device_id, websocket, extensions=extensions)
        log.info("hello_ack device=%s", device_id)

        while True:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                break
            if len(raw.encode("utf-8")) > config.MAX_MESSAGE_BYTES:
                try:
                    await websocket.close(code=1009)  # P-12
                except Exception:
                    pass
                break
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_text(json.dumps(protocol.build_error(device_id, "INVALID_JSON", "Malformed JSON", None)))
                continue
            if not isinstance(msg, dict):
                await websocket.send_text(json.dumps(protocol.build_error(device_id, "INVALID_PAYLOAD", "Message must be an object", None)))
                continue
            err = protocol.validate_envelope(msg, device_id)
            if err is not None:
                await websocket.send_text(
                    json.dumps(protocol.build_error(device_id, err, "Envelope validation failed",
                                                     msg.get("message_id") if isinstance(msg.get("message_id"), str) else None,
                                                     msg.get("request_id") if isinstance(msg.get("request_id"), str) else None))
                )
                continue
            mtype = msg["type"]
            if mtype == "error" and await manager.supports(device_id, websocket, "sms_v1"):
                if (protocol.validate_payload("error", msg["payload"]) is None
                        and await manager.is_ready(device_id, websocket)
                        and sms_service.record_error(store, device_id, msg)):
                    continue
            if mtype in ("hello", "hello_ack", "query", "sms_send", "photo_capture", "error"):
                # device must not send these post-handshake (query is server->device)
                await websocket.send_text(
                    json.dumps(protocol.build_error(device_id, "INVALID_PAYLOAD", f"Unexpected type {mtype}", msg["message_id"], msg["request_id"]))
                )
                continue
            issue = protocol.payload_validation_issue(mtype, msg["payload"])
            if issue is not None:
                log.warning("payload_rejected device=%s type=%s message=%s issue=%s",
                            device_id, mtype, msg["message_id"], issue)
                await websocket.send_text(
                    json.dumps(protocol.build_error(device_id, "INVALID_PAYLOAD", "Payload validation failed: " + issue, msg["message_id"], msg["request_id"]))
                )
                continue
            await _handle_device_message(device_id, websocket, msg)
    finally:
        await _fail_pending_offline()


async def _handle_device_message(device_id: str, ws: WebSocket, msg: dict) -> None:
    if not await manager.is_ready(device_id, ws):
        return  # a replaced connection cannot finish the new connection's query
    store = get_db()
    mtype = msg["type"]
    store.touch(device_id)
    if mtype == "photo_result":
        try:
            if not await manager.supports(device_id, ws, "photo_v1"):
                raise PhotoError(422, "INVALID_PAYLOAD")
            await photo_service.record(store, ws, msg)
        except PhotoError:
            await ws.send_text(json.dumps(protocol.build_error(device_id, "INVALID_PAYLOAD",
                "사진 결과에 대응하는 유효한 요청이 없습니다.", msg["message_id"], msg["request_id"]), ensure_ascii=False))
        return  # No photo result ACK: HTTP upload is the completion receipt.
    if mtype == "sms_result":
        try:
            if not await manager.supports(device_id, ws, "sms_v1"):
                raise ToolError("INVALID_PAYLOAD", "SMS 확장이 승인되지 않았습니다.")
            duplicate = sms_service.record_result(store, device_id, msg)
        except ToolError as exc:
            reply = protocol.build_error(device_id, "INVALID_PAYLOAD", exc.message, msg["message_id"], msg["request_id"])
        else:
            reply = protocol.build_ack(device_id, msg["request_id"], msg["message_id"], "duplicate" if duplicate else "accepted")
        await ws.send_text(json.dumps(reply, ensure_ascii=False))
        return
    if mtype in ("report", "event"):
        # commit-then-ACK (SS5.7); duplicate -> duplicate ACK, single row (P-04)
        inserted = store.insert_message(device_id, msg["message_id"], mtype, msg["payload"], msg["timestamp"])
        ack = protocol.build_ack(device_id, None, msg["message_id"], "accepted" if inserted else "duplicate")
        await ws.send_text(json.dumps(ack, ensure_ascii=False))
        if inserted and event_monitor is not None:
            event_monitor.notify()
        log.info("stored type=%s device=%s duplicate=%s", mtype, device_id, not inserted)
    elif mtype == "status":
        store.store_status(device_id, msg["payload"])  # E-03 snapshot, still no ACK (SS7.2)
        return
    elif mtype == "ack":
        # device accepts a query -> pending -> accepted (SS8.1)
        rid = msg["request_id"]
        if isinstance(rid, str):
            if await manager.supports(device_id, ws, "photo_v1"):
                try:
                    await photo_service.record(store, ws, msg)
                except PhotoError:
                    pass  # An ACK may instead belong to a legacy query or SMS.
            if await manager.supports(device_id, ws, "sms_v1"):
                sms_service.record_ack(store, device_id, rid, msg["payload"]["ack_message_id"])
            q = store.get_query(rid)
            if q is not None and q["device_id"] == device_id:
                if store.set_query_accepted(rid):
                    log.info("query accepted device=%s request=%s", device_id, rid)
    elif mtype == "query_result":
        rid = msg["request_id"]
        q = store.get_query(rid)
        if q is None or q["device_id"] != device_id:
            return
        p = msg["payload"]
        store.sweep_timeouts()  # reject results after expires_at even between sweeps
        if p["status"] == "success":
            done = store.finish_query(rid, "completed", p["answer"], None)
        else:
            done = store.finish_query(rid, "failed", None, p["error_code"])
        if done:
            query_service.record_result(device_id, rid, p, utcnow_iso())
            log.info("query finished device=%s request=%s status=%s", device_id, rid, p["status"])
        # else: late result after terminal state -> ignored (NFR-004)
