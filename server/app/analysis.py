"""E-05: bounded text-only history analysis through the local OpenAI-compatible API."""
from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from openai import (
    APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI,
    AuthenticationError, PermissionDeniedError, RateLimitError,
)
from pydantic import BaseModel, Field, field_validator

from . import config
from .db import Database
from .calendar_period import explicit_calendar_day

MAX_REPORTS = 1000
log = logging.getLogger("edge-vlm.analysis")


class AnalysisRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    timezone: str = Field(default="Asia/Seoul", max_length=100)

    @field_validator("prompt")
    @classmethod
    def nonempty_prompt(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("기간을 포함한 질문을 입력하세요.")
        return value.strip()

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("올바른 시간대가 필요합니다.") from None
        return value


class AnalysisError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def validate_configuration() -> None:
    if config.LOCAL_LLM_CONFIG_ERROR:
        raise AnalysisError("LLM_NOT_CONFIGURED", "LLM 설정 JSON 파일의 경로와 내용을 확인하세요.")
    try:
        parsed = urlsplit(config.LOCAL_LLM_BASE_URL)
    except ValueError:
        raise AnalysisError("LLM_NOT_CONFIGURED", "서버의 로컬 LLM 주소와 API 키 설정을 확인하세요.") from None
    host = (parsed.hostname or "").lower().rstrip(".")
    if (not config.LOCAL_LLM_API_KEY or not config.LOCAL_LLM_MODEL or parsed.scheme not in ("http", "https")
            or not host or parsed.username or parsed.password or parsed.query or parsed.fragment
            or host == "openai.com" or host.endswith(".openai.com")):
        raise AnalysisError("LLM_NOT_CONFIGURED", "서버의 로컬 LLM 주소와 API 키 설정을 확인하세요.")


def new_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=config.LOCAL_LLM_API_KEY,
        base_url=config.LOCAL_LLM_BASE_URL,
        max_retries=0,
        timeout=httpx.Timeout(config.LOCAL_LLM_TIMEOUT_SEC, connect=10),
        http_client=httpx.AsyncClient(trust_env=False, follow_redirects=False),
    )


async def model_available(client: AsyncOpenAI) -> bool:
    # Pagination parsing in the SDK raises AttributeError on HTML or a bare list.
    # Keep SDK auth/status/timeout handling, but validate the JSON before using it.
    response = await client.models.with_raw_response.list()
    try:
        body = response.http_response.json()
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise ValueError("invalid model list")
        models = body["data"]
        if any(not isinstance(model, dict) or not isinstance(model.get("id"), str)
               or not model["id"].strip() for model in models):
            raise ValueError("invalid model id")
    except ValueError:
        raise AnalysisError(
            "LLM_BAD_RESPONSE",
            "로컬 LLM의 /v1/models 응답 형식이 올바르지 않습니다. "
            "LLM 설정의 base_url과 서버의 OpenAI 호환 API 응답(data 목록·id)을 확인하세요.",
        ) from None
    return any(model["id"] == config.LOCAL_LLM_MODEL for model in models)


def local_now(tz: ZoneInfo) -> datetime:
    return datetime.now(tz)


def sse(type_: str, **data: object) -> str:
    return "data: " + json.dumps({"type": type_, **data}, ensure_ascii=False) + "\n\n"


async def resolve_period(client: AsyncOpenAI, prompt: str, tzname: str, *, now: datetime | None = None) -> tuple[str, str]:
    zone = ZoneInfo(tzname)
    now = now.astimezone(zone) if now is not None else local_now(zone)
    day_period = explicit_calendar_day(prompt, now)
    if day_period is not None:
        return day_period
    json_options = {"response_format": {"type": "json_object"}} if config.LOCAL_LLM_JSON_MODE else {}
    response = await client.chat.completions.create(
        model=config.LOCAL_LLM_MODEL, temperature=0, max_tokens=config.LOCAL_LLM_PERIOD_MAX_TOKENS,
        extra_body=config.LOCAL_LLM_EXTRA_BODY,
        **json_options,
        messages=[{
            "role": "system",
            "content": (
                config.prompt_text("period_parser", now=now.isoformat(), timezone=tzname)
            ),
        }, {"role": "user", "content": prompt}],
    )
    try:
        if not response.choices or response.choices[0].finish_reason != "stop":
            raise ValueError("incomplete period")
        period = json.loads(response.choices[0].message.content or "null")
        start = datetime.fromisoformat(period["start"])
        end = datetime.fromisoformat(period["end"])
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            raise ValueError("invalid interval")
        return start.astimezone(zone).isoformat(), end.astimezone(zone).isoformat()
    except (ValueError, TypeError, KeyError, OverflowError):
        raise AnalysisError("INVALID_PERIOD", "조회 기간을 확인할 수 없습니다. 날짜와 시작·종료 시각을 구체적으로 입력하세요.") from None


def context_records(rows: list[dict]) -> list[dict]:
    records = []
    for row in rows:
        payload = row["payload"]
        records.append({
            "id": row["id"], "device_id": row["device_id"], "type": row["type"],
            "received_at": row["received_at"], "device_timestamp": row["device_timestamp"],
            **{key: payload[key] for key in ("text", "event_code", "severity", "capture_timestamp") if key in payload},
        })
    return records


class AnalysisService:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()

    async def events(self, store: Database, request: AnalysisRequest) -> AsyncIterator[str]:
        # 슬롯 대기 중 날짜가 바뀌어도 요청 시작 시점의 오늘/어제를 사용한다.
        now = local_now(ZoneInfo(request.timezone))
        yield sse("status", text="분석 요청을 준비하고 있습니다…")
        try:
            async with asyncio.timeout(config.LOCAL_LLM_TIMEOUT_SEC):
                if self.lock.locked():
                    yield sse("status", text="다른 분석이 완료되기를 기다리고 있습니다…")
                async with self.lock:
                    async with new_client() as client:
                        yield sse("status", text="로컬 LLM 연결과 조회 기간을 확인하고 있습니다…")
                        if not await model_available(client):
                            raise AnalysisError("LLM_MODEL_MISSING", "로컬 서버에서 설정한 모델을 찾을 수 없습니다. LLM 설정 JSON의 model을 확인하세요.")
                        start, end = await resolve_period(client, request.prompt, request.timezone, now=now)
                        rows = store.reports_between(start, end, MAX_REPORTS + 1)
                        records = context_records(rows)
                        content = json.dumps({"question": request.prompt, "timezone": request.timezone,
                            "start": start, "end": end, "records": records}, ensure_ascii=False)
                        if len(rows) > MAX_REPORTS or len(content.encode("utf-8")) > config.LOCAL_LLM_MAX_CONTEXT_BYTES:
                            raise AnalysisError("TOO_MUCH_DATA", "해당 기간의 기록이 너무 많습니다. 조회 기간을 좁혀 다시 질문하세요.")
                        yield sse("meta", start=start, end=end, timezone=request.timezone, count=len(rows))
                        if not rows:
                            yield sse("delta", text="해당 기간에 수신한 보고·이벤트가 없습니다. 다른 기간을 입력해 주세요.")
                            yield sse("done")
                            return
                        yield sse("status", text="보고·이벤트의 변화를 분석하고 있습니다…")
                        stream = await client.chat.completions.create(
                            model=config.LOCAL_LLM_MODEL, stream=True,
                            max_tokens=config.LOCAL_LLM_MAX_TOKENS, temperature=0.2,
                            extra_body=config.LOCAL_LLM_EXTRA_BODY,
                            messages=[{"role": "system", "content": (
                                config.prompt_text("history_analysis")
                            )}, {"role": "user", "content": content}],
                        )
                        finish = None
                        has_text = False
                        try:
                            async for chunk in stream:
                                for choice in chunk.choices:
                                    if choice.delta.content:
                                        has_text = True
                                        yield sse("delta", text=choice.delta.content)
                                    if choice.finish_reason:
                                        finish = choice.finish_reason
                        finally:
                            await stream.close()
                        if finish != "stop":
                            raise AnalysisError("LLM_INCOMPLETE", "답변이 끝까지 생성되지 않았습니다. 기간을 좁히거나 다시 요청하세요.")
                        if not has_text:
                            raise AnalysisError("LLM_BAD_RESPONSE", "로컬 LLM이 빈 답변을 반환했습니다. 다시 요청하세요.")
                        yield sse("done")
        except asyncio.CancelledError:
            raise
        except AnalysisError as exc:
            yield sse("error", code=exc.code, message=exc.message)
        except (AuthenticationError, PermissionDeniedError):
            yield sse("error", code="LLM_AUTH_FAILED", message="로컬 LLM 인증에 실패했습니다. 서버의 API 키 설정을 확인하세요.")
        except RateLimitError:
            yield sse("error", code="LLM_BUSY", message="로컬 LLM 서버가 혼잡합니다. 잠시 후 다시 요청하세요.")
        except (APITimeoutError, TimeoutError):
            yield sse("error", code="LLM_TIMEOUT", message="분석 시간이 초과되었습니다. 기간을 좁히거나 잠시 후 다시 요청하세요.")
        except (APIConnectionError, APIStatusError):
            yield sse("error", code="LLM_UNAVAILABLE", message="로컬 LLM 서버에 연결할 수 없거나 서버 오류가 발생했습니다.")
        except Exception as exc:
            # Never log exception bodies: upstream details may contain prompts or secrets.
            log.warning("analysis failed kind=%s", type(exc).__name__)
            yield sse("error", code="LLM_BAD_RESPONSE", message="분석 응답을 처리하지 못했습니다. 잠시 후 다시 요청하세요.")
