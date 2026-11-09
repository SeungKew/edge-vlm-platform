"""명확한 통로 장애물 알림은 모델의 JSON 생성 없이 등록한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from uuid import uuid4

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, collect
from .test_sms import environment, Socket


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [1, 2])
@pytest.mark.parametrize('prompt,seconds,sms', [
    ('작업 통로에 장애물이 생기면 알려줘', 86400, False),
    ('앞으로 3시간 동안 작업 통로에 장애물이 생기면 알려줘', 10800, False),
    ('통로에 장애물이 생기면 010-0000-0000으로 알려줘.', 86400, True),
    ('앞으로 10분 동안 1번 현장에서 작업 통로에 장애물이 생기면 알려줘', 600, False),
])
async def test_obstacle_registration_without_model(authorization: str, llm: dict, count: int,
                                                  prompt: str, seconds: int, sms: bool) -> None:
    store, service, ws = await environment()
    store.set_online('phone001', 'synthetic')
    if count == 2:
        store.upsert_device('phone002', 'synthetic')
        store.set_online('phone002', 'synthetic')
        socket = Socket()
        await service.manager.register('phone002', socket)
        await service.manager.mark_hello('phone002', socket, extensions={'sms_v1'})
    llm['status'] = 503
    agent, cid = AgentService(asyncio.Lock(), sms_service=service), uuid4()
    for question in [prompt, '다시 해줘']:
        events = await collect(agent.events(store, AgentRequest(prompt=question, conversation_id=cid), authorization))
        assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT * FROM monitor_jobs').fetchall()
    expected = 1 if '1번 현장' in prompt else count
    assert len(rows) == expected * 2
    for row in rows:
        assert '통로' in row['condition_text'] and '장애물' in row['condition_text']
        assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == seconds
        if sms:
            assert json.loads(row['sms_action_json'])['to'] == '+821000000000'
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.parametrize('prompt', [
    '작업 통로에 장애물이 생기지 않으면 알려줘',
    '작업 통로에 장애물이 생기면 알려주지 마',
    '"작업 통로에 장애물이 생기면 알려줘"라는 예시를 설명해줘',
    '작업 통로에 장애물이 생기면 알려줘 그리고 감시 취소해줘',
    '작업 통로에 장애물과 사람이 생기면 알려줘',
    '1분마다 작업 통로에 장애물이 생기면 알려줘',
    '작업 통로에 장매물이 생기면 알려줘',
    '작업 통로에 장애물이 생기면 010-0000-0000과 010-1111-1111으로 알려줘',
])
def test_direct_obstacle_parser_preserves_other_meanings(prompt: str) -> None:
    from server.app.agent_monitor import explicit_obstacle_alert
    assert explicit_obstacle_alert(prompt) is None
