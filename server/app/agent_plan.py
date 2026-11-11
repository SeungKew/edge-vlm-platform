"""E-36 shared semantic targets and bounded, factual conversation references."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from .agent_language import HistoryQueryMeaning, RequestMeaning, instruction_text
from .agent_monitor import MonitorContext, devices_in_prompt
from .agent_tools import ToolError
from .calendar_period import explicit_calendar_day
from .device_aliases import has_device_reference, NUMBERED_ALIAS, numbered_devices


def resolve_targets(meaning: RequestMeaning, prompt: str, devices: list[dict], context: MonitorContext,
                    *, history: bool = False) -> tuple[str, ...]:
    registered = {row['device_id'] for row in devices}
    for match in NUMBERED_ALIAS.finditer(instruction_text(prompt)):
        if len(numbered_devices(match.group(), devices)) != 1:
            raise ToolError('PLAN_CLARIFY', '지정한 현장 번호가 미등록이거나 여러 장치에 해당합니다. 장치 ID를 확인해 주세요.')
    if any(value not in registered for value in re.findall(r'\bphone[A-Za-z0-9_-]+', instruction_text(prompt))):
        raise ToolError('PLAN_CLARIFY', '지정한 장치 ID를 등록 목록에서 확인할 수 없습니다.')
    mentioned = devices_in_prompt(prompt, devices)
    interpreted = set(meaning.device_ids or ([meaning.device_id] if meaning.device_id else []))
    if len(mentioned) > 1:
        compact = re.sub(r'\s+', '', instruction_text(prompt))
        for row in devices:
            name = re.sub(r'\s+', '', row.get('name') or '')
            if name and name in compact and sum(re.sub(r'\s+', '', other.get('name') or '') == name for other in devices) > 1:
                raise ToolError('PLAN_CLARIFY', '같은 현장 이름의 장치가 여러 개입니다. 장치 번호나 ID를 지정해 주세요.')
    if mentioned:
        # The actual user target always wins over a missing or mistaken model ID.
        return tuple(sorted(mentioned))
    if meaning.target_scope == 'unresolved' or has_device_reference(instruction_text(prompt)):
        raise ToolError('PLAN_CLARIFY', '지정한 장치를 등록 목록에서 확인할 수 없습니다. 장치 이름이나 번호를 확인해 주세요.')
    if meaning.target_scope == 'context':
        if not context.last_targets or not set(context.last_targets) <= registered:
            raise ToolError('PLAN_CLARIFY', '이 대화에서 확인한 현장이 없습니다. 대상 현장을 알려 주세요.')
        return context.last_targets
    if meaning.target_scope == 'explicit':
        if not interpreted or not interpreted <= registered:
            raise ToolError('PLAN_CLARIFY', '대상 현장을 하나로 확인할 수 없습니다. 장치 이름이나 번호를 알려 주세요.')
        return tuple(sorted(interpreted))
    if history and meaning.target_scope == 'unspecified' and (meaning.history_query is None or not meaning.history_query.device_specified):
        return tuple(sorted(registered))
    if interpreted:
        # E-27 supports semantic registered names/aliases, but never invented IDs.
        if not interpreted <= registered:
            raise ToolError('PLAN_CLARIFY', '등록되지 않은 장치입니다. 대상 현장을 확인해 주세요.')
        return tuple(sorted(interpreted))
    if meaning.target_scope == 'all':
        return tuple(sorted(registered if history else (row['device_id'] for row in devices if row['connection_state'] == 'online')))
    if history:
        return tuple(sorted(registered))
    return tuple(sorted(row['device_id'] for row in devices if row['connection_state'] == 'online'))


def reference(context: MonitorContext) -> dict | None:
    if not context.last_targets:
        return None
    return {'device_ids': list(context.last_targets), 'period': context.last_period}


def resolve_history_period(meaning: RequestMeaning, prompt: str, now: datetime,
                           context: MonitorContext | None = None) -> tuple[str, str]:
    """A server-resolved open calendar day is a range boundary, not future evidence."""
    calendar_day = explicit_calendar_day(prompt, now)
    if meaning.use_previous_period:
        period = context.last_period if context else None
        today = explicit_calendar_day('오늘', now)
        if period and tuple(map(datetime.fromisoformat, period)) == tuple(map(datetime.fromisoformat, today)):
            calendar_day = period
        else:
            calendar_day = None
    else:
        query = meaning.history_query
        period = calendar_day or ((query.start_at.isoformat(), query.end_at.isoformat()) if query else None)
    if period is None:
        raise ToolError('PLAN_CLARIFY', '기록을 조회할 기간을 알려 주세요.')
    try:
        validated = HistoryQueryMeaning(start_at=period[0], end_at=period[1], device_specified=False)
    except ValueError:
        raise ToolError('PLAN_CLARIFY', '과거 기록을 조회할 기간을 확인해 주세요.') from None
    if validated.end_at > now and calendar_day is None:
        raise ToolError('PLAN_CLARIFY', '과거 기록을 조회할 기간을 확인해 주세요.')
    return period


def remember_reads(context: MonitorContext, sources: list[dict]) -> None:
    reads = [source for source in sources if source['tool'] in
             ('get_observation_history', 'get_event_history', 'request_visual_analysis')]
    if not reads:
        return
    context.last_targets = tuple(sorted({source['device_id'] for source in reads}))
    periods = {(source['start_at'], source['end_at']) for source in reads if 'start_at' in source}
    context.last_period = next(iter(periods)) if len(periods) == 1 else None


class CompletionBudget:
    """Share the existing iteration limit across interpretation, correction and tools."""
    def __init__(self, client: Any, limit: int) -> None:
        from types import SimpleNamespace
        self.client = client
        self.limit = limit
        self.calls = 0
        self.models = client.models
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs: Any) -> Any:
        if self.calls >= self.limit:
            raise ToolError('AGENT_LIMIT', '의미 해석과 답변을 포함한 LLM 검토 한도에 도달했습니다.')
        self.calls += 1
        return await self.client.chat.completions.create(**kwargs)
