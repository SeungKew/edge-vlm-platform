"""create tool_choice를 무시한 일반 답변 종료를 합성 응답으로 재현한다."""
from __future__ import annotations

import asyncio
import json
from uuid import uuid4

import pytest

from server.app import config, agent, auth
from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, call, collect
from .test_monitor_notify_number import PROMPT as PERSON_PROMPT

# Keep exercising model extraction rather than the expanded direct-registration phrases.
PROMPT = PERSON_PROMPT.replace("나타나면", "보이면")
from .test_sms import environment, Socket


def arguments() -> dict:
    return {'device_id': 'phone001', 'condition_text': '사람이 존재함', 'duration_seconds': 600,
            'sms_action': {'device_id': 'phone001', 'to': '010-0000-0000', 'text': '사람이 발견되었습니다.'}}


@pytest.mark.asyncio
@pytest.mark.parametrize('listed,count', [(False, 1), (True, 1), (False, 2)])
async def test_plain_answer_recovers_real_creation(authorization: str, llm: dict, listed: bool, count: int) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    if count == 2:
        store.upsert_device('phone002', 'synthetic')
        store.set_online('phone002', 'synthetic')
        second = Socket()
        await sms.manager.register('phone002', second)
        await sms.manager.mark_hello('phone002', second, extensions={'sms_v1'})
    llm['replies'] = ([[call()]] if listed else []) + ['모델의 근거 없는 등록 완료 문장', json.dumps(arguments())]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    rows = store.conn.execute('SELECT device_id,sms_action_json FROM monitor_jobs ORDER BY device_id').fetchall()
    assert len(rows) == count
    assert all(json.loads(row[1])['device_id'] == row[0] for row in rows)
    sources = [s for s in events[-1]['sources'] if s['tool'] == 'create_monitor_job']
    assert len(sources) == count and all(s['origin'] == 'server_recovery' for s in sources)
    extraction = llm['bodies'][-1]
    assert 'tools' not in extraction
    data = json.loads(extraction['messages'][1]['content'])
    assert data['request'] == PROMPT
    assert '근거 없는' not in json.dumps(extraction, ensure_ascii=False)
    assert not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_recovery_finishes_remaining_devices_and_preserves_turn_idempotency(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    socket = Socket()
    await sms.manager.register('phone002', socket)
    await sms.manager.mark_hello('phone002', socket, extensions={'sms_v1'})
    values = arguments()
    remaining = {**values, 'device_id': 'phone002', 'sms_action': {**values['sms_action'], 'device_id': 'phone002'}}
    service, turn = AgentService(asyncio.Lock(), sms_service=sms), uuid4()
    llm['replies'] = [[call('create_monitor_job', json.dumps(values))], '등록했습니다.', json.dumps(remaining)]
    first = await collect(service.events(store, AgentRequest(prompt=PROMPT, turn_id=turn), authorization))
    assert first[-1]['type'] == 'done'
    llm['replies'] = ['등록했습니다.', json.dumps(values)]
    second = await collect(service.events(store, AgentRequest(prompt=PROMPT, turn_id=turn), authorization))
    assert second[-1]['type'] == 'done'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 2
    assert not ws.messages and not socket.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_recovery_partial_registration_lists_missing_target(authorization: str, llm: dict,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 1)
    llm['replies'] = ['등록했습니다.', json.dumps(arguments())]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['partial']
    assert events[-1]['code'] == 'AGENT_LIMIT'
    assert '감시 미등록 장치: phone002' in ''.join(e.get('text', '') for e in events)
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 1
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['truncated', 'revoked', 'unsupported', 'context'])
async def test_recovery_checks_auth_support_and_extraction_limits(authorization: str, llm: dict,
                                                               monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    original = agent._creation_arguments

    async def extract(*args: object, **kwargs: object) -> dict:
        if failure == 'truncated':
            llm['finish'] = 'length'
        elif failure == 'context':
            monkeypatch.setattr(config, 'LOCAL_LLM_MAX_CONTEXT_BYTES', 1)
        value = await original(*args, **kwargs)
        if failure == 'revoked':
            auth.logout(authorization)
        return value

    monkeypatch.setattr(agent, '_creation_arguments', extract)
    if failure == 'unsupported':
        await sms.manager.mark_hello('phone001', ws, extensions=set())
    llm['replies'] = ['등록했습니다.', json.dumps(arguments())]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]['type'] == 'error'
    assert events[-1]['code'] == {'truncated': 'LLM_INCOMPLETE', 'revoked': 'FORBIDDEN',
                                  'unsupported': 'SMS_UNSUPPORTED', 'context': 'TOO_MUCH_DATA'}[failure]
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['앞으로 10분 동안 감시를 등록하지 마.',
    '"앞으로 10분 동안 사람이 나타나면 알려줘"는 어떤 뜻이야?',
    '앞으로 10분 동안 감시를 등록하는 방법을 설명해줘.'])
async def test_non_writes_do_not_start_creation_recovery(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['replies'] = ['설명입니다.']
    await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert len(llm['bodies']) == 1
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('mutation', ['invalid-json', 'period', 'number', 'device', 'sender', 'quoted-body', 'missing-sms', 'blank-condition'])
async def test_recovery_invalid_arguments_do_not_register(authorization: str, llm: dict, mutation: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    values = arguments()
    if mutation == 'period':
        values['duration_seconds'] = 1800
    elif mutation == 'number':
        values['sms_action']['to'] = '010-1111-1111'
    elif mutation == 'device':
        values['device_id'] = 'phone002'
    elif mutation == 'sender':
        values['sms_action']['device_id'] = 'phone002'
    elif mutation == 'missing-sms':
        values.pop('sms_action')
    elif mutation == 'blank-condition':
        values['condition_text'] = ' '
    llm['replies'] = ['감시를 등록했습니다.', 'bad json' if mutation == 'invalid-json' else json.dumps(values)]
    if mutation in ('invalid-json', 'blank-condition'):
        llm['replies'].append(llm['replies'][-1])  # E-36 permits one format correction before failure.
    prompt = PROMPT.replace('으로 알려줘', '으로 "지정한 원문"이라는 문자를 보내줘') if mutation == 'quoted-body' else PROMPT
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'error'
    assert not events[-1]['partial']
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not ws.messages
    assert len(llm['bodies']) == (3 if mutation in ('invalid-json', 'blank-condition') else 2)
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('limit', ['tools', 'iterations'])
async def test_recovery_respects_remaining_limits(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch, limit: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    if limit == 'tools':
        monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 1)
        llm['replies'] = [[call()], '감시를 등록했습니다.']
    else:
        monkeypatch.setattr(config, 'AGENT_MAX_ITERATIONS', 1)
        llm['replies'] = ['감시를 등록했습니다.']
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_LIMIT'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0
    assert not ws.messages
    store.conn.close()
