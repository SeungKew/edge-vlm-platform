"""E-36: semantic plans execute real services using synthetic model/device IO."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from uuid import uuid4

import pytest

from server.app import agent
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, collect
from .test_sms import environment, Socket


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['사람 보이면 연락 부탁해.', '사람이 오면 알림 부탁합니다.',
    '현장에 사람이 보이면 알려줘.', '장치에 사람이 보이면 알려줄래?', '사람 나타나믄 알려줘.'])
async def test_semantic_monitor_registers_without_native_call(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'monitor_action': 'create', 'condition_text': '사람이 존재함', 'steps': ['monitor']}]
    llm['replies'] = ['감시를 등록할 수 없습니다.']
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial'], events[-1]
    row = store.conn.execute('SELECT * FROM monitor_jobs').fetchone()
    assert row and row['condition_text'] == '사람이 존재함'
    assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_semantic_multiple_monitor_targets_and_sms(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    other = Socket()
    await sms.manager.register('phone002', other)
    await sms.manager.mark_hello('phone002', other, extensions={'sms_v1'})
    llm['meanings'] = [{'monitor_action': 'create', 'condition_text': '사람이 존재함', 'steps': ['monitor'],
        'device_ids': ['phone001', 'phone002'], 'target_scope': 'explicit', 'sms_mode': 'conditional'}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='1번 현장과 2번 현장에 사람 보이면 문자(010-0000-0000)로 연락 부탁해.'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial'], events[-1]
    rows = store.conn.execute('SELECT * FROM monitor_jobs').fetchall()
    assert {row['device_id'] for row in rows} == {'phone001', 'phone002'}
    assert all(json.loads(row['sms_action_json'])['device_id'] == row['device_id'] for row in rows)
    assert not ws.messages and not other.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['현장 상황 좀 설명해줘', '지금 현장 좀 봐줘', '모든 현장 상태 알려줄래?'])
async def test_semantic_current_reads_both_devices(authorization: str, llm: dict, prompt: str) -> None:
    from .test_visual_queries import environment as query_environment
    from .test_agent_multistep import RespondingSocket
    store, queries, _ = await query_environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', 'synthetic')
    sockets = []
    for did in ('phone001', 'phone002'):
        ws = RespondingSocket(store, queries, did, did + '의 합성 관찰')
        await queries.manager.register(did, ws)
        await queries.manager.mark_hello(did, ws)
        sockets.append(ws)
    llm['meanings'] = [{'steps': ['current'], 'query_prompt': '현재 현장 상황을 설명해 주세요.'}]
    llm['replies'] = ['두 현장의 실제 관찰을 설명합니다.']
    events = await collect(agent.AgentService(asyncio.Lock(), queries).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial'], events[-1]
    assert all(len(ws.messages) == 1 for ws in sockets)
    assert {s['device_id'] for s in events[-1]['sources'] if s['tool'] == 'request_visual_analysis'} == {'phone001', 'phone002'}
    data = json.dumps(llm['bodies'][-1], ensure_ascii=False)
    assert 'phone001의 합성 관찰' in data and 'phone002의 합성 관찰' in data
    store.conn.close()


@pytest.mark.asyncio
async def test_semantic_current_reference_is_scoped_to_conversation(authorization: str, llm: dict) -> None:
    from .test_visual_queries import environment as query_environment
    from .test_agent_multistep import RespondingSocket
    store, queries, _ = await query_environment()
    store.set_online('phone001', 'synthetic')
    ws = RespondingSocket(store, queries, 'phone001', '현재 관찰')
    await queries.manager.register('phone001', ws)
    await queries.manager.mark_hello('phone001', ws)
    service, cid = agent.AgentService(asyncio.Lock(), queries), uuid4()
    llm['replies'] = ['첫 현장입니다.']
    first = await collect(service.events(store, AgentRequest(prompt='현장 상황을 설명해줘', conversation_id=cid), authorization))
    assert first[-1]['type'] == 'done'
    llm['meanings'] = [{'steps': ['current'], 'target_scope': 'context'}]
    llm['replies'] = ['다시 확인한 현장입니다.']
    second = await collect(service.events(store, AgentRequest(prompt='그 현장 좀 더 자세히 봐줘', conversation_id=cid), authorization))
    assert second[-1]['type'] == 'done' and len(ws.messages) == 2
    data = json.loads(llm['interpretation_bodies'][-1]['messages'][1]['content'])
    assert data['reference']['device_ids'] == ['phone001']
    llm['meanings'] = [{'steps': ['current'], 'target_scope': 'context'}]
    third = await collect(service.events(store, AgentRequest(prompt='그 현장 좀 봐줘', conversation_id=uuid4()), authorization))
    assert third[-1]['type'] == 'done' and third[-1]['clarification_required']
    assert len(ws.messages) == 2
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['1번 현장과 폰9에 사람 보이면 연락 부탁해', '폰9에 사람이 보이면 연락 부탁해'])
async def test_explicit_unknown_target_never_defaults_to_connected_devices(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'monitor_action': 'create', 'condition_text': '사람 존재', 'steps': ['monitor']}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()
    store.conn.close()


@pytest.mark.asyncio
async def test_meaning_clarification_does_not_execute(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    llm['meanings'] = [{'clarification': '어떤 상황이 발생하면 알려드릴까요?'}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt='뭔가 생기면 연락 부탁해'), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not llm['bodies'] and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_history_current_sms_uses_observations_in_order(authorization: str, llm: dict) -> None:
    from .test_agent import call
    from .test_visual_queries import environment as query_environment
    from .test_agent_multistep import RespondingSocket, seed
    from server.app.sms import SmsService
    store, queries, _ = await query_environment()
    store.set_online('phone001', 'synthetic')
    seed(store, '2026-10-29T11:00:00+09:00', '이전 관찰: 빈 복도')
    ws = RespondingSocket(store, queries, 'phone001', '현재 관찰: 복도에 사람 한 명')
    original = ws.send_text
    async def send(raw: str) -> None:
        if json.loads(raw)['type'] == 'sms_send':
            ws.messages.append(json.loads(raw))
        else:
            await original(raw)
    ws.send_text = send
    await queries.manager.register('phone001', ws)
    await queries.manager.mark_hello('phone001', ws, extensions={'sms_v1'})
    llm['meanings'] = [{'steps': ['history', 'current', 'sms'], 'sms_mode': 'immediate',
        'device_id': 'phone001', 'target_scope': 'explicit',
        'history_query': {'start_at': '2026-10-29T10:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': True}}]
    llm['replies'] = [[call('send_sms', json.dumps({'device_id': 'phone001', 'to': '010-0000-0000',
        'text': '이전에는 빈 복도였고 현재 사람이 보입니다.'}))], '확인 결과를 문자로 요청했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock(), queries, SmsService(queries.manager)).events(store,
        AgentRequest(prompt='1번 현장 지난 두 시간 기록과 지금을 비교한 결과를 010-0000-0000으로 문자 보내줘.'), authorization))
    assert events[-1]['type'] == 'done', events[-1]
    assert [m['type'] for m in ws.messages] == ['query', 'sms_send']
    assert ws.messages[-1]['payload']['text'].startswith('[AI 현장눈 알림] ')
    model_input = json.dumps(llm['bodies'][0], ensure_ascii=False)
    assert '이전 관찰: 빈 복도' in model_input and '현재 관찰: 복도에 사람 한 명' in model_input
    assert {s['tool'] for s in events[-1]['sources']} >= {'get_observation_history', 'get_event_history', 'request_visual_analysis', 'send_sms'}
    store.conn.close()


@pytest.mark.asyncio
async def test_history_reference_preserves_period_and_changes_explicit_device(authorization: str, llm: dict) -> None:
    from .test_agent_history_summary import seed
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    store.upsert_device('phone002', 'synthetic')
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone001',
        'history_query': {'start_at': '2026-10-29T10:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': True}}]
    llm['replies'] = ['이전 기록을 확인했습니다.']
    cid, service = uuid4(), agent.AgentService(asyncio.Lock(), sms_service=sms)
    first = await collect(service.events(store, AgentRequest(prompt='1번 현장 두 시간 전부터 변화 좀 알려줄래', conversation_id=cid), authorization))
    assert first[-1]['type'] == 'done'
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone002', 'use_previous_period': True}]
    llm['replies'] = ['2번 현장의 같은 기간 기록입니다.']
    second = await collect(service.events(store, AgentRequest(prompt='2번 현장도 같은 기간으로 알아봐줘', conversation_id=cid), authorization))
    histories = [s for s in second[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 2 and all(s['device_id'] == 'phone002' and s['start_at'] == '2026-10-29T10:00:00+09:00' and s['end_at'] == '2026-10-29T12:00:00+09:00' for s in histories)
    store.conn.close()


@pytest.mark.asyncio
async def test_extraction_format_is_corrected_once_without_dispatch(authorization: str, llm: dict) -> None:
    from server.app import analysis
    from zoneinfo import ZoneInfo
    llm['replies'] = ['{bad', json.dumps({'device_id': 'phone001', 'condition_text': '사람 존재', 'duration_seconds': 600})]
    async with analysis.new_client() as client:
        result = await agent._creation_arguments(client, 'phone001에서 앞으로 10분 동안 사람이 보이면 알려줘',
            'phone001', 'Asia/Seoul', datetime(2026, 10, 29, 12, tzinfo=ZoneInfo('Asia/Seoul')))
    assert result['duration_seconds'] == 600 and len(llm['bodies']) == 2
    assert 'INVALID_ARGUMENT' in llm['bodies'][-1]['messages'][-1]['content']


@pytest.mark.asyncio
async def test_native_missing_fields_reach_semantic_correction(authorization: str, llm: dict) -> None:
    from .test_agent import call
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'monitor_action': 'create', 'duration_seconds': 1800}]
    llm['replies'] = [[call('create_monitor_job', json.dumps({'device_id': 'phone001'}))],
        json.dumps({'device_id': 'phone001', 'condition_text': '사람 존재', 'duration_seconds': 1800}), '실제로 등록했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='30분 동안 사람이 보이면 알려줘'), authorization))
    assert events[-1]['type'] == 'done', events[-1]
    assert store.conn.execute('SELECT count(*) FROM monitor_jobs').fetchone()[0] == 1
    assert len(llm['interpretation_bodies']) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_plan_budget_caps_meaning_and_summary(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import config
    monkeypatch.setattr(config, 'AGENT_MAX_ITERATIONS', 2)
    from .test_agent import call
    llm['replies'] = [[call()]]
    llm['meanings'] = [{'steps': ['explain'], 'conceptual': True}]
    store, sms, ws = await environment()
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='감시가 하는 일을 쉽게 얘기해줘'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_LIMIT'
    assert len(llm['interpretation_bodies']) == 1 and len(llm['bodies']) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_literal_duration_overrides_mistaken_model_value(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'steps': ['monitor'], 'monitor_action': 'create', 'condition_text': '사람 존재', 'duration_seconds': 3600}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='30분 동안 사람 보이면 연락 부탁해'), authorization))
    assert events[-1]['type'] == 'done'
    row = store.conn.execute('SELECT * FROM monitor_jobs').fetchone()
    assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 1800
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('suffix', ['', '연락처는 "010-0000-0000"이야', '010-0000-0000과 010-1111-1111'])
async def test_semantic_sms_requires_one_current_unquoted_number(authorization: str, llm: dict, suffix: str) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'steps': ['monitor'], 'monitor_action': 'create', 'condition_text': '사람 존재', 'sms_mode': 'conditional'}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='사람 보이면 문자로 연락 부탁해. ' + suffix), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone() and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
async def test_semantic_registration_same_turn_does_not_duplicate(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    service, turn = agent.AgentService(asyncio.Lock(), sms_service=sms), uuid4()
    for _ in range(2):
        llm['meanings'] = [{'steps': ['monitor'], 'monitor_action': 'create', 'condition_text': '사람 존재'}]
        result = await collect(service.events(store, AgentRequest(prompt='사람 보이면 연락 부탁해', turn_id=turn), authorization))
        assert result[-1]['type'] == 'done'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_failed_current_plan_cannot_send_summary_sms(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from .test_visual_queries import environment as query_environment
    from server.app.sms import SmsService
    from server.app.queries import VisualAnalysisTool
    store, queries, ws = await query_environment()
    await queries.manager.mark_hello('phone001', ws, extensions={'sms_v1'})
    store.set_online('phone001', 'synthetic')
    async def failed(*args: object, **kwargs: object) -> dict:
        return {'device_id': 'phone001', 'request_id': str(uuid4()), 'status': 'failed', 'answer': None,
            'capture_timestamp': None, 'received_at': None, 'error_code': 'CAMERA_UNAVAILABLE'}
    monkeypatch.setattr(VisualAnalysisTool, 'request_visual_analysis', failed)
    llm['meanings'] = [{'steps': ['current', 'sms'], 'sms_mode': 'immediate'}]
    events = await collect(agent.AgentService(asyncio.Lock(), queries, SmsService(queries.manager)).events(store,
        AgentRequest(prompt='지금 현장 상황 좀 알아보고 010-0000-0000으로 문자 보내줘'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'LIVE_QUERY_NOT_EXECUTED'
    assert not ws.messages and not store.conn.execute('SELECT 1 FROM sms_requests').fetchone()
    store.conn.close()


@pytest.mark.asyncio
async def test_strong_registration_negation_overrides_model_write(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    llm['meanings'] = [{'steps': ['monitor'], 'monitor_action': 'create', 'condition_text': '사람 존재'}]
    result = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='감시 등록하지 마. 사람이 보이면 어떤 알림인지 얘기해 줘'), authorization))
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()
    assert result[-1]['type'] == 'error' and result[-1]['code'] == 'TOOL_NOT_ALLOWED'
    store.conn.close()


@pytest.mark.asyncio
async def test_duration_correction_is_not_treated_as_sms_negation(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    llm['meanings'] = [{'steps': ['monitor'], 'monitor_action': 'create', 'condition_text': '사람 존재',
        'duration_seconds': 1800, 'sms_mode': 'conditional'}]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store,
        AgentRequest(prompt='한 시간 말고 30분 동안 사람 보이면 010-0000-0000으로 문자 연락 부탁해'), authorization))
    assert events[-1]['type'] == 'done', events[-1]
    assert store.conn.execute('SELECT sms_action_json FROM monitor_jobs').fetchone()[0]
    assert not ws.messages
    store.conn.close()
