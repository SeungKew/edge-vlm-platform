"""현장을 생략한 과거 조회는 오프라인 포함 등록 현장 전체를 읽는다."""
from __future__ import annotations

import asyncio
import json

import pytest

from server.app import agent
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from .test_agent import authorization, llm, collect, store, call
from .test_agent_history_summary import seed


@pytest.mark.asyncio
@pytest.mark.parametrize('path', ['direct', 'semantic', 'legacy', 'native'])
@pytest.mark.parametrize('second_online', [False, True])
async def test_omitted_history_target_reads_every_registered_field(authorization: str, llm: dict, store: Database,
        path: str, second_online: bool) -> None:
    store.upsert_device('phone002', 'synthetic')
    if second_online:
        store.set_online('phone002', 'synthetic')
    seed(store, '2026-10-29T11:00:00+09:00', '1번 현장 관찰')
    for kind in ('report', 'event'):
        payload = {'text': '2번 현장 ' + kind}
        if kind == 'event':
            payload.update(event_code='smoke_suspected', severity='warning')
        store.insert_message('phone002', 'offline-' + kind, kind, payload, '2026-10-29T11:30:00+09:00')
    with store.conn:
        store.conn.execute("UPDATE messages SET received_at='2026-10-29T11:30:00+09:00' WHERE device_id='phone002'")
    prompt = '1시간 동안 있었던 일 요약해줘' if path == 'direct' else '지난 1시간 동안 어떤 변화가 있었어?'
    meaning = {'history_query': {'start_at': '2026-10-29T11:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}
    if path == 'semantic':
        llm['meanings'] = [{**meaning, 'steps': ['history']}]
        llm['replies'] = ['모든 현장의 자료로 설명합니다.']
    elif path == 'legacy':
        llm['meanings'] = [meaning]
        llm['replies'] = ['대상을 지정해 주세요.', '모든 현장 자료입니다.']
    elif path == 'native':
        llm['replies'] = [[call('get_observation_history', json.dumps({'device_id': 'phone001',
            'start_at': '2026-10-29T11:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00'}))], '모든 현장 자료입니다.']
    else:
        llm['replies'] = ['모든 현장 자료입니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required'), events[-1]
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert {s['device_id'] for s in histories} == {'phone001', 'phone002'}
    assert len(histories) == (2 if path == 'native' else 4)
    assert all(s['start_at'] == '2026-10-29T11:00:00+09:00' and s['end_at'] == '2026-10-29T12:00:00+09:00' for s in histories)
    data = json.dumps(llm['bodies'][-1], ensure_ascii=False)
    assert '1번 현장 관찰' in data and '2번 현장 report' in data
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['지난 1시간 동안 1번 현장에서 어떤 변화가 있었어?',
    '지난 1시간 동안 폰9에서 어떤 변화가 있었어?', '공동 현장에서 지난 1시간 어떤 변화가 있었어?'])
async def test_explicit_target_is_not_widened(authorization: str, llm: dict, store: Database, prompt: str) -> None:
    store.upsert_device('phone001', 'synthetic', name='공동 현장')
    store.upsert_device('phone002', 'synthetic', name='공동 현장')
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone001', 'history_query': {
        'start_at': '2026-10-29T11:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': True}}]
    llm['replies'] = ['확인한 현장 기록입니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    if '1번' in prompt:
        assert len(histories) == 2 and all(s['device_id'] == 'phone001' for s in histories)
    else:
        assert events[-1]['clarification_required'] and not histories


@pytest.mark.asyncio
async def test_omitted_target_does_not_accept_one_device_guessed_by_model(authorization: str, llm: dict, store: Database) -> None:
    store.upsert_device('phone002', 'synthetic')
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone001', 'history_query': {
        'start_at': '2026-10-29T11:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}]
    llm['replies'] = ['전체 현장을 조회했습니다.']
    result = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='지난 1시간 동안 어떤 변화가 있었어?'), authorization))
    assert {s['device_id'] for s in result[-1]['sources'] if s['tool'].endswith('_history')} == {'phone001', 'phone002'}


@pytest.mark.asyncio
async def test_empty_history_reads_every_field_without_summary_model(authorization: str, llm: dict, store: Database) -> None:
    store.upsert_device('phone002', 'synthetic')
    result = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='1시간 동안 있었던 일 요약해줘'), authorization))
    assert result[-1]['type'] == 'done' and not result[-1]['partial'] and not result[-1].get('clarification_required')
    histories = [s for s in result[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 4 and all(s['count'] == 0 for s in histories)
    assert not llm['bodies']


@pytest.mark.asyncio
@pytest.mark.parametrize('path', ['direct', 'native'])
async def test_all_field_tool_limit_returns_partial_actual_records(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    from server.app import config
    store.upsert_device('phone002', 'synthetic')
    seed(store, '2026-10-29T11:30:00+09:00', '확보한 첫 현장 관찰')
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 2 if path == 'direct' else 1)
    if path == 'native':
        llm['replies'] = [[call('get_observation_history', json.dumps({'device_id': 'phone001',
            'start_at': '2026-10-29T11:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00'}))]]
    prompt = '1시간 동안 있었던 일 요약해줘' if path == 'direct' else '지난 1시간 동안 어떤 변화가 있었어?'
    result = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert result[-1]['type'] == 'error' and result[-1]['code'] == 'AGENT_LIMIT' and result[-1]['partial']
    assert '확보한 첫 현장 관찰' in ''.join(item.get('text', '') for item in result)
    assert not any(s.get('device_id') == 'phone002' for s in result[-1]['sources'])


@pytest.mark.asyncio
async def test_native_second_field_failure_preserves_first_and_is_partial(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.agent_tools import AgentTools, ToolError
    store.upsert_device('phone002', 'synthetic')
    seed(store, '2026-10-29T11:30:00+09:00', '첫 현장의 실제 자료')
    original = AgentTools.get_observation_history
    def fetch(self: AgentTools, **kwargs: object) -> dict:
        if kwargs['device_id'] == 'phone002':
            raise ToolError('TOOL_UNAVAILABLE', '합성 조회 실패')
        return original(self, **kwargs)
    monkeypatch.setattr(AgentTools, 'get_observation_history', fetch)
    llm['replies'] = [[call('get_observation_history', json.dumps({'device_id': 'phone001',
        'start_at': '2026-10-29T11:00:00+09:00', 'end_at': '2026-10-29T12:00:00+09:00'}))]]
    result = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='지난 1시간 동안 어떤 변화가 있었어?'), authorization))
    assert result[-1]['type'] == 'error' and result[-1]['partial']
    assert result[-1]['sources'][0]['device_id'] == 'phone001'
    assert '첫 현장의 실제 자료' in ''.join(item.get('text', '') for item in result)
