"""J1 persistent management only: no evaluation, scheduler, LLM or WS calls."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Literal, NoReturn
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from . import auth, config
from .db import Database, _lock
from .monitor_sms import SmsAction, public_action, validate_sender
from .connections import ConnectionManager
from .agent_tools import ToolError
from .agent_language import recipient_numbers

Status = Literal["active", "paused", "expired", "cancelled"]
SEOUL = ZoneInfo("Asia/Seoul")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def next_check(start: str, interval: int, now: datetime) -> str:
    begins = datetime.fromisoformat(start)
    return (begins if begins > now else now + timedelta(seconds=interval)).isoformat()


def fail(status: int, message: str) -> NoReturn:
    raise HTTPException(status_code=status, detail={"error_code": "INVALID_PAYLOAD", "message": message})


def _monitor_defaults_schema(schema: dict) -> None:
    schema["properties"]["confirmations"]["default"] = config.MONITOR_DEFAULT_CONFIRMATIONS
    schema["properties"]["cooldown_seconds"]["default"] = config.MONITOR_DEFAULT_COOLDOWN_SEC


class MonitorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_monitor_defaults_schema)

    device_id: str = Field(strict=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    condition_text: str = Field(strict=True, min_length=1, max_length=2000)
    query_prompt: str | None = Field(default=None, strict=True, min_length=1, max_length=2000,
        description="주기 촬영 시 단말 VLM에 물어볼 관찰 질문. 무엇이 보이는지 설명하도록 작성하며 알림 조건과 구분합니다. SMS 번호/본문은 제외합니다.")
    mode: Literal["event_driven", "periodic_query"]
    interval_seconds: int | None = Field(default=None, strict=True, ge=1)
    starts_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    duration_seconds: int | None = Field(default=None, strict=True, ge=1)
    duration_text: str | None = Field(default=None, strict=True, min_length=1, max_length=64)
    confirmations: int = Field(default_factory=lambda: config.MONITOR_DEFAULT_CONFIRMATIONS, strict=True, ge=1, le=100)
    cooldown_seconds: int = Field(default_factory=lambda: config.MONITOR_DEFAULT_COOLDOWN_SEC, strict=True, ge=0, le=86400)
    trigger_policy: Literal["false_to_true"] = "false_to_true"
    sms_action: SmsAction | None = None

    @field_validator("device_id")
    @classmethod
    def valid_device(cls, value: str) -> str:
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is None:
            raise ValueError("Invalid device_id")
        return value

    @field_validator("condition_text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("condition_text must not be blank")
        return value.strip()

    @field_validator("query_prompt")
    @classmethod
    def nonblank_query_prompt(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("관찰 질문은 공백일 수 없습니다.")
        return value.strip() if value is not None else None

    @field_validator("starts_at", "expires_at", mode="before")
    @classmethod
    def iso_timestamp(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Expected timezone-aware ISO timestamp string")
        datetime.fromisoformat(value)
        return value

    @field_validator("starts_at", "expires_at")
    @classmethod
    def as_utc(cls, value: datetime | None) -> datetime | None:
        try:
            return value.astimezone(timezone.utc) if value is not None else None
        except (OverflowError, ValueError) as exc:
            raise ValueError("Timestamp outside supported UTC range") from exc

    @model_validator(mode="after")
    def consistent_fields(self) -> MonitorCreate:
        if self.query_prompt is not None:
            if self.mode != 'periodic_query':
                raise ValueError('관찰 질문은 주기 재관찰에만 지정할 수 있습니다.')
            if self.sms_action and (self.sms_action.to in recipient_numbers(self.query_prompt)
                                    or self.sms_action.text in self.query_prompt):
                raise ValueError('관찰 질문에 SMS 수신번호나 문자 본문을 포함할 수 없습니다.')
        periods = sum(value is not None for value in (self.expires_at, self.duration_seconds, self.duration_text))
        if periods == 0:
            object.__setattr__(self, 'duration_seconds', config.MONITOR_DEFAULT_DURATION_SEC)
            self.model_fields_set.discard('duration_seconds')
        elif periods != 1:
            raise ValueError("Specify exactly one of expires_at, duration_seconds, duration_text")
        if (self.mode == "periodic_query") != (self.interval_seconds is not None):
            raise ValueError("interval_seconds is required only for periodic_query")
        return self


def relative_seconds(text: str) -> int:
    """Deliberately small grammar; ambiguous/freeform dates require clarification."""
    match = re.fullmatch(r"(?:앞으로\s*)?([1-9][0-9]{0,5})\s*(초|분|시간)(?:\s*동안)?", text.strip())
    if match is None:
        fail(422, "duration_text: '앞으로 3시간 동안', '30분', '60초'처럼 명확한 기간이 필요합니다.")
    assert match is not None
    return int(match[1]) * {"초": 1, "분": 60, "시간": 3600}[match[2]]


def public(row: dict) -> dict:
    internal = {"sms_action_json", "idempotency_key", "request_hash", "consecutive_matches", "condition_latched",
                "last_triggered_at", "last_observed_at", "evaluation_generation", "deleted_at"}
    return {**{key: value for key, value in row.items() if key not in internal},
            "sms_action": public_action(row.get("sms_action_json"))}


class MonitorService:
    """Shared DB transaction/lock with existing persistence; owner-scoped operations."""

    def __init__(self, store: Database) -> None:
        self.store = store

    def owner(self, authorization: str | None) -> str:
        auth.validate_admin(authorization)
        return f"admin:{config.ADMIN_USERNAME}" if config.REQUIRE_ADMIN_AUTH else "local-dev"

    def _expire(self, now: str) -> None:
        # Caller holds the shared lock and SQLite transaction. UTC normalized on write.
        self.store.conn.execute(
            "UPDATE monitor_jobs SET status='expired', updated_at=?, next_run_at=NULL"
            " WHERE status IN ('active','paused') AND expires_at<=?", (now, now))

    def expire(self) -> None:
        with _lock, self.store.conn:
            self._expire(utcnow().isoformat())

    async def validate_sms_registration(self, request: MonitorCreate, key: str,
                                        authorization: str | None, manager: ConnectionManager | None) -> None:
        owner = self.owner(authorization)
        with _lock:
            existing = self.store.conn.execute(
                "SELECT 1 FROM monitor_jobs WHERE owner_id=? AND idempotency_key=?", (owner, key)).fetchone()
        # create() still checks the full hash and tombstone; an existing key never
        # creates a new action, even if its sender disconnected after registration.
        if existing is None:
            await validate_sender(self.store, manager, request.sms_action)

    def create(self, request: MonitorCreate, key: str, authorization: str | None) -> tuple[dict, bool]:
        owner = self.owner(authorization)
        if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key) is None:
            fail(422, "Idempotency-Key must be 1..128 ASCII letters, digits, '_' or '-'")
        values = request.model_dump(mode="json")
        if request.sms_action is None:
            values.pop("sms_action")
        if request.query_prompt is None:
            # 기존 Job의 등록 해시와 null/미지정 재시도 호환을 유지한다.
            values.pop("query_prompt")
        canonical = json.dumps(values, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        now_dt = utcnow()
        now = now_dt.isoformat()
        # One atomic transaction for duplicate detection, validation and insertion.
        with _lock, self.store.conn:
            self._expire(now)
            existing = self.store.conn.execute(
                "SELECT * FROM monitor_jobs WHERE owner_id=? AND idempotency_key=?", (owner, key)).fetchone()
            if existing is not None:
                if existing['deleted_at'] is not None:
                    fail(409, "삭제된 감시의 등록 키입니다. 새 요청으로 등록해 주세요.")
                # A restart can change defaults; omitted fields on a retry retain the saved snapshot.
                retry_values = dict(values)
                for field in ("confirmations", "cooldown_seconds"):
                    if field not in request.model_fields_set:
                        retry_values[field] = existing[field]
                if (request.expires_at is None and request.duration_text is None
                        and 'duration_seconds' not in request.model_fields_set):
                    retry_values['duration_seconds'] = int((datetime.fromisoformat(existing['expires_at'])
                                                           - datetime.fromisoformat(existing['starts_at'])).total_seconds())
                retry_digest = hashlib.sha256(json.dumps(retry_values, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
                if existing["request_hash"] != retry_digest:
                    fail(409, "Idempotency-Key already used for another request")
                return public(dict(existing)), False
            if self.store.conn.execute("SELECT 1 FROM devices WHERE device_id=?", (request.device_id,)).fetchone() is None:
                fail(404, "Unknown registered device_id")
            if request.sms_action is not None and self.store.conn.execute("SELECT 1 FROM devices WHERE device_id=?", (request.sms_action.device_id,)).fetchone() is None:
                fail(404, "등록된 SMS 발송 장치가 필요합니다.")
            start = request.starts_at or now_dt
            if start < now_dt:
                fail(422, "starts_at must not be in the past")
            if request.mode == "periodic_query" and (
                request.interval_seconds is None or not
                config.MONITOR_MIN_INTERVAL_SEC <= request.interval_seconds <= config.MONITOR_MAX_INTERVAL_SEC
            ):
                fail(422, "interval_seconds outside server policy")
            seconds = request.duration_seconds
            if request.duration_text is not None:
                seconds = relative_seconds(request.duration_text)
            # Relative time is interpreted in Seoul, then persisted as UTC.
            try:
                if request.expires_at is not None:
                    end = request.expires_at
                else:
                    assert seconds is not None
                    end = (start.astimezone(SEOUL) + timedelta(seconds=seconds)).astimezone(timezone.utc)
            except (OverflowError, ValueError):
                fail(422, "Duration outside supported range")
            if not start < end or (end - now_dt).total_seconds() > config.MONITOR_MAX_DURATION_SEC:
                fail(422, "Expiry must follow start and be within the server's maximum horizon")
            row = {
                "job_id": str(uuid4()), "owner_id": owner, "device_id": request.device_id,
                "condition_text": request.condition_text, "mode": request.mode,
                "query_prompt": request.query_prompt,
                "sms_action_json": request.sms_action.model_dump_json() if request.sms_action else None,
                "interval_seconds": request.interval_seconds, "starts_at": start.isoformat(),
                "expires_at": end.isoformat(), "status": "active", "confirmations": request.confirmations,
                "cooldown_seconds": request.cooldown_seconds, "trigger_policy": request.trigger_policy,
                "last_condition_state": "unknown", "last_evaluated_at": None,
                "created_at": now, "updated_at": now, "idempotency_key": key, "request_hash": digest,
                "next_run_at": next_check(start.isoformat(), request.interval_seconds, now_dt)
                if request.mode == "periodic_query" else None,
            }
            columns = ",".join(row)
            self.store.conn.execute(f"INSERT INTO monitor_jobs ({columns}) VALUES ({','.join('?' for _ in row)})", tuple(row.values()))
            return public(row), True

    def get(self, job_id: str, authorization: str | None) -> dict:
        owner = self.owner(authorization)
        self.expire()
        with _lock:
            row = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=? AND owner_id=? AND deleted_at IS NULL", (job_id, owner)).fetchone()
        if row is None:
            fail(404, "Unknown monitor Job")
        return public(dict(row))

    def list(self, authorization: str | None, *, device_id: str | None = None,
             status: Status | None = None, limit: int = 50, offset: int = 0) -> list[dict]:
        owner = self.owner(authorization)
        if not 1 <= limit <= 200 or offset < 0:
            fail(422, "Invalid pagination")
        if status is not None and status not in ("active", "paused", "expired", "cancelled"):
            fail(422, "Invalid status")
        if device_id is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", device_id) is None:
            fail(422, "Invalid device_id")
        self.expire()
        clauses, args = ["owner_id=?", "deleted_at IS NULL"], [owner]
        for column, value in (("device_id", device_id), ("status", status)):
            if value is not None:
                clauses.append(f"{column}=?")
                args.append(value)
        with _lock:
            rows = self.store.conn.execute(
                "SELECT * FROM monitor_jobs WHERE " + " AND ".join(clauses)
                + " ORDER BY created_at DESC, job_id LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
        return [public(dict(row)) for row in rows]

    def transition(self, job_id: str, target: Status, authorization: str | None) -> dict:
        owner = self.owner(authorization)
        if target not in ("active", "paused", "cancelled"):
            fail(422, "Invalid transition")
        # Expiry must commit even when the requested transition is rejected.
        self.expire()
        with _lock, self.store.conn:
            now = utcnow().isoformat()
            row = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=? AND owner_id=? AND deleted_at IS NULL", (job_id, owner)).fetchone()
            if row is None:
                fail(404, "Unknown monitor Job")
            if row["status"] in ("expired", "cancelled"):
                if row["status"] == target:
                    return public(dict(row))
                fail(409, "Terminal Job cannot change state")
            if row["expires_at"] <= now:
                fail(409, "Job period has ended")
            if row["status"] != target:
                due = next_check(row["starts_at"], row["interval_seconds"], datetime.fromisoformat(now)) \
                    if target == "active" and row["mode"] == "periodic_query" else None
                self.store.conn.execute(
                    "UPDATE monitor_jobs SET status=?, updated_at=?, next_run_at=?, consecutive_matches=0,"
                    " evaluation_generation=evaluation_generation+1 WHERE job_id=? AND owner_id=?",
                    (target, now, due, job_id, owner))
            updated = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=? AND owner_id=?", (job_id, owner)).fetchone()
            return public(dict(updated))

    def prepare_delete(self, authorization: str | None, *, scope: str, device_id: str | None = None) -> dict:
        """Freeze a bounded owner-scoped list; no model-provided selectors or implicit pages."""
        owner = self.owner(authorization)
        if scope not in ('all', 'expired'):
            fail(422, '삭제 범위를 전체 또는 만료된 감시로 지정해 주세요.')
        self.expire()
        clauses, params = ['owner_id=?', 'deleted_at IS NULL'], [owner]
        if device_id is not None:
            clauses.append('device_id=?')
            params.append(device_id)
        if scope == 'expired':
            clauses.append("status='expired'")
        with _lock:
            rows = [dict(row) for row in self.store.conn.execute(
                'SELECT * FROM monitor_jobs WHERE ' + ' AND '.join(clauses)
                + ' ORDER BY created_at DESC,job_id LIMIT 1001', params)]
        if len(rows) > 1000:
            fail(422, '한 번에 1000건까지 삭제할 수 있습니다. 장치나 상태로 범위를 좁혀 주세요.')
        return {'scope': scope, 'device_id': device_id, 'job_ids': tuple(row['job_id'] for row in rows),
                'count': len(rows), 'stopped_count': sum(row['status'] in ('active', 'paused') for row in rows),
                'expires_at': (utcnow() + timedelta(seconds=120)).isoformat(),
                'samples': [{key: row[key] for key in ('device_id', 'condition_text', 'status')} for row in rows[:3]]}

    def delete_many(self, job_ids: tuple[str, ...], authorization: str | None, *,
                    scope: str, device_id: str | None = None) -> dict:
        """Atomically stop and hide exactly the confirmed IDs; preserve associated evidence."""
        owner = self.owner(authorization)
        if (scope not in ('all', 'expired') or not 1 <= len(job_ids) <= 1000
                or len(set(job_ids)) != len(job_ids)):
            fail(422, '확인된 삭제 대상을 다시 지정해 주세요.')
        self.expire()
        with _lock, self.store.conn:
            rows = []
            for start in range(0, len(job_ids), 200):
                batch = job_ids[start:start + 200]
                rows.extend(self.store.conn.execute(
                    f"SELECT * FROM monitor_jobs WHERE owner_id=? AND job_id IN ({','.join('?' for _ in batch)})",
                    (owner, *batch)).fetchall())
            if len(rows) != len(job_ids):
                fail(404, '확인한 감시를 찾을 수 없습니다. 삭제 목록을 다시 확인해 주세요.')
            if any((scope == 'expired' and row['status'] != 'expired')
                   or (device_id is not None and row['device_id'] != device_id) for row in rows):
                fail(409, '확인한 삭제 범위와 감시 상태가 다릅니다. 목록을 다시 확인해 주세요.')
            selected = [row for row in rows if row['deleted_at'] is None]
            stamp = utcnow().isoformat()
            for row in selected:
                self.store.conn.execute(
                    "UPDATE monitor_jobs SET deleted_at=?,updated_at=?,next_run_at=NULL,consecutive_matches=0,"
                    "evaluation_generation=evaluation_generation+1,"
                    "status=CASE WHEN status IN ('active','paused') THEN 'cancelled' ELSE status END WHERE job_id=?",
                    (stamp, stamp, row['job_id']))
        return {'operation': 'deleted', 'scope': scope, 'count': len(selected),
                'stopped_count': sum(row['status'] in ('active', 'paused') for row in selected)}


def build_router(get_db: Callable[[], Database], manager: ConnectionManager | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/monitor-jobs", tags=["monitor-jobs"],
                       dependencies=[Depends(auth.require_admin)])

    @router.post("", response_model=None)
    async def create_job(body: MonitorCreate, authorization: str | None = Header(default=None),
                         idempotency_key: str = Header(alias="Idempotency-Key")) -> JSONResponse:
        service = MonitorService(get_db())
        try:
            await service.validate_sms_registration(body, idempotency_key, authorization, manager)
        except ToolError as exc:
            raise HTTPException(status_code=409, detail={"error_code": exc.code, "message": exc.message}) from exc
        row, created = service.create(body, idempotency_key, authorization)
        return JSONResponse(row, status_code=201 if created else 200)

    @router.get("")
    async def list_jobs(authorization: str | None = Header(default=None), device_id: str | None = None,
                        status: Status | None = None, limit: int = Query(default=50, ge=1, le=200),
                        offset: int = Query(default=0, ge=0)) -> dict:
        return {"jobs": MonitorService(get_db()).list(authorization, device_id=device_id, status=status, limit=limit, offset=offset)}

    @router.get("/{job_id}")
    async def get_job(job_id: UUID, authorization: str | None = Header(default=None)) -> dict:
        return MonitorService(get_db()).get(str(job_id), authorization)

    @router.post("/{job_id}/pause")
    async def pause_job(job_id: UUID, authorization: str | None = Header(default=None)) -> dict:
        return MonitorService(get_db()).transition(str(job_id), "paused", authorization)

    @router.post("/{job_id}/resume")
    async def resume_job(job_id: UUID, authorization: str | None = Header(default=None)) -> dict:
        return MonitorService(get_db()).transition(str(job_id), "active", authorization)

    @router.post("/{job_id}/cancel")
    async def cancel_job(job_id: UUID, authorization: str | None = Header(default=None)) -> dict:
        return MonitorService(get_db()).transition(str(job_id), "cancelled", authorization)

    return router
