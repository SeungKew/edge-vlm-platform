"""하루 관찰보고의 특이사항 요청은 실제 보고를 먼저 읽고 요약한다."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from server.app import agent, analysis
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from .test_agent import authorization, llm, collect, store, call
from .test_agent_history_summary import seed


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['어제 발생한 관찰보고 중에 특이사항 있어?',
    '어제 관찰 보고 중 특이한 내용이 있나요?', '어제 관찰기록 요약해줘', '어제 보고서 정리해줘'])
async def test_report_summary_reads_reports_before_model(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, prompt: str) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-10T10:00:00+09:00', '어제 합성 관찰')
    seed(store, '2026-11-11T00:00:00+09:00', '오늘 범위외 보고')
    store.upsert_device('phone002', 'synthetic')
    store.insert_message('phone002', 'offline-report', 'report', {'text': '오프라인장치 어제 관찰'}, '2026-11-10T11:00:00+09:00')
    with store.conn:
        store.conn.execute("UPDATE messages SET received_at=? WHERE message_id='offline-report'", ('2026-11-10T11:00:00+09:00',))
    llm['replies'] = ['관찰 보고를 바탕으로 정리한 특이사항입니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial']
    sources = [s for s in events[-1]['sources'] if s['tool'].endswith('_history')]
    assert len(sources) == 2 and all(s['tool'] == 'get_observation_history' and s['count'] == 1 for s in sources)
    assert all(s['start_at'] == '2026-11-10T00:00:00+09:00' and s['end_at'] == '2026-11-11T00:00:00+09:00' for s in sources)
    assert len(llm['bodies']) == 1 and llm['bodies'][0]['tool_choice'] == 'none'
    inputs = json.dumps(llm['bodies'][0], ensure_ascii=False)
    assert '어제 합성 관찰' in inputs and '오프라인장치 어제 관찰' in inputs and '오늘 범위외 보고' not in inputs
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()


@pytest.mark.asyncio
async def test_empty_reports_are_normal_without_model(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 관찰보고 중에 특이사항 있어?'), authorization))
    assert events[-1]['type'] == 'done' and not events[-1]['partial'] and not llm['bodies']


@pytest.mark.asyncio
@pytest.mark.parametrize('arguments', [None, {}, []])
async def test_bad_native_arguments_do_not_crash_agent(authorization: str, llm: dict, store: Database, arguments: object) -> None:
    llm['replies'] = [[call('get_devices', arguments)], '조회 기능의 원리를 설명합니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='조회 기능의 원리가 뭐야?'), authorization))
    assert events[-1]['type'] == 'done'
    result = json.loads(llm['bodies'][1]['messages'][-1]['content'])
    assert result['error']['code'] == 'INVALID_ARGUMENT'
    assert not events[-1]['sources']


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', [
    {'id': 'bad', 'type': 'function', 'function': None},
    {'id': None, 'type': 'function', 'function': {'name': 'get_devices', 'arguments': '{}'}},
    {'id': 'bad', 'type': 'function', 'function': {'name': ['invalid'], 'arguments': '{}'}},
])
async def test_bad_native_call_structure_is_explicit_error(authorization: str, llm: dict, store: Database, bad: dict) -> None:
    llm['replies'] = [[bad]]
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='조회 기능의 원리가 뭐야?'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'LLM_BAD_RESPONSE'
    assert events[-1]['message'] != 'Agent 응답을 처리할 수 없습니다.'
    assert not events[-1]['sources']


@pytest.mark.asyncio
async def test_empty_model_choices_are_explicit_error(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    original = analysis.new_client

    def empty_client() -> object:
        client = original()
        client.chat.completions.create = AsyncMock(return_value=SimpleNamespace(choices=[]))
        return client

    monkeypatch.setattr(analysis, 'new_client', empty_client)
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='조회 기능의 원리가 뭐야?'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['message'] != 'Agent 응답을 처리할 수 없습니다.'
    assert events[-1]['code'] == 'LLM_BAD_RESPONSE'


@pytest.mark.parametrize('prompt', ['"어제 관찰보고 요약해줘"라는 예시를 설명해줘', '어제 오전 관찰보고 특이사항 있어?',
    '어제 관찰보고 요약하지 마', '어제 관찰보고 요약해줘 그리고 문자를 보내줘'])
def test_report_scope_preserves_other_intents(prompt: str) -> None:
    assert agent.calendar_report_scope(prompt, [], datetime.fromisoformat('2026-11-11T10:00:00+09:00')) is None


@pytest.mark.asyncio
async def test_named_offline_report_target_is_preserved(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    store.upsert_device('phone002', 'synthetic')
    llm['status'] = 503
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='현장 2번의 어제 관찰보고 중에 특이사항 있어?'), authorization))
    assert events[-1]['type'] == 'done'
    assert {s['device_id'] for s in events[-1]['sources'] if s['tool'].endswith('_history')} == {'phone002'}


@pytest.mark.asyncio
@pytest.mark.parametrize('empty', [True, False])
async def test_bad_report_summary_preserves_observations_with_specific_error(authorization: str, llm: dict, store: Database,
        monkeypatch: pytest.MonkeyPatch, empty: bool) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 11, 11, 10, tzinfo=tz))
    seed(store, '2026-11-10T10:00:00+09:00', '보존해야 할 관찰 보고')
    original = analysis.new_client

    def malformed_client() -> object:
        client = original()
        response = SimpleNamespace(choices=[] if empty else [SimpleNamespace(message=None, finish_reason='stop')])
        client.chat.completions.create = AsyncMock(return_value=response)
        return client

    monkeypatch.setattr(analysis, 'new_client', malformed_client)
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='어제 발생한 관찰보고 중에 특이사항 있어?'), authorization))
    assert events[-1]['code'] == 'LLM_BAD_RESPONSE' and events[-1]['partial']
    assert events[-1]['message'] != 'Agent 응답을 처리할 수 없습니다.'
    assert '보존해야 할 관찰 보고' in ''.join(e.get('text', '') for e in events)
