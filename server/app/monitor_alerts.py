"""J5 owner-scoped alert history, durable read marks and admin refresh SSE."""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from . import auth, monitor_jobs
from .db import Database, _lock
from .monitor_jobs import MonitorService, fail

STREAM_INTERVAL_SEC = 1.0
ALERT_DELETE_LIMIT = 1000
ALERT_SELECT = (
    "SELECT a.*,j.device_id,j.condition_text,j.mode,d.name AS device_name,d.connection_state,"
    "r.observation_id,r.observed_at,r.evaluated_at,r.evidence,r.reason,"
    "x.status AS sms_status,x.error_code AS sms_error_code,x.request_id AS sms_request_id"
    " FROM monitor_alerts a JOIN monitor_jobs j ON j.job_id=a.job_id"
    " JOIN monitor_runs r ON r.run_id=a.run_id LEFT JOIN devices d ON d.device_id=j.device_id"
    " LEFT JOIN monitor_sms_actions x ON x.alert_id=a.alert_id"
)


class MonitorAlerts:
    def __init__(self, store: Database) -> None:
        self.store = store
        self.jobs = MonitorService(store)

    def list(self, authorization: str | None, *, unread_only: bool = False,
             limit: int = 50, before_id: str | None = None) -> dict:
        owner = self.jobs.owner(authorization)
        if not 1 <= limit <= 200:
            fail(422, "limit must be 1..200")
        with _lock:
            args: list = [owner]
            clauses = ["j.owner_id=?", "a.deleted_at IS NULL"]
            if unread_only:
                clauses.append("a.read_at IS NULL")
            if before_id is not None:
                anchor = self.store.conn.execute(
                    "SELECT a.created_at,a.alert_id FROM monitor_alerts a JOIN monitor_jobs j ON j.job_id=a.job_id"
                    " WHERE a.alert_id=? AND j.owner_id=?", (before_id, owner)).fetchone()
                if anchor is None:
                    fail(404, "Unknown alert cursor")
                clauses.append("(a.created_at,a.alert_id)<(?,?)")
                args.extend((anchor["created_at"], anchor["alert_id"]))
            rows = self.store.conn.execute(ALERT_SELECT + " WHERE " + " AND ".join(clauses)
                + " ORDER BY a.created_at DESC,a.alert_id DESC LIMIT ?", (*args, limit + 1)).fetchall()
            unread = self.store.conn.execute(
                "SELECT count(*) FROM monitor_alerts a JOIN monitor_jobs j ON j.job_id=a.job_id"
                " WHERE j.owner_id=? AND a.read_at IS NULL AND a.deleted_at IS NULL", (owner,)).fetchone()[0]
        page = [dict(row) for row in rows[:limit]]
        return {"alerts": page, "unread_count": unread, "has_more": len(rows) > limit,
                "next_before_id": page[-1]["alert_id"] if len(rows) > limit else None}

    def read(self, alert_id: str, authorization: str | None) -> dict:
        owner = self.jobs.owner(authorization)
        with _lock, self.store.conn:
            result = self.store.conn.execute(
                "UPDATE monitor_alerts SET read_at=COALESCE(read_at,?) WHERE alert_id=? AND deleted_at IS NULL"
                " AND job_id IN (SELECT job_id FROM monitor_jobs WHERE owner_id=?)",
                (monitor_jobs.utcnow().isoformat(), alert_id, owner))
            if result.rowcount != 1:
                fail(404, "Unknown monitor alert")
            row = self.store.conn.execute(ALERT_SELECT + " WHERE a.alert_id=? AND j.owner_id=?", (alert_id, owner)).fetchone()
            return dict(row)

    def prepare_delete(self, authorization: str | None) -> dict:
        owner = self.jobs.owner(authorization)
        with _lock:
            rows = self.store.conn.execute(
                "SELECT a.alert_id,a.read_at FROM monitor_alerts a JOIN monitor_jobs j ON j.job_id=a.job_id"
                " WHERE j.owner_id=? AND a.deleted_at IS NULL ORDER BY a.created_at,a.alert_id LIMIT ?",
                (owner, ALERT_DELETE_LIMIT + 1)).fetchall()
        if len(rows) > ALERT_DELETE_LIMIT:
            fail(422, '삭제할 알림이1000건을 초과합니다. 알림 삭제 범위를 줄여 주세요.')
        unread = sum(row['read_at'] is None for row in rows)
        return {'alert_ids': [row['alert_id'] for row in rows], 'count': len(rows),
                'read_count': len(rows) - unread, 'unread_count': unread, 'owner': owner,
                'expires_at': (monitor_jobs.utcnow() + timedelta(seconds=120)).isoformat()}

    def delete_many(self, alert_ids: list[str], authorization: str | None) -> dict:
        owner = self.jobs.owner(authorization)
        if not 1 <= len(alert_ids) <= ALERT_DELETE_LIMIT or len(set(alert_ids)) != len(alert_ids):
            fail(422, '삭제할 알림 스냅샷을 확인해 주세요.')
        count = 0
        with _lock, self.store.conn:
            for offset in range(0, len(alert_ids), 400):
                chunk = alert_ids[offset:offset + 400]
                placeholders = ','.join('?' for _ in chunk)
                result = self.store.conn.execute(
                    "UPDATE monitor_alerts SET deleted_at=? WHERE deleted_at IS NULL"
                    f" AND alert_id IN ({placeholders}) AND job_id IN (SELECT job_id FROM monitor_jobs WHERE owner_id=?)",
                    (monitor_jobs.utcnow().isoformat(), *chunk, owner))
                count += result.rowcount
        return {'operation': 'deleted', 'count': count}

    def _revision(self, owner: str) -> tuple:
        with _lock:
            row = self.store.conn.execute(
                "SELECT count(*),COALESCE(sum(a.read_at IS NULL),0),max(a.created_at),max(a.read_at)"
                " FROM monitor_alerts a JOIN monitor_jobs j ON j.job_id=a.job_id WHERE j.owner_id=? AND a.deleted_at IS NULL", (owner,)).fetchone()
            actions = self.store.conn.execute(
                "SELECT group_concat(x.alert_id || ':' || x.status || ':' || COALESCE(x.error_code,''))"
                " FROM monitor_sms_actions x JOIN monitor_jobs j ON j.job_id=x.job_id WHERE j.owner_id=?", (owner,)).fetchone()[0]
        return (*tuple(row), actions)

    async def events(self, authorization: str | None, request: Request) -> AsyncIterator[str]:
        owner = self.jobs.owner(authorization)
        previous = None
        silent = 0
        while not await request.is_disconnected():
            try:
                if self.jobs.owner(authorization) != owner:
                    raise HTTPException(status_code=403, detail={"error_code": "FORBIDDEN"})
            except HTTPException as exc:
                yield "data: " + json.dumps({"type": "error", "code": exc.detail["error_code"]}) + "\n\n"
                return
            revision = self._revision(owner)
            if revision != previous:
                yield 'data: {"type": "monitor_refresh"}\n\n'
                previous, silent = revision, 0
            else:
                silent += 1
                if silent >= 10:
                    yield ": keepalive\n\n"
                    silent = 0
            await asyncio.sleep(STREAM_INTERVAL_SEC)


def build_alert_router(get_db: Callable[[], Database]) -> APIRouter:
    router = APIRouter(prefix="/api/v1/monitor-alerts", tags=["monitor-alerts"],
                       dependencies=[Depends(auth.require_admin)])

    @router.get("")
    async def list_alerts(authorization: str | None = Header(default=None), unread_only: bool = False,
                          limit: int = Query(default=50, ge=1, le=200), before_id: UUID | None = None) -> dict:
        return MonitorAlerts(get_db()).list(authorization, unread_only=unread_only, limit=limit,
                                            before_id=str(before_id) if before_id is not None else None)

    @router.get("/stream")
    async def alert_stream(request: Request, authorization: str | None = Header(default=None)) -> StreamingResponse:
        service = MonitorAlerts(get_db())
        service.jobs.owner(authorization)
        return StreamingResponse(service.events(authorization, request), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @router.post("/{alert_id}/read")
    async def read_alert(alert_id: UUID, authorization: str | None = Header(default=None)) -> dict:
        return MonitorAlerts(get_db()).read(str(alert_id), authorization)

    return router
