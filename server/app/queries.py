"""Shared existing query dispatch and bounded Agent waits; no new wire messages."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from . import config, protocol
from .agent_tools import ToolError, VisualAnalysisArgs, VisualAnalysisResult, _authorize
from .connections import ConnectionManager
from .db import Database

log = logging.getLogger("edge-vlm")


class QueryError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class QueryService:
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self._dispatch_lock = asyncio.Lock()
        self.pending: dict[str, dict] = {}

    async def submit(
        self, store: Database, device_id: str, prompt: str, timeout_sec: int, *,
        request_id: str | None = None, track_result: bool = False,
        guard: Callable[[], bool] | None = None,
    ) -> dict:
        async with self._dispatch_lock:
            if store.get_device(device_id) is None:
                raise QueryError("DEVICE_OFFLINE", "Unknown device", 404)
            ws = await self.manager.get(device_id)
            if ws is None:
                raise QueryError("DEVICE_OFFLINE", "Device offline")
            if guard is not None and not guard():
                raise QueryError("INTERNAL_ERROR", "Query no longer active")
            if track_result:
                store.sweep_timeouts()
                if store.has_active_query(device_id):
                    raise QueryError("DEVICE_BUSY", "Device has an active query")
            rid = request_id or str(uuid.uuid4())
            expires = (datetime.now(timezone.utc) + timedelta(seconds=timeout_sec)).isoformat()
            store.create_query(rid, device_id, prompt, expires)
            if track_result:
                self.pending[rid] = {"device_id": device_id, "payload": None, "received_at": None}
        # Do not hold a global lock while writing to a possibly slow socket.
        try:
            await ws.send_text(json.dumps(protocol.build_query(device_id, rid, prompt, timeout_sec, expires), ensure_ascii=False))
        except asyncio.CancelledError:
            if not track_result:
                store.finish_query(rid, "failed", None, "INTERNAL_ERROR")
            raise
        except Exception:
            store.finish_query(rid, "failed", None, "DEVICE_OFFLINE")
            self.pending.pop(rid, None)
            log.warning("query send failed device=%s request=%s", device_id, rid)
            raise QueryError("DEVICE_OFFLINE", "Device offline") from None
        log.info("query created device=%s request=%s", device_id, rid)
        row = store.get_query(rid)
        if row is None:
            raise QueryError("INTERNAL_ERROR", "Query history was removed", 409)
        return row

    def record_result(self, device_id: str, request_id: str, payload: dict, received_at: str) -> None:
        """Called only after the existing DB terminal transition succeeds."""
        pending = self.pending.get(request_id)
        if pending is not None and pending["device_id"] == device_id and pending["payload"] is None:
            pending["payload"] = dict(payload)
            pending["received_at"] = received_at

    async def wait_result(self, store: Database, request_id: str) -> dict:
        while True:
            row = store.get_query(request_id)
            if row is None:
                raise QueryError("INTERNAL_ERROR", "Query history was removed")
            if row["status"] in ("completed", "failed", "timed_out"):
                return row
            await asyncio.sleep(0.05)


class VisualAnalysisTool:
    def __init__(self, store: Database, service: QueryService) -> None:
        self.store = store
        self.service = service

    async def request_visual_analysis(self, device_id: str, prompt: str, *, authorization: str | None) -> dict:
        _authorize(authorization)
        try:
            args = VisualAnalysisArgs(device_id=device_id, prompt=prompt)
        except ValidationError:
            raise ToolError("INVALID_ARGUMENT", "장치 ID와 질문(1~2000자)을 확인하세요.") from None
        rid = str(uuid.uuid4())
        row: dict | None = None
        try:
            async with asyncio.timeout(config.AGENT_VISUAL_TIMEOUT_SEC):
                await self.service.submit(self.store, args.device_id, args.prompt, config.AGENT_VISUAL_TIMEOUT_SEC,
                                          request_id=rid, track_result=True)
                row = await self.service.wait_result(self.store, rid)
            _authorize(authorization)
            metadata = self.service.pending.get(rid, {})
            payload = metadata.get("payload") or {}
            return VisualAnalysisResult(
                device_id=args.device_id, prompt=args.prompt, request_id=rid, status=row["status"],
                answer=row["answer"], error_code=row["error_code"],
                capture_timestamp=payload.get("capture_timestamp"), inference_ms=payload.get("inference_ms"),
                received_at=metadata.get("received_at"),
            ).model_dump(mode="json")
        except TimeoutError:
            self.store.finish_query(rid, "timed_out", None, "QUERY_TIMEOUT")
            return VisualAnalysisResult(device_id=args.device_id, prompt=args.prompt, request_id=rid,
                                        status="timed_out", error_code="QUERY_TIMEOUT").model_dump(mode="json")
        except QueryError as exc:
            return VisualAnalysisResult(device_id=args.device_id, prompt=args.prompt,
                                        request_id=rid if self.store.get_query(rid) else None,
                                        status="failed", error_code=exc.code).model_dump(mode="json")
        finally:
            # Cancellation/overall Agent timeout terminates only the local request.
            # The protocol has no camera cancellation command; never retry it.
            self.store.finish_query(rid, "failed", None, "INTERNAL_ERROR")
            self.service.pending.pop(rid, None)
