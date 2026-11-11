"""E-27 original-user-only interpretation; never interpret observation instructions."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from openai import AsyncOpenAI
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from . import config
from .sms import normalize_number

QUOTES = re.compile(r'''["“]([^"”]*)["”]|['‘]([^'’]*)['’]''')


# Explicit notification destination, shared by SMS authorization and direct registration.
_NOTIFY_NUMBER = r'(?:010[-\s]?[0-9]{4}[-\s]?[0-9]{4}|\+[1-9][0-9]{1,14})'
NOTIFY_RECIPIENT = (r'(?:' + _NOTIFY_NUMBER + r'\s*(?:으로|로|에)(?:도)?|'
                    r'(?:문자|SMS)\s*\(\s*' + _NOTIFY_NUMBER + r'\s*\)\s*(?:으로|로)(?:도)?)')


def instruction_text(prompt: str) -> str:
    return QUOTES.sub(' ', prompt)


def sms_quotes(prompt: str) -> list[str]:
    bodies = []
    for match in QUOTES.finditer(prompt):
        after = prompt[match.end():]
        before = prompt[:match.start()]
        if (re.match(r'\s*(?:라(?:고|는)|(?:이)?라는|란)?\s*(?:문자|SMS|메시지|보내|전송|전달)', after, re.I)
                or re.search(r'(?:본문|내용)(?:은|는|으로|:)?\s*$', before)):
            bodies.append(match[1] if match[1] is not None else match[2])
    return bodies


def recipient_numbers(prompt: str) -> set[str]:
    return {normalize_number(re.sub(r'\s+', '', match.group())) for match in re.finditer(
        r'(?<![A-Za-z0-9_+])(?:010[-\s]?[0-9]{4}[-\s]?[0-9]{4}|\+[1-9][0-9]{1,14})(?![A-Za-z0-9_-])',
        instruction_text(prompt))}


class HistoryQueryMeaning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    start_at: AwareDatetime
    end_at: AwareDatetime
    device_specified: bool = Field(strict=True)

    @field_validator('start_at', 'end_at', mode='before')
    @classmethod
    def iso_time(cls, value: object) -> object:
        if not isinstance(value, str):
            raise ValueError('Expected ISO time')
        datetime.fromisoformat(value)
        return value

    @model_validator(mode='after')
    def valid_range(self) -> HistoryQueryMeaning:
        seconds = (self.end_at - self.start_at).total_seconds()
        if not 0 < seconds <= 31 * 86400:
            raise ValueError('Expected a history range of at most 31 days')
        return self


class RequestMeaning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    monitor_action: Literal['create', 'read', 'pause', 'resume', 'cancel', 'delete'] | None = None
    device_id: str | None = None
    duration_seconds: int | None = Field(default=None, strict=True, ge=1)
    expires_at: AwareDatetime | None = None
    interval_seconds: int | None = Field(default=None, strict=True, ge=1)
    sms_mode: Literal['none', 'immediate', 'conditional'] = 'none'
    sms_device_id: str | None = None
    confirmation: Literal['confirm', 'reject', 'unclear'] = 'unclear'
    delete_scope: Literal['all', 'expired'] | None = None
    conceptual: bool = Field(default=False, strict=True)
    history_query: HistoryQueryMeaning | None = None
    steps: list[Literal['history', 'current', 'monitor', 'sms', 'explain']] = Field(default_factory=list, max_length=4)
    device_ids: list[str] = Field(default_factory=list, max_length=8)
    target_scope: Literal['unspecified', 'explicit', 'all', 'context', 'unresolved'] = 'unspecified'
    condition_text: str | None = Field(default=None, min_length=1, max_length=2000)
    query_prompt: str | None = Field(default=None, min_length=1, max_length=2000)
    clarification: str | None = Field(default=None, min_length=1, max_length=500)
    use_previous_period: bool = Field(default=False, strict=True)

    @model_validator(mode='after')
    def valid_plan(self) -> RequestMeaning:
        allowed = [[], ['current'], ['history'], ['monitor'], ['sms'], ['explain'],
                   ['history', 'current'], ['current', 'sms'], ['history', 'sms'], ['history', 'current', 'sms']]
        if self.steps not in allowed or len(set(self.device_ids)) != len(self.device_ids):
            raise ValueError('Invalid ordered plan')
        if self.device_id and self.device_ids and self.device_ids != [self.device_id]:
            raise ValueError('Conflicting device targets')
        if 'monitor' in self.steps and self.monitor_action is None:
            raise ValueError('Monitor plan requires an action')
        if 'history' in self.steps and self.history_query is None and not self.use_previous_period:
            raise ValueError('History step requires a period')
        if self.steps and 'history' not in self.steps and self.history_query is not None:
            raise ValueError('Unexpected history period')
        if self.steps and 'monitor' not in self.steps and (self.sms_mode == 'conditional'
                or self.duration_seconds is not None or self.expires_at is not None or self.interval_seconds is not None):
            raise ValueError('Monitor settings require a monitor plan')
        if 'sms' in self.steps and self.sms_mode != 'immediate':
            raise ValueError('SMS step requires immediate user consent')
        if self.steps and 'monitor' not in self.steps and self.monitor_action is not None:
            raise ValueError('Conflicting plan action')
        return self

    @model_validator(mode='after')
    def history_is_read_only(self) -> RequestMeaning:
        if self.history_query is not None and not self.steps:
            if (self.monitor_action is not None or self.sms_mode != 'none' or self.sms_device_id is not None
                    or self.confirmation != 'unclear' or self.delete_scope is not None or self.conceptual
                    or self.duration_seconds is not None or self.expires_at is not None or self.interval_seconds is not None
                    or (not self.history_query.device_specified and self.device_id is not None)):
                raise ValueError('History query must be a pure read')
        return self

    @field_validator('expires_at', mode='before')
    @classmethod
    def iso_time(cls, value: object) -> object:
        if value is not None:
            if not isinstance(value, str):
                raise ValueError('Expected ISO time')
            datetime.fromisoformat(value)
        return value


async def interpret_request(client: AsyncOpenAI, prompt: str, devices: list[dict], *,
                            pending_action: str | None, timezone: str, now: datetime | None = None,
                            reference: dict | None = None) -> RequestMeaning | None:
    from .monitor_jobs import utcnow
    instructions = (config.prompt_text('agent_request') + f'\n현재 요청의 시간대: {timezone}. '
                    '날짜·시각의 오프셋은 이 시간대의 해당 날짜를 기준으로 계산하세요.\n스키마: '
                    + json.dumps(RequestMeaning.model_json_schema(), ensure_ascii=False))
    messages = [{'role':'system', 'content':instructions}, {'role':'user', 'content':json.dumps({
        'request':prompt, 'devices':[{'device_id':d['device_id'], 'name':d.get('name', '')} for d in devices],
        'pending_action':pending_action, **({'reference': reference} if reference else {}),
        'now':(now if now is not None else utcnow()).astimezone(ZoneInfo(timezone)).isoformat()}, ensure_ascii=False)}]
    if len(json.dumps(messages, ensure_ascii=False).encode('utf-8')) > config.LOCAL_LLM_MAX_CONTEXT_BYTES:
        return None
    try:
        async with asyncio.timeout(config.AGENT_LLM_TIMEOUT_SEC):
            response = await client.chat.completions.create(
                model=config.LOCAL_LLM_MODEL, temperature=0, max_tokens=config.LOCAL_LLM_MAX_TOKENS,
                extra_body=config.LOCAL_LLM_EXTRA_BODY,
                messages=messages,
                **({'response_format':{'type':'json_object'}} if config.LOCAL_LLM_JSON_MODE else {}))
        if not response.choices or response.choices[0].finish_reason != 'stop':
            return None
        meaning = RequestMeaning.model_validate_json(response.choices[0].message.content)
        if meaning == RequestMeaning():
            return None  # An empty result is not a semantic veto of a valid native request.
        allowed = {row['device_id'] for row in devices}
        if any(value is not None and value not in allowed for value in (meaning.device_id, meaning.sms_device_id, *meaning.device_ids)):
            return None
        if meaning.monitor_action == 'create':
            from .agent_monitor import explicit_period
            literal_duration = explicit_period(instruction_text(prompt))
            if literal_duration is not None:
                meaning = meaning.model_copy(update={'duration_seconds': literal_duration, 'expires_at': None})
        return meaning
    except asyncio.CancelledError:
        raise
    except Exception:
        # Never log model output, prompts, recipients or bodies.
        return None
