"""E-33: 전 관리자 공통 이벤트 알람 확인 API."""
from __future__ import annotations

import re
from uuid import UUID
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import auth
from .db import Database


class EventKey(BaseModel):
    model_config = ConfigDict(extra='forbid')
    device_id: str = Field(strict=True, min_length=1, max_length=64)
    message_id: str = Field(strict=True, min_length=36, max_length=36)

    @field_validator('message_id')
    @classmethod
    def valid_message(cls, value: str) -> str:
        parsed = UUID(value)
        if parsed.version != 4 or str(parsed) != value.lower():
            raise ValueError('UUIDv4 메시지 ID가 필요합니다.')
        return value  # 원본에서 허용한 UUID 대소문자를 보존한다.

    @field_validator('device_id')
    @classmethod
    def valid_device(cls, value: str) -> str:
        if re.fullmatch(r'[A-Za-z0-9_-]{1,64}', value) is None:
            raise ValueError('올바른 장치 ID가 필요합니다.')
        return value


class Acknowledgement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    all: bool = Field(default=False, strict=True)
    events: list[EventKey] = Field(default_factory=list, max_length=1000)

    @model_validator(mode='after')
    def one_scope(self) -> Acknowledgement:
        if self.all == bool(self.events):
            raise ValueError('개별 이벤트 목록 또는 전체 확인 중 하나를 지정하세요.')
        return self


def build_event_alarm_router(get_db: Callable[[], Database]) -> APIRouter:
    router = APIRouter(prefix='/api/v1/event-alarms', dependencies=[Depends(auth.require_admin)])

    @router.get('')
    async def list_alarms() -> JSONResponse:
        return JSONResponse(get_db().list_event_alarms(), headers={'Cache-Control': 'no-store'})

    @router.post('/acknowledge')
    async def acknowledge(body: Acknowledgement) -> JSONResponse:
        try:
            result = get_db().acknowledge_event_alarms(
                [(key.device_id, str(key.message_id)) for key in body.events], all_events=body.all)
        except ValueError as exc:
            raise HTTPException(422, detail={'error_code': 'INVALID_PAYLOAD', 'message': str(exc)}) from None
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    return router
