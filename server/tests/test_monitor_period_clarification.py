"""기존 기간 누락 사례는 사용자 지정 기본24시간으로 등록한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from uuid import uuid4

import pytest

from server.app.agent import AgentService
from server.app.db import Database
from server.app.agent_monitor import AgentRequest, MonitorTools, MonitorContext
from .test_agent import authorization, llm, call, collect
from .test_sms import environment


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['작업 통로에 장매물이 생기면 알려줘',
    '작업 통로에 장애물이 생기면 알려줘', '1번 현장 작업 통로에 장애물이 생기면 알려줘'])
@pytest.mark.parametrize('connected', [1, 2])
async def test_missing_period_uses_default_and_preserves_original_request(authorization: str, llm: dict,
                                                               prompt: str, connected: int) -> None:
    store, sms, ws = await environment()
    for index in range(1, connected + 1):
        did = f'phone{index:03}'
        store.upsert_device(did, 'synthetic')
        store.set_online(did, 'synthetic')
    targets = ['phone001'] if prompt.startswith('1번') else [f'phone{index:03}' for index in range(1, connected + 1)]
    llm['replies'] = [[call('create_monitor_job', json.dumps({'device_id': did,
        'condition_text': '작업 통로에 장애물이 존재함'}), f'create-{index}')] for index, did in enumerate(targets)] + ['등록했습니다.']
    service, cid = AgentService(asyncio.Lock()), uuid4()
    events = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required')
    assert not events[-1]['partial']
    assert '기본 24시간' in ''.join(e.get('text', '') for e in events if e['type'] == 'delta')
    assert service._monitor_context(authorization, cid).last_prompt == prompt
    rows = store.conn.execute('SELECT device_id,starts_at,expires_at FROM monitor_jobs ORDER BY device_id').fetchall()
    assert [r[0] for r in rows] == targets
    assert all((datetime.fromisoformat(r[2]) - datetime.fromisoformat(r[1])).total_seconds() == 86400 for r in rows)
    assert not ws.messages
    store.conn.close()


@pytest.mark.parametrize('prefix', ['앞으로 3시간 동안', '한 시간 동안', '30분간', '오늘 오후 6시까지',
    '내일 오전까지', '2026-11-09T18:00:00+09:00까지', '종료는 18:00', '당분간'])
def test_time_expressions_remain_for_existing_interpretation(authorization: str, prefix: str) -> None:
    store = Database(':memory:')
    tools = MonitorTools(store, authorization, prefix + ' 작업 통로에 장애물이 생기면 알려줘', MonitorContext(), 'test')
    assert tools.default_creation_duration() is None
    store.conn.close()


@pytest.mark.parametrize('prompt', ['작업 통로에 장애물이 생기면 알려주는 방법을 설명해줘',
    '"작업 통로에 장애물이 생기면 알려줘"라는 예시를 설명해줘', '장애물 감시를 등록하지 마'])
def test_non_creation_does_not_get_period_question(authorization: str, prompt: str) -> None:
    store = Database(':memory:')
    tools = MonitorTools(store, authorization, prompt, MonitorContext(), 'test')
    assert tools.default_creation_duration() is None
    store.conn.close()
