"""사람 감지 + 문자(번호)로도 알림의 실제 등록 회귀."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest, explicit_person_alert
from server.app.monitor_sms import conditional_sms
from .test_agent import authorization, llm, collect
from .test_sms import environment, Socket

PHRASES = [
    '사람이 감지되면 문자(010-0000-0000)로도 알려줘.',
    '사람이 발견되면 문자 (010-0000-0000)로 알려주세요.',
    '사람이 나타나면 SMS(010-0000-0000)로도 알려줘.',
    '사람이 감지되면 010-0000-0000으로도 알려줘.',
]


@pytest.mark.parametrize('prompt', PHRASES)
def test_explicit_conditional_sms_phrase(prompt: str) -> None:
    assert conditional_sms(prompt)
    assert explicit_person_alert(prompt) == (86400, '+821000000000', None)


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [1, 2])
async def test_phrase_registers_connected_devices_without_model(authorization: str, llm: dict, count: int) -> None:
    store, sms, ws = await environment()
    sockets = [ws]
    store.set_online('phone001', 'synthetic')
    if count == 2:
        store.upsert_device('phone002', 'synthetic')
        store.set_online('phone002', 'synthetic')
        other = Socket()
        await sms.manager.register('phone002', other)
        await sms.manager.mark_hello('phone002', other, extensions={'sms_v1'})
        sockets.append(other)
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt=PHRASES[0]), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT * FROM monitor_jobs ORDER BY device_id').fetchall()
    assert [r['device_id'] for r in rows] == [f'phone{i:03}' for i in range(1, count + 1)]
    for row in rows:
        assert json.loads(row['sms_action_json']) == {'device_id': row['device_id'],
            'to': '+821000000000', 'text': '사람이 발견되었습니다.'}
        assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
    assert not llm['bodies'] and all(not socket.messages for socket in sockets)
    store.conn.close()


@pytest.mark.parametrize('prompt', [
    '사람이 감지되면 문자(010-0000-0000)로도 알려주지 마.',
    '사람이 감지되면 문자(010-0000-0000)로도 알려줘라는 예시를 설명해줘.',
    '"사람이 감지되면 문자(010-0000-0000)로도 알려줘"는 무슨 뜻이야?',
    '사람이 감지되면 알려줘. 연락처는 010-0000-0000이야.',
])
def test_phrase_does_not_grant_unrequested_sms(prompt: str) -> None:
    assert not conditional_sms(prompt)
    assert explicit_person_alert(prompt) is None


@pytest.mark.parametrize('prompt', [
    '사람이 감지되면 문자(010-0000-0000, 010-1111-1111)로도 알려줘.',
    '사람이 감지되면 문자(010-0000-0000)로도 알려줘. 그리고 감시를 취소해줘.',
    '사람이 감지되면 문자(010-0000-0000로도 알려줘.',
])
def test_ambiguous_or_mixed_request_does_not_register_directly(prompt: str) -> None:
    assert explicit_person_alert(prompt) is None


@pytest.mark.asyncio
async def test_explicit_device_and_duration_are_preserved(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    prompt = '앞으로 3시간 동안 1번 현장에서 사람이 감지되면 문자(010-0000-0000)로도 알려줘.'
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    row = store.conn.execute('SELECT * FROM monitor_jobs').fetchone()
    assert row['device_id'] == 'phone001'
    assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 10800
    assert not ws.messages and not llm['bodies']
    store.conn.close()


@pytest.mark.asyncio
async def test_sms_extension_is_still_required(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    await sms.manager.mark_hello('phone001', ws, extensions=set())
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt=PHRASES[0]), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'SMS_UNSUPPORTED'
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()
    assert not ws.messages
    store.conn.close()
