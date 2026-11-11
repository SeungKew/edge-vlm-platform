"""진행 중인 로컬 오늘의 달력 경계는 미래 조회 지시와 구분한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from server.app import agent, analysis
from server.app.agent_monitor import AgentRequest
from server.app.calendar_period import explicit_calendar_day
from server.app.db import Database
from .test_agent import authorization, llm, store, collect
from .test_agent_history_summary import seed


@pytest.mark.asyncio
@pytest.mark.parametrize('zone,instant', [('Asia/Seoul', '2026-11-11T01:00:00+00:00'),
    ('America/New_York', '2026-11-01T17:00:00+00:00')])
async def test_today_observed_contents_reads_reports_for_all_registered_devices(authorization: str, llm: dict,
        store: Database, monkeypatch: pytest.MonkeyPatch, zone: str, instant: str) -> None:
    now = datetime.fromisoformat(instant)
    monkeypatch.setattr(analysis, 'local_now', lambda tz: now.astimezone(tz))
    start, end = explicit_calendar_day('오늘', now.astimezone(ZoneInfo(zone)))
    seed(store, (datetime.fromisoformat(start) - timedelta(seconds=1)).isoformat(), '전날 제외')
    seed(store, start, '오늘 첫 관찰')
    seed(store, end, '다음날 제외')
    store.upsert_device('phone002', 'synthetic')
    store.insert_message('phone002', 'offline-report', 'report', {'text': '오프라인 장치 오늘 관찰'}, now.isoformat())
    with store.conn:
        store.conn.execute("UPDATE messages SET received_at=? WHERE message_id='offline-report'", (now.isoformat(),))
    llm['meanings'] = [{'steps': ['history'], 'history_query': {'start_at': start, 'end_at': end, 'device_specified': False}}]
    llm['replies'] = ['현재까지 받은 오늘 관찰을 정리했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='오늘 관찰한 내용을 요약해줘', timezone=zone), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required'), events[-1]
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 2 and all(s['tool'] == 'get_observation_history' and s['count'] == 1 for s in histories)
    assert all(s['start_at'] == start and s['end_at'] == end for s in histories)
    inputs = json.dumps(llm['bodies'][-1], ensure_ascii=False)
    assert '오늘 첫 관찰' in inputs and '오프라인 장치 오늘 관찰' in inputs
    assert '전날 제외' not in inputs and '다음날 제외' not in inputs
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()


@pytest.mark.asyncio
@pytest.mark.parametrize('model_end', ['2026-11-11T00:00:00+09:00', '2026-11-12T00:00:00+09:00'])
async def test_semantic_today_uses_server_calendar_even_when_model_range_differs(authorization: str, llm: dict,
        store: Database, monkeypatch: pytest.MonkeyPatch, model_end: str) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-11T09:00:00+09:00', '실제 오늘 관찰')
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone001', 'history_query': {
        'start_at': '2026-11-10T00:00:00+09:00', 'end_at': model_end, 'device_specified': True}}]
    llm['replies'] = ['오늘의 실제 관찰을 바탕으로 설명합니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='오늘 1번 현장에서 무슨 일이 있었는지 간추려줄래'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1].get('clarification_required'), events[-1]
    histories = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 2 and all(s['start_at'] == '2026-11-11T00:00:00+09:00' and s['end_at'] == '2026-11-12T00:00:00+09:00' for s in histories)
    assert '실제 오늘 관찰' in json.dumps(llm['bodies'][-1], ensure_ascii=False)


@pytest.mark.asyncio
async def test_today_calendar_can_be_reused_for_same_period(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    store.upsert_device('phone002', 'synthetic')
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    first = await collect(service.events(store, AgentRequest(prompt='1번 현장의 오늘 관찰한 내용을 요약해줘', conversation_id=cid), authorization))
    assert first[-1]['type'] == 'done'
    llm['meanings'] = [{'steps': ['history'], 'device_id': 'phone002', 'use_previous_period': True}]
    llm['replies'] = ['같은 기간의 기록을 확인했습니다.']
    second = await collect(service.events(store, AgentRequest(prompt='2번 현장도 같은 기간으로 알아봐줘', conversation_id=cid), authorization))
    assert second[-1]['type'] == 'done' and not second[-1].get('clarification_required'), second[-1]
    histories = [s for s in second[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(histories) == 2 and all(s['device_id'] == 'phone002' and s['end_at'] == '2026-11-12T00:00:00+09:00' for s in histories)


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['지난 두 시간의 변화가 궁금해', '오늘 오후 관찰한 내용 좀 정리해줘'])
async def test_other_future_ranges_are_still_clarified(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, prompt: str) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    llm['meanings'] = [{'steps': ['history'], 'history_query': {
        'start_at': '2026-11-11T09:00:00+09:00', 'end_at': '2026-11-11T15:00:00+09:00', 'device_specified': False}}]
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and events[-1]['clarification_required']
    assert not any(s['tool'].endswith('_history') for s in events[-1]['sources'])
    assert not llm['bodies'] and not store.conn.execute('SELECT 1 FROM queries').fetchone()


@pytest.mark.asyncio
async def test_empty_today_observations_are_normal_without_model(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='오늘 관찰한 내용을 요약해줘'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial'] and not events[-1].get('clarification_required')
    assert all(s['count'] == 0 for s in events[-1]['sources'] if s['tool'].endswith('_history'))
    assert not llm['bodies'] and not llm.get('interpretation_bodies')


@pytest.mark.parametrize('prompt', ['"오늘 관찰한 내용을 요약해줘"라는 예시를 설명해줘',
    '오늘 관찰한 내용을 요약하지 마', '오늘 오후 관찰한 내용을 요약해줘',
    '오늘 관찰한 내용을 요약해줘 그리고 문자 보내줘'])
def test_observed_content_scope_does_not_expand_other_requests(prompt: str) -> None:
    assert agent.calendar_report_scope(prompt, [], datetime.fromisoformat('2026-11-11T10:00:00+09:00')) is None
