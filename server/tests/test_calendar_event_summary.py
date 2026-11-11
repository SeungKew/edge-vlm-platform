"""오늘/어제 이벤트는 저장된 전체 이력에서 확인하며 0건도 정상 응답한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from server.app import agent, analysis
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from .test_agent import authorization, llm, collect, store
from .test_agent_history_summary import seed


@pytest.mark.asyncio
@pytest.mark.parametrize('reports', [False, True])
async def test_yesterday_empty_events_are_normal_without_model(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, reports: bool) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    if reports:
        seed(store, '2026-11-10T16:00:00+09:00', '합성 관찰 보고')
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘.'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert {s['tool'] for s in histories} == {'get_observation_history', 'get_event_history'}
    assert all(s['start_at'] == '2026-11-10T00:00:00+09:00' and s['end_at'] == '2026-11-11T00:00:00+09:00' for s in histories)
    assert next(s['count'] for s in histories if s['tool'] == 'get_event_history') == 0
    assert not llm['bodies']
    assert 'Agent 응답을 처리할 수 없습니다' not in ''.join(e.get('text', '') for e in events)


@pytest.mark.asyncio
async def test_offline_device_event_is_included_and_boundary_is_half_open(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    store.upsert_device('phone002', 'synthetic')
    for device, stamp, name in [('phone002', '2026-11-10T00:00:00+09:00', '어제 오프라인장치 이벤트'),
        ('phone001', '2026-11-11T00:00:00+09:00', '오늘 경계 이벤트')]:
        store.insert_message(device, name, 'event', {'text': name, 'event_code': 'smoke_suspected', 'severity': 'warning'}, stamp)
        with store.conn:
            store.conn.execute('UPDATE messages SET received_at=? WHERE message_id=?', (stamp, name))
    llm['replies'] = ['어제 등록된 연기 의심 이벤트가 있습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘.'), authorization))
    assert events[-1]['type'] == 'done'
    histories = [s for s in events[-1]['sources'] if s['tool'] == 'get_event_history']
    assert {s['device_id']: s['count'] for s in histories} == {'phone001': 0, 'phone002': 1}
    assert len(llm['bodies']) == 1 and llm['bodies'][0]['tool_choice'] == 'none'
    inputs = json.dumps(llm['bodies'][0], ensure_ascii=False)
    assert '어제 오프라인장치 이벤트' in inputs and '오늘 경계 이벤트' not in inputs


@pytest.mark.parametrize('prompt', ['"어제 발생한 중요 이벤트를 알려줘"는 무슨 뜻이야?',
    '어제 발생한 중요 이벤트를 알려주지 마', '어제 오전에 발생한 중요 이벤트를 알려줘',
    '어제 발생한 중요 이벤트를 알려줘 그리고 문자를 보내줘'])
def test_calendar_event_scope_does_not_expand_other_instructions(prompt: str) -> None:
    now = datetime.fromisoformat('2026-11-11T10:00:00+09:00')
    assert agent.calendar_event_scope(prompt, [], now) is None


@pytest.mark.parametrize('prefix', ['폰2에서 ', '현장 2번의 ', 'phone002 '])
@pytest.mark.asyncio
async def test_explicit_offline_target_not_replaced(prefix: str, authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    store.upsert_device('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt=prefix + '어제 발생한 중요 이벤트를 알려줘.'), authorization))
    assert events[-1]['type'] == 'done'
    assert {s['device_id'] for s in events[-1]['sources'] if s['tool'].endswith('_history')} == {'phone002'}


@pytest.mark.asyncio
async def test_ambiguous_name_asks_before_history_read(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    store.upsert_device('phone001', 'synthetic', name='정문')
    store.upsert_device('phone002', 'synthetic', name='정문')
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='정문에서 어제 발생한 중요 이벤트를 알려줘'), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not any(s['tool'].endswith('_history') for s in events[-1]['sources'])


@pytest.mark.asyncio
async def test_calendar_day_uses_request_zone_across_dst(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 2, 10, tzinfo=tz))
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘', timezone='America/New_York'), authorization))
    source = next(s for s in events[-1]['sources'] if s['tool'] == 'get_event_history')
    assert source['start_at'] == '2026-11-01T00:00:00-04:00'
    assert source['end_at'] == '2026-11-02T00:00:00-05:00'
    assert events[-1]['type'] == 'done' and not llm['bodies']


@pytest.mark.asyncio
async def test_day_read_keeps_tool_budget(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import config
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 2)
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_LIMIT'
    assert not any(s['tool'].endswith('_history') for s in events[-1]['sources'])


@pytest.mark.asyncio
async def test_auth_revocation_after_event_read_discloses_no_records(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    from server.app import auth
    from server.app.agent_tools import AgentTools
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-10T10:00:00+09:00', '보호된 이벤트', 'event')
    original = AgentTools.get_event_history

    def denied(authorization: str | None) -> None:
        raise HTTPException(status_code=403, detail={'error_code': 'FORBIDDEN', 'message': '권한 없음'})

    def revoke(*args: object, **kwargs: object) -> dict:
        result = original(*args, **kwargs)
        monkeypatch.setattr(auth, 'validate_admin', denied)
        return result

    monkeypatch.setattr(AgentTools, 'get_event_history', revoke)
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘'), authorization))
    assert events[-1]['code'] == 'FORBIDDEN' and not events[-1]['sources'] and not events[-1]['partial']
    assert not any(e['type'] in ('meta', 'delta') for e in events)


@pytest.mark.asyncio
async def test_model_cannot_call_new_tools_during_event_summary(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from .test_agent import call
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-10T10:00:00+09:00', '보존된 이벤트', 'event')
    llm['replies'] = [[call('request_visual_analysis')]]
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 중요 이벤트를 알려줘'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'LLM_BAD_RESPONSE' and events[-1]['partial']
    assert '보존된 이벤트' in ''.join(e.get('text', '') for e in events)
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()
