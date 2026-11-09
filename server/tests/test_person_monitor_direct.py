"""명확한 사람 출현 알림은 모델 출력 형식과 무관하게 등록한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from uuid import uuid4

import pytest

from server.app import config
from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest, explicit_person_alert
from .test_agent import authorization, llm, collect
from .test_sms import environment, Socket
from .test_monitor_notify_number import PROMPT


@pytest.mark.asyncio
@pytest.mark.parametrize('count', [1, 2])
@pytest.mark.parametrize('prompt', [PROMPT,
    '앞으로 10분 동안 사람이 나타나면 010-0000-0000으로 알려줘.',
    '앞으로 10분 동안 사람이 나타나면 +821000000000으로 알려주세요.',
    '앞으로 10분 동안 사람이 나타나면 010 0000 0000으로 알려줘',
], ids=['two-sentences', 'one-sentence', 'international-polite', 'number-spaces'])
async def test_clear_person_request_needs_no_model(authorization: str, llm: dict, count: int, prompt: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    if count == 2:
        store.upsert_device('phone002', 'synthetic')
        store.set_online('phone002', 'synthetic')
        socket = Socket()
        await sms.manager.register('phone002', socket)
        await sms.manager.mark_hello('phone002', socket, extensions={'sms_v1'})
    llm['status'] = 503  # Even the model listing is unavailable.
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT * FROM monitor_jobs').fetchall()
    assert len(rows) == count
    for row in rows:
        action = json.loads(row['sms_action_json'])
        assert action['to'] == '+821000000000' and action['device_id'] == row['device_id']
        assert row['mode'] == 'event_driven'
        assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 600
        assert row['confirmations'] == config.MONITOR_DEFAULT_CONFIRMATIONS
    assert all(s['origin'] == 'server_request' for s in events[-1]['sources'])
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.parametrize('prompt', [
    PROMPT + ' 그리고 감시를 취소해줘.',
    PROMPT + ' 010-1111-1111으로도 알려줘.',
    PROMPT.replace('사람이 나타나면', '사람이 나타나지 않으면'),
    PROMPT.replace('알려줘', '알려주지 마'),
    '"' + PROMPT + '"',
    PROMPT + '라는 예시를 설명해줘.',
    'phone001에서 ' + PROMPT,
    PROMPT.replace('10분', '10분마다 30분'),
    PROMPT.replace('10분', '-10분'),
    PROMPT.replace('010-0000-0000', '010-0000-00001'),
    PROMPT.replace('사람이 나타나면', '차량이 나타나면'),
])
@pytest.mark.parametrize('one_sentence', [False, True])
def test_direct_match_does_not_drop_other_instructions(prompt: str, one_sentence: bool) -> None:
    if one_sentence:
        prompt = prompt.replace('나타나면 알려줘. ', '나타나면 ')
    parsed = explicit_person_alert(prompt)
    if prompt.startswith("phone001에서 "):
        assert parsed is not None and parsed[2] == "phone001"
    else:
        assert parsed is None


@pytest.mark.asyncio
@pytest.mark.parametrize('original', [PROMPT, '앞으로 10분 동안 사람이 나타나면 010-0000-0000으로 알려줘.'])
async def test_repeat_of_direct_request_does_not_need_model(authorization: str, llm: dict, original: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    service, cid = AgentService(asyncio.Lock(), sms_service=sms), uuid4()
    llm['status'] = 503
    for prompt in [original, '다시 해줘']:
        events = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
        assert events[-1]['type'] == 'done'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 2
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', [
    '앞으로 10분 동안 사람이 나타나면 알려줘.',
    '앞으로 10분 동안 사람이 나타나면 010-0000-0000으로 알려줘.',
    '앞으로 30초 동안 사람이 나타나면 알려주세요. 010 0000 0000으로 알려주세요.',
])
async def test_direct_variants_keep_current_turn_idempotency(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    service, turn = AgentService(asyncio.Lock(), sms_service=sms), uuid4()
    for _ in range(2):
        events = await collect(service.events(store, AgentRequest(prompt=prompt, turn_id=turn), authorization))
        assert events[-1]['type'] == 'done'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 1
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['offline', 'unsupported', 'limit', 'duration'])
async def test_direct_request_keeps_service_guards(authorization: str, llm: dict, failure: str,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    store, sms, ws = await environment()
    if failure != 'offline':
        store.set_online('phone001', 'synthetic')
    prompt = PROMPT
    if failure == 'unsupported':
        await sms.manager.mark_hello('phone001', ws, extensions=set())
    elif failure == 'limit':
        monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 0)
    elif failure == 'duration':
        prompt = prompt.replace('10분', '999시간')
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'error' and not events[-1]['partial']
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not llm['bodies'] and not ws.messages
    store.conn.close()
