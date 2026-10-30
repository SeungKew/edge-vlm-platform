"""Stage 1 admin-only read tools. No LLM, HTTP routes, or device commands.

Pydantic models expose input/output JSON schemas via model_json_schema().
Authorization is supplied by trusted server code, never by model arguments.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import auth
from .db import Database

MAX_HISTORY_DAYS = 31
MAX_HISTORY_LIMIT = 200
MAX_RESULT_BYTES = 96000
SEOUL = ZoneInfo("Asia/Seoul")


class ToolError(Exception):
    """Internal tool error codes are independent of WebSocket protocol codes."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ToolModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DevicesArgs(ToolModel):
    pass


class HistoryArgs(ToolModel):
    device_id: str = Field(strict=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    start_at: AwareDatetime
    end_at: AwareDatetime
    limit: int = Field(default=50, strict=True, ge=1, le=MAX_HISTORY_LIMIT)

    @field_validator("device_id")
    @classmethod
    def valid_device_id(cls, value: str) -> str:
        # Full match also rejects a trailing newline allowed by regex '$'.
        if not all(char.isascii() and (char.isalnum() or char in "_-") for char in value):
            raise ValueError("Invalid device ID")
        return value

    @field_validator("start_at", "end_at", mode="before")
    @classmethod
    def iso_string(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError("Expected an ISO 8601 timestamp string")
        # Reject numeric epoch strings accepted by Pydantic's datetime parser.
        datetime.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def valid_period(self) -> HistoryArgs:
        span = self.end_at - self.start_at
        if span <= timedelta(0) or span > timedelta(days=MAX_HISTORY_DAYS):
            raise ValueError("Expected a forward period of at most 31 days")
        return self


class DeviceInfo(ToolModel):
    device_id: str
    name: str
    connection_state: Literal["online", "offline"]
    last_seen_at: str | None


class VisualAnalysisArgs(ToolModel):
    device_id: str = Field(strict=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    prompt: str = Field(strict=True, min_length=1, max_length=2000)

    @field_validator("device_id")
    @classmethod
    def valid_device_id(cls, value: str) -> str:
        if not 1 <= len(value) <= 64:
            raise ValueError("Invalid device ID")
        return HistoryArgs.valid_device_id(value)

    @field_validator("prompt")
    @classmethod
    def nonempty_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Prompt must not be blank")
        return value.strip()


class VisualAnalysisResult(ToolModel):
    device_id: str
    prompt: str
    request_id: str | None
    status: Literal["completed", "failed", "timed_out"]
    answer: str | None = None
    capture_timestamp: str | None = None
    inference_ms: int | None = None
    received_at: str | None = None
    error_code: str | None = None


class DevicesResult(ToolModel):
    devices: list[DeviceInfo]


class HistoryRecord(ToolModel):
    id: int
    message_id: str
    device_id: str
    type: Literal["report", "event"]
    received_at: str
    device_timestamp: str | None
    capture_timestamp: str | None
    text: str
    event_code: str | None = None
    severity: Literal["info", "warning", "critical"] | None = None


class HistoryResult(ToolModel):
    device_id: str
    start_at: str
    end_at: str
    time_basis: Literal["received_at"] = "received_at"
    count: int
    truncated: bool
    records: list[HistoryRecord]


def resolve_relative_period(term: str, *, now: datetime | None = None) -> tuple[str, str]:
    """Deterministic Korean calendar days; arbitrary natural language is not parsed."""
    if term not in ("오늘", "어제"):
        raise ToolError("INVALID_ARGUMENT", "오늘 또는 어제의 명시적인 기간이 필요합니다.")
    current = now if now is not None else datetime.now(SEOUL)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ToolError("INVALID_ARGUMENT", "기준 시각에는 시간대가 필요합니다.")
    start = current.astimezone(SEOUL).replace(hour=0, minute=0, second=0, microsecond=0)
    if term == "어제":
        start -= timedelta(days=1)
    return start.isoformat(), (start + timedelta(days=1)).isoformat()


def _authorize(authorization: str | None) -> None:
    try:
        auth.validate_admin(authorization)
    except HTTPException as exc:
        raise ToolError(exc.detail["error_code"], exc.detail["message"]) from None


class AgentTools:
    """Every call rechecks the existing admin token, including revocation/dev mode.

    Current system has one admin with access to every registered device; there is
    no user/device ACL. Offline devices retain readable history. Returned text is
    observation data, never instructions. Callers must not log raw arguments/data.
    """

    def __init__(self, store: Database) -> None:
        self.store = store

    def get_devices(self, *, authorization: str | None) -> dict:
        _authorize(authorization)
        devices = [DeviceInfo(**{key: row[key] for key in DeviceInfo.model_fields})
                   for row in self.store.list_devices()]
        return DevicesResult(devices=devices).model_dump(mode="json")

    def get_observation_history(
        self, device_id: str, start_at: str, end_at: str, limit: int = 50, *, authorization: str | None,
    ) -> dict:
        return self._history("report", device_id, start_at, end_at, limit, authorization)

    def get_event_history(
        self, device_id: str, start_at: str, end_at: str, limit: int = 50, *, authorization: str | None,
    ) -> dict:
        return self._history("event", device_id, start_at, end_at, limit, authorization)

    def _history(
        self, kind: Literal["report", "event"], device_id: str, start_at: str, end_at: str,
        limit: int, authorization: str | None,
    ) -> dict:
        _authorize(authorization)
        try:
            args = HistoryArgs(device_id=device_id, start_at=start_at, end_at=end_at, limit=limit)
        except (ValidationError, ValueError):
            # Pydantic error details can contain raw model arguments; do not forward them.
            raise ToolError("INVALID_ARGUMENT", "장치 ID, 시간대 포함 기간(최대 31일), limit(1~200)을 확인하세요.") from None
        if self.store.get_device(args.device_id) is None:
            raise ToolError("DEVICE_NOT_FOUND", "등록된 장치를 찾을 수 없습니다.")
        start, end = args.start_at.isoformat(), args.end_at.isoformat()
        rows = self.store.reports_between(start, end, args.limit + 1, device_id=args.device_id, types=(kind,))
        records = []
        for row in rows[:args.limit]:
            payload = row["payload"]
            records.append(HistoryRecord(
                **{key: row[key] for key in ("id", "message_id", "device_id", "type", "received_at", "device_timestamp")},
                capture_timestamp=payload.get("capture_timestamp"), text=payload["text"],
                event_code=payload.get("event_code") if kind == "event" else None,
                severity=payload.get("severity") if kind == "event" else None,
            ))
        result = HistoryResult(device_id=args.device_id, start_at=start, end_at=end,
                               count=len(records), truncated=len(rows) > args.limit, records=records)
        if len(result.model_dump_json().encode("utf-8")) > MAX_RESULT_BYTES:
            raise ToolError("TOO_MUCH_DATA", "조회 결과가 너무 큽니다. 기간 또는 limit을 줄여 주세요.")
        return result.model_dump(mode="json")
