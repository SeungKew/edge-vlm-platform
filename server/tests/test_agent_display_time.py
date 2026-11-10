"""원본 시간대는 보존하고 답변 표시만 요청 시간대로 변환한다."""
from __future__ import annotations

import asyncio
import copy
import json

import pytest

from server.app import agent
from server.app.agent_monitor import AgentRequest
from .test_agent import authorization, llm, call, collect
from .test_visual_queries import environment
from .test_agent_multistep import RespondingSocket


@pytest.mark.parametrize('zone,expected', [('Asia/Seoul', '2026-11-09 09:30:00'),
                                         ('America/New_York', '2026-11-08 19:30:00')])
def test_live_and_partial_capture_times_are_local(zone: str, expected: str) -> None:
    source = {'tool': 'request_visual_analysis', 'device_id': 'phone001', 'request_id': 'synthetic',
              'status': 'completed', 'capture_timestamp': '2026-11-09T00:30:00Z',
              'received_at': '2026-11-09T00:30:01Z', 'error_code': None}
    original = copy.deepcopy(source)
    answer = agent._answer_core('관찰 결과', [source], timezone_name=zone)
    partial = agent._partial_answer([('request_visual_analysis', {**source, 'answer': '합성 자료'})],
                                    [source], '합성 중단', timezone_name=zone)
    for text in (answer, partial):
        assert expected in text and zone not in text
        assert 'T00:30:00Z' not in text
    assert source == original


@pytest.mark.parametrize('value', [None, 'bad', '2026-11-09T00:30:00'])
def test_missing_or_invalid_capture_is_not_assigned_a_timezone(value: str | None) -> None:
    assert agent._display_time(value, 'Asia/Seoul') == '미확인'


@pytest.mark.asyncio
async def test_api_uses_request_timezone_and_keeps_source_timestamps(authorization: str, llm: dict) -> None:
    store, queries, _ = await environment()
    socket = RespondingSocket(store, queries, 'phone001', '합성 관찰')
    await queries.manager.register('phone001', socket)
    await queries.manager.mark_hello('phone001', socket)
    llm['replies'] = [[call('request_visual_analysis', json.dumps({'device_id': 'phone001', 'prompt': '현장 확인'}))], '확인했습니다.']
    request = AgentRequest(prompt='phone001의 현재 상황을 확인해줘.', timezone='America/New_York')
    events = await collect(agent.AgentService(asyncio.Lock(), queries).events(store, request, authorization))
    assert events[-1]['type'] == 'done'
    capture = events[-1]['sources'][0]['capture_timestamp']
    assert capture and agent._display_time(capture, 'America/New_York') in ''.join(e.get('text', '') for e in events)
    assert capture not in ''.join(e.get('text', '') for e in events)
    store.conn.close()


@pytest.mark.parametrize('stamp,expected', [
    ('2026-11-01T05:30:00Z', '2026-11-01 01:30:00'),
    ('2026-11-01T06:30:00Z', '2026-11-01 01:30:00'),
])
def test_display_time_converts_dst_without_zone_label(stamp: str, expected: str) -> None:
    from server.app.display_time import format_local_time
    assert expected in format_local_time(stamp, 'America/New_York')


def test_embedded_iso_display_does_not_guess_naive_or_invalid_dates() -> None:
    from server.app.display_time import localize_iso_text
    text = '촬영 2026-11-09T03:00:00Z · 미지정 2026-11-09T03:00:00 · 오류 2026-02-30T03:00:00Z'
    rendered = localize_iso_text(text, 'Asia/Seoul')
    assert '촬영 2026-11-09 12:00:00' in rendered
    assert '미지정 2026-11-09T03:00:00' in rendered
    assert '오류 2026-02-30T03:00:00Z' in rendered
    assert '12:00:00' in localize_iso_text('촬영2026-11-09T03:00:00Z입니다', 'Asia/Seoul')
    assert '12:00:00' in localize_iso_text('관찰 2026-11-09T03:00Z', 'Asia/Seoul')


@pytest.mark.parametrize('zone,expected', [('Asia/Seoul', '2026-11-09 12:00:00'),
                                         ('America/New_York', '2026-11-08 22:00:00')])
@pytest.mark.parametrize('kind', ['write', 'list', 'alerts'])
def test_monitor_receipts_render_local_time_without_mutating_results(zone: str, expected: str, kind: str) -> None:
    from server.app.agent_monitor import MonitorContext, MonitorTools
    from server.app.db import Database
    store = Database(':memory:')
    tools = MonitorTools(store, None, '앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.'
                         if kind == 'write' else '감시 목록 보여줘.', MonitorContext(), 'synthetic', timezone_name=zone)
    stamp = '2026-11-09T03:00:00+00:00'
    row = {'job_id': 'synthetic', 'device_id': 'phone001', 'device': 'phone001', 'status': 'active',
           'condition': '사람 존재', 'condition_text': '사람 존재', 'mode': 'event_driven', 'expires_at': stamp}
    if kind == 'write':
        result = row
        tools.results.append(('create_monitor_job', row))
    elif kind == 'list':
        result = {'jobs': [row], 'count': 1, 'truncated': False}
        tools.results.append(('list_monitor_jobs', result))
    else:
        result = {'alerts': [{'job_id': 'synthetic', 'device_id': 'phone001', 'observed_at': stamp,
                              'evidence': '합성 관찰'}], 'unread_count': 1}
        tools.results.append(('list_monitor_alerts', result))
    before = copy.deepcopy(result)
    text = tools.answer('')
    assert expected in text and zone not in text and stamp not in text
    assert result == before
    if kind == 'write':
        assert expected in agent._answer_core('', [{'tool': 'create_monitor_job', **row}], timezone_name=zone)
    store.conn.close()


@pytest.mark.asyncio
async def test_direct_registration_uses_request_zone_for_expiry(authorization: str, llm: dict) -> None:
    from .test_sms import environment as sms_environment
    store, sms, ws = await sms_environment()
    store.set_online('phone001', 'synthetic')
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.', timezone='America/New_York'), authorization))
    assert events[-1]['type'] == 'done'
    stamp = events[-1]['sources'][0]['expires_at']
    text = ''.join(e.get('text', '') for e in events)
    assert agent._display_time(stamp, 'America/New_York') in text and 'America/New_York' not in text and stamp not in text
    assert store.conn.execute('SELECT expires_at FROM monitor_jobs').fetchone()[0] == stamp
    store.conn.close()


@pytest.mark.parametrize('zone,expected', [('Asia/Seoul', '2026-11-10 16:29:24'),
                                         ('America/New_York', '2026-11-10 02:29:24')])
def test_local_clock_display_omits_offset_and_zone(zone: str, expected: str) -> None:
    from server.app.display_time import format_local_time, localize_iso_text
    assert format_local_time('2026-11-10T07:29:24Z', zone) == expected
    assert localize_iso_text('촬영 2026-11-10 16:29:24 +0900 (Asia/Seoul)', zone) == '촬영 ' + expected
