"""E-29: 한 assistant 배치의 두 번째 이력도 원래 tool_calls를 참조한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from server.app import agent, analysis
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from .test_agent import authorization, llm, store, call, collect
from .test_agent_history_summary import seed


def history_args() -> str:
    return json.dumps({'device_id': 'phone001', 'start_at': '2026-11-09T00:00:00+09:00',
        'end_at': '2026-11-10T00:00:00+09:00', 'limit': 200})


@pytest.mark.asyncio
@pytest.mark.parametrize('tools', [
    ['get_devices', 'get_observation_history'],
    ['get_observation_history', 'get_event_history'],
    ['get_devices', 'get_observation_history', 'get_event_history'],
    ['request_device_reboot', 'get_observation_history'],
])
async def test_calendar_history_batch_reaches_summary(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, tools: list[str]) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-09T12:00:00+09:00', '전전날 범위외 관찰')
    seed(store, '2026-11-10T10:00:00+09:00', '어제 합성 관찰')
    seed(store, '2026-11-10T11:00:00+09:00', '어제 합성 이벤트', 'event')
    seed(store, '2026-11-11T00:00:00+09:00', '오늘 범위외 관찰')
    calls = [call(name, history_args() if name.endswith('_history') else '{}', f'batch-{i}') for i, name in enumerate(tools)]
    llm['replies'] = [calls, '실제 조회한 어제 관찰 보고의 특이사항 요약입니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 관찰기록을 요약해줘.'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    assert next(e for e in events if e.get('iteration') == 2)['step'] == 4
    assert '특이사항 요약' in ''.join(e.get('text', '') for e in events if e['type'] == 'delta')
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == sum(name.endswith('_history') for name in tools)
    assert all(s['count'] == 1 and s['start_at'] == '2026-11-10T00:00:00+09:00'
               and s['end_at'] == '2026-11-11T00:00:00+09:00' for s in histories)
    assert len(llm['bodies']) == 2
    messages = llm['bodies'][1]['messages']
    assistant = next(m for m in messages if m['role'] == 'assistant')
    for recorded in assistant['tool_calls']:
        if recorded['function']['name'].endswith('_history'):
            args = json.loads(recorded['function']['arguments'])
            assert args['start_at'] == '2026-11-10T00:00:00+09:00'
            assert args['end_at'] == '2026-11-11T00:00:00+09:00'
    result_messages = [m for m in messages if m['role'] == 'tool']
    assert len(result_messages) == len(tools)
    assert {m['tool_call_id'] for m in result_messages} == {c['id'] for c in calls}
    payloads = json.dumps(result_messages, ensure_ascii=False)
    assert '어제 합성 관찰' in payloads and '전전날 범위외 관찰' not in payloads and '오늘 범위외 관찰' not in payloads
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()
