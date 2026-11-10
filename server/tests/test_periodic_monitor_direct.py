"""명시된 기간/주기/조건을 모델 JSON 없이 실제 감시로 등록한다."""
from __future__ import annotations

import asyncio
from datetime import datetime
from uuid import uuid4

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest, MonitorTools, MonitorContext
from .test_agent import authorization, llm, collect
from .test_sms import environment

PROMPT = '3시간 동안 5분 주기로 복도에 물체가 보이면 알려줘.'


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [1, 2])
@pytest.mark.parametrize('prompt', [PROMPT, '5분 주기로 3시간 동안 복도에 물체가 보이면 알려줘.',
    '앞으로 3시간 동안 5분마다 복도에 물체가 보이면 알려주세요.',
    '3시간 동안 5분 간격으로 복도에 물체가 보이면 알려줘.',
    '앞으로 5분 주기로 3시간 동안 복도에 물체가 보이면 알려줘.'])
async def test_periodic_request_no_longer_needs_model(authorization: str, llm: dict, count: int, prompt: str) -> None:
    store, _, ws = await environment()
    store.set_online('phone001', 'synthetic')
    if count == 2:
        store.upsert_device('phone002', 'synthetic')
        store.set_online('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT * FROM monitor_jobs').fetchall()
    assert len(rows) == count
    for row in rows:
        assert row['mode'] == 'periodic_query' and row['interval_seconds'] == 300
        assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 10800
        assert row['condition_text'] == '복도에 물체가 보이면'
        assert '복도에 물체가 보이면' in row['query_prompt']
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


def test_native_numeric_cycle_validation_does_not_need_meaning(authorization: str) -> None:
    from server.app.db import Database
    store = Database(':memory:')
    store.upsert_device('phone001', 'synthetic')
    tools = MonitorTools(store, authorization, '폰1에서 ' + PROMPT, MonitorContext(), 'cycle')
    result = tools.execute('create_monitor_job', {'device_id': 'phone001', 'condition_text': '복도 물체',
        'mode': 'periodic_query', 'duration_seconds': 10800, 'interval_seconds': 300})
    assert result['interval_seconds'] == 300
    store.conn.close()


@pytest.mark.asyncio
async def test_explicit_target_and_repeat_are_preserved(authorization: str, llm: dict) -> None:
    store, _, _ = await environment()
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    service, cid, turn = AgentService(asyncio.Lock()), uuid4(), uuid4()
    llm['status'] = 503
    for prompt, tid in [('폰1에서 ' + PROMPT, uuid4()), ('다시 해봐', turn), ('다시 해봐', turn)]:
        events = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid, turn_id=tid), authorization))
        assert events[-1]['type'] == 'done'
    assert [r[0] for r in store.conn.execute('SELECT device_id FROM monitor_jobs')] == ['phone001', 'phone001']
    store.conn.close()


@pytest.mark.parametrize('prompt', [
    '"' + PROMPT + '"',
    PROMPT + ' 그리고 감시를 취소해줘.',
    PROMPT.replace('알려줘', '알려주지 마'),
    PROMPT.replace('3시간', '-3시간'),
    PROMPT.replace('5분', '0분'),
    PROMPT.replace('5분 주기로', '5분 주기로 10분마다'),
    PROMPT.replace('물체가 보이면', '물체가 보이면 그리고 사람이 나타나면'),
    PROMPT.replace('알려줘', '010-0000-0000으로 알려줘'),
    PROMPT + '라는 예시를 설명해줘.',
])
def test_direct_schedule_does_not_drop_other_instructions(prompt: str) -> None:
    from server.app.agent_monitor import explicit_periodic_alert
    assert explicit_periodic_alert(prompt) is None


@pytest.mark.parametrize('prompt', [PROMPT.replace('3시간', '25시간'), PROMPT.replace('5분', '1초'), PROMPT.replace('5분', '2시간')])
@pytest.mark.asyncio
async def test_direct_registration_keeps_schedule_limits(authorization: str, llm: dict, prompt: str) -> None:
    store, _, _ = await environment()
    store.set_online('phone001', 'synthetic')
    llm['status'] = 503
    events = await collect(AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'error'
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()
    assert not llm['bodies']
    store.conn.close()
