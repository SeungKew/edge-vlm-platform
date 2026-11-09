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
        assert expected in text and zone in text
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
    assert capture and 'America/New_York' in ''.join(e.get('text', '') for e in events)
    assert capture not in ''.join(e.get('text', '') for e in events)
    store.conn.close()
