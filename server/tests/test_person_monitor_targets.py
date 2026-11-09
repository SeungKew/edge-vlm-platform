"""사람 출현 알림의 명시 대상을 기존 등록 목록에서 확인한다."""
from __future__ import annotations

import asyncio
from datetime import datetime

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, collect
from .test_sms import environment


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', [
    '앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.',
    '1번 현장에서 앞으로 3시간 동안 사람이 나타나면 알려줘.',
    '앞으로 3시간 동안 phone001에서 사람이 나타나면 알려줘.',
    '앞으로 3시간 동안 정문에서 사람이 나타나면 알려줘.',
    '앞으로 3시간 동안 1번 현장에서 사람이 나타나면 010-0000-0000으로 알려줘.',
    '앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘. 010-0000-0000으로 알려줘.',
])
async def test_explicit_target_does_not_need_model_or_expand_to_other_devices(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    store.upsert_device('phone001', 'synthetic', name='정문')
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT * FROM monitor_jobs').fetchall()
    assert len(rows) == 1 and rows[0]['device_id'] == 'phone001'
    assert (datetime.fromisoformat(rows[0]['expires_at']) - datetime.fromisoformat(rows[0]['starts_at'])).total_seconds() == 10800
    assert bool(rows[0]['sms_action_json']) == ('010-' in prompt)
    assert events[-1]['sources'][0]['origin'] == 'server_request'
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_registered_offline_target_is_not_replaced_with_online_device(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.'), authorization))
    assert events[-1]['type'] == 'done'
    assert store.conn.execute('SELECT device_id FROM monitor_jobs').fetchone()[0] == 'phone001'
    assert not llm['bodies']
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('target', ['9번 현장', '없는정문', 'phone999', '1번 현장과 2번 현장'])
async def test_unresolved_explicit_target_never_defaults_to_online(authorization: str, llm: dict, target: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['status'] = 503
    prompt = f'앞으로 3시간 동안 {target}에서 사람이 나타나면 알려줘.'
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'error'
    assert events[-1]['code'] == 'MONITOR_CLARIFY'
    assert not llm['bodies'] and not ws.messages
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('collision', ['name', 'alias'])
async def test_ambiguous_target_does_not_choose_one(authorization: str, llm: dict, collision: str) -> None:
    store, sms, ws = await environment()
    if collision == 'name':
        store.upsert_device('phone001', 'synthetic', name='정문')
        store.upsert_device('phone002', 'synthetic', name='정문')
        target = '정문'
    else:
        store.upsert_device('phone1', 'synthetic')
        target = '1번 현장'
    store.set_online('phone001', 'synthetic')
    llm['status'] = 503
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt=f'앞으로 3시간 동안 {target}에서 사람이 나타나면 알려줘.'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'MONITOR_CLARIFY'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not llm['bodies']
    store.conn.close()
