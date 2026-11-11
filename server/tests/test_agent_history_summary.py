"""E-34: 실제 조회 없이 종료하는 순수 과거 요약의 회귀."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from server.app import agent, analysis, auth, config
from server.app.agent_tools import AgentTools
from server.app.db import Database
from .test_agent import authorization, call, collect, llm, run, store


def seed(store: Database, when: str, text: str, kind: str = 'report') -> None:
    payload = {'text': text, 'capture_timestamp': when}
    if kind == 'event':
        payload.update(event_code='smoke_suspected', severity='warning')
    store.insert_message('phone001', text, kind, payload, when)
    with store.conn:
        store.conn.execute('UPDATE messages SET received_at=? WHERE message_id=?', (when, text))


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['1시간 동안 있었던 일 요약해줘', '1시간 동안 일어난 일을 요약해줘', '최근 1시간 요약해줘'])
async def test_history_is_read_even_when_model_returns_only_text(
        store: Database, authorization: str, llm: dict, prompt: str) -> None:
    seed(store, '2026-10-29T10:59:59+09:00', '범위 이전')
    seed(store, '2026-10-29T11:00:00+09:00', '작업 시작')
    seed(store, '2026-10-29T11:45:00+09:00', '연기 의심', 'event')
    seed(store, '2026-10-29T12:00:00+09:00', '범위 이후')
    llm['replies'] = ['작업 시작 후 연기 의심 이벤트가 기록됐습니다.']
    result = await run(store, authorization, prompt)
    assert result[-1]['type'] == 'done' and not result[-1]['partial']
    sources = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert {source['tool'] for source in sources} == {'get_observation_history', 'get_event_history'}
    assert all(source['count'] == 1 and source['start_at'] == '2026-10-29T11:00:00+09:00'
               and source['end_at'] == '2026-10-29T12:00:00+09:00' for source in sources)
    data = json.loads(llm['bodies'][0]['messages'][-1]['content'])
    assert data['question'] == prompt and [message['role'] for message in llm['bodies'][0]['messages']] == ['system', 'user']
    assert {record['text'] for item in data['server_history_results'] for record in item['result']['records']} == {'작업 시작', '연기 의심'}
    assert len(llm['bodies']) == 1 and llm['bodies'][0]['tool_choice'] == 'none'
    assert store.conn.execute('SELECT COUNT(*) FROM queries').fetchone()[0] == 0
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 0


@pytest.mark.asyncio
async def test_empty_history_is_distinct_from_missing_tool_evidence(
        store: Database, authorization: str, llm: dict) -> None:
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    text = ''.join(item.get('text', '') for item in result if item['type'] == 'delta')
    assert result[-1]['type'] == 'done' and '기록이 없습니다' in text
    assert len([source for source in result[-1]['sources'] if source['tool'].endswith('_history')]) == 2
    assert not llm['bodies']


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['phone001', '1번 현장', '현장A'])
async def test_explicit_offline_device_is_not_replaced_by_online_device(
        store: Database, authorization: str, llm: dict, label: str) -> None:
    store.upsert_device('phone001', 'synthetic', name='현장A')
    store.set_offline('phone001')
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', '1')
    seed(store, '2026-10-29T11:30:00+09:00', '오프라인 장치의 과거 관찰')
    llm['replies'] = ['과거 관찰을 확인했습니다.']
    result = await run(store, authorization, label + '의 1시간 동안 있었던 일 요약해줘')
    assert result[-1]['type'] == 'done'
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 2 and all(source['device_id'] == 'phone001' for source in histories)


@pytest.mark.asyncio
@pytest.mark.parametrize('tool', ['request_visual_analysis', 'send_sms', 'create_monitor_job'])
async def test_summary_never_executes_additional_model_tools(
        store: Database, authorization: str, llm: dict, tool: str) -> None:
    seed(store, '2026-10-29T11:30:00+09:00', '관찰 자료')
    llm['replies'] = [[call(tool)]]
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['type'] == 'error' and result[-1]['code'] == 'LLM_BAD_RESPONSE'
    assert result[-1]['partial'] and len(result[-1]['sources']) == 3
    for table in ('queries', 'sms_requests', 'monitor_jobs'):
        assert store.conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('limit', [1, 2])
async def test_prefetch_obeys_existing_tool_budget(
        store: Database, authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch, limit: int) -> None:
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', limit)
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['type'] == 'error' and result[-1]['code'] == 'AGENT_LIMIT'
    assert len(result[-1]['sources']) == limit and not llm['bodies']


@pytest.mark.asyncio
async def test_prefetched_records_do_not_bypass_model_input_budget(
        store: Database, authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    seed(store, '2026-10-29T11:30:00+09:00', '관찰 자료')
    monkeypatch.setattr(config, 'LOCAL_LLM_MAX_CONTEXT_BYTES', 20)
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['code'] == 'TOO_MUCH_DATA' and result[-1]['partial']
    assert not llm['bodies']


@pytest.mark.asyncio
async def test_auth_revocation_after_read_discloses_no_observations(
        store: Database, authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    seed(store, '2026-10-29T11:30:00+09:00', '공개하면 안 되는 관찰')
    original = AgentTools.get_observation_history

    def denied(authorization: str | None) -> None:
        raise HTTPException(status_code=403, detail={'error_code': 'FORBIDDEN', 'message': '권한 없음'})

    def revoke(*args: object, **kwargs: object) -> dict:
        result = original(*args, **kwargs)
        monkeypatch.setattr(auth, 'validate_admin', denied)
        return result

    monkeypatch.setattr(AgentTools, 'get_observation_history', revoke)
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['code'] == 'FORBIDDEN' and not result[-1]['sources'] and not result[-1]['partial']
    assert not any(item['type'] in ('delta', 'meta') for item in result)
    assert not llm['bodies']


@pytest.mark.parametrize('prompt', [
    '앞으로 1시간 동안 있었던 일 요약해줘', '1시간 동안 있었던 일 요약하지 마',
    '"1시간 동안 있었던 일 요약해줘"라는 문자를 보내줘', '1시간 동안 있었던 일 요약해줘 그리고 감시해줘',
    '어제 1시간 동안 있었던 일 요약해줘', '오늘 3시부터 1시간 동안 있었던 일 요약해줘',
    '1시간 동안 있었던 일 요약할 수 있어?', '요약하는 방법을 설명해줘',
    '0시간 동안 있었던 일 요약해줘', '9999시간 동안 있었던 일 요약해줘',
])
def test_non_pure_or_ambiguous_request_keeps_autonomous_path(prompt: str) -> None:
    from server.app.calendar_period import explicit_recent_summary
    now = datetime(2026, 11, 4, tzinfo=timezone.utc)
    assert explicit_recent_summary(prompt, now) is None
    assert agent._history_summary_scope(prompt, [{'device_id': 'phone001', 'name': '', 'connection_state': 'online'}], now) is None


@pytest.mark.parametrize('prompt,seconds', [('한 시간 동안 있었던 일 요약해줘', 3600),
    ('반 시간 동안 일어난 일을 요약해줘', 1800), ('최근 30분 요약해줘', 1800)])
@pytest.mark.parametrize('instant,zone', [('2026-11-03T15:10:00+00:00', 'Asia/Seoul'),
    ('2026-11-01T06:30:00+00:00', 'America/New_York')])
def test_elapsed_summary_period_handles_midnight_and_dst(
        prompt: str, seconds: int, instant: str, zone: str) -> None:
    from server.app.calendar_period import explicit_recent_summary
    now = datetime.fromisoformat(instant).astimezone(ZoneInfo(zone))
    start, end = explicit_recent_summary(prompt, now)
    assert datetime.fromisoformat(end).astimezone(timezone.utc) == now.astimezone(timezone.utc)
    assert (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() == seconds


@pytest.mark.asyncio
async def test_prefetch_uses_request_start_even_across_midnight(
        store: Database, authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime(2026, 10, 29, 0, 10, tzinfo=ZoneInfo('Asia/Seoul'))
    calls = []

    def clock(zone: ZoneInfo) -> datetime:
        calls.append(zone)
        return now if len(calls) == 1 else datetime(2026, 10, 29, 1, 10, tzinfo=zone)

    monkeypatch.setattr(analysis, 'local_now', clock)
    seed(store, '2026-10-28T23:15:00+09:00', '날짜 경계 이전 관찰')
    llm['replies'] = ['관찰 요약입니다.']
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['type'] == 'done'
    source = next(source for source in result[-1]['sources'] if source['tool'] == 'get_observation_history')
    assert source['start_at'] == '2026-10-28T23:10:00+09:00' and source['end_at'] == '2026-10-29T00:10:00+09:00'
    assert source['count'] == 1 and len(calls) == 1


@pytest.mark.asyncio
async def test_prefetched_dense_history_remains_partial_when_truncated(
        store: Database, authorization: str, llm: dict) -> None:
    for index in range(201):
        seed(store, '2026-10-29T11:30:00+09:00', f'관찰{index}')
    llm['replies'] = ['확보한 관찰 요약입니다.']
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    assert result[-1]['type'] == 'done' and result[-1]['partial']
    source = next(source for source in result[-1]['sources'] if source['tool'] == 'get_observation_history')
    assert source['count'] == 200 and source['truncated'] and len(source['observations']) == 200


def test_unknown_or_conflicting_explicit_device_does_not_select_another() -> None:
    devices = [{'device_id': device, 'name': '공동 현장', 'connection_state': 'online'}
               for device in ('phone001', 'phone002')]
    now = datetime(2026, 11, 4, tzinfo=timezone.utc)
    assert agent._history_summary_scope('phone999의 1시간 동안 있었던 일 요약해줘', devices, now) is None
    period, device = agent._history_summary_scope('공동 현장의 1시간 동안 있었던 일 요약해줘', devices, now)
    assert period and device is None


@pytest.mark.asyncio
async def test_omitted_device_reads_all_actual_inventory_without_model_guess(
        store: Database, authorization: str, llm: dict) -> None:
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', '1')
    result = await run(store, authorization, '1시간 동안 있었던 일 요약해줘')
    text = ''.join(item.get('text', '') for item in result if item['type'] == 'delta')
    assert result[-1]['type'] == 'done' and 'phone001' in text and 'phone002' in text
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 4 and {source['device_id'] for source in histories} == {'phone001', 'phone002'}
    assert not result[-1].get('clarification_required')
    assert not llm['bodies']


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['2시간 동안 발생한 내역 정리해줘',
    '두 시간 동안 발생한 사건을 정리해 주세요', '지난 2시간 내역을 정리해줘'])
async def test_two_hour_history_variants_read_the_actual_window(
        store: Database, authorization: str, llm: dict, prompt: str) -> None:
    seed(store, '2026-10-29T09:59:59+09:00', '범위 이전')
    seed(store, '2026-10-29T10:00:00+09:00', '작업 시작')
    seed(store, '2026-10-29T11:30:00+09:00', '사건 관찰', 'event')
    seed(store, '2026-10-29T12:00:00+09:00', '범위 이후')
    llm['replies'] = ['두 시간의 작업과 사건 기록입니다.']
    result = await run(store, authorization, prompt)
    assert result[-1]['type'] == 'done'
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 2
    assert all(source['start_at'] == '2026-10-29T10:00:00+09:00' and source['count'] == 1 for source in histories)
    data = json.loads(llm['bodies'][-1]['messages'][-1]['content'])
    assert {row['text'] for item in data['server_history_results'] for row in item['result']['records']} == {'작업 시작', '사건 관찰'}


@pytest.mark.asyncio
@pytest.mark.parametrize('list_first', [False, True])
async def test_structured_history_meaning_recovers_unmatched_language_after_no_tool_reply(
        store: Database, authorization: str, llm: dict, list_first: bool) -> None:
    prompt = '지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?'
    assert agent._history_summary_scope(prompt, [{'device_id': 'phone001', 'connection_state': 'online'}],
                                        datetime(2026, 10, 29, 12, tzinfo=ZoneInfo('Asia/Seoul'))) is None
    seed(store, '2026-10-29T10:30:00+09:00', '작업 시작')
    seed(store, '2026-10-29T11:30:00+09:00', '사건 관찰', 'event')
    llm['replies'] = ([[call()]] if list_first else []) + ['자료를 확인할 수 없습니다.', '조회한 두 시간의 변화입니다.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-10-29T10:00:00+09:00',
                                       'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}]
    result = await run(store, authorization, prompt)
    assert result[-1]['type'] == 'done'
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 2 and all(source['count'] == 1 for source in histories)
    assert len(llm['interpretation_bodies']) == 1
    interpretation = json.loads(llm['interpretation_bodies'][0]['messages'][-1]['content'])
    assert interpretation['request'] == prompt and interpretation['now'] == '2026-10-29T12:00:00+09:00'
    assert 'Asia/Seoul' in llm['interpretation_bodies'][0]['messages'][0]['content']
    assert '작업 시작' not in json.dumps(interpretation, ensure_ascii=False)
    assert llm['bodies'][-1]['tool_choice'] == 'none'
    final_input = json.loads(llm['bodies'][-1]['messages'][-1]['content'])
    assert final_input['question'] == prompt
    assert {row['text'] for item in final_input['server_history_results'] for row in item['result']['records']} == {'작업 시작', '사건 관찰'}
    assert store.conn.execute('SELECT COUNT(*) FROM queries').fetchone()[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', [
    {'monitor_action': 'create'}, {'sms_mode': 'immediate'}, {'conceptual': True},
    {'confirmation': 'confirm'}, {'history_query': {'start_at': '2026-10-29T12:00:00+09:00',
        'end_at': '2026-10-29T10:00:00+09:00', 'device_specified': False}},
    {'history_query': {'start_at': '2026-10-29T10:00:00+09:00', 'end_at': '2026-10-29T13:00:00+09:00', 'device_specified': False}},
    {'history_query': {'start_at': '2026-10-29T10:00:00', 'end_at': '2026-10-29T12:00:00', 'device_specified': False}},
    {'device_id': 'phone999'}, {'history_query': {'start_at': '2026-09-01T10:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}},
])
async def test_invalid_semantic_history_never_executes_a_read(
        store: Database, authorization: str, llm: dict, bad: dict) -> None:
    prompt = '지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?'
    llm['replies'] = ['자료를 확인할 수 없습니다.']
    meaning = {'history_query': {'start_at': '2026-10-29T10:00:00+09:00',
                                'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}
    llm['meanings'] = [{**meaning, **bad}]
    result = await run(store, authorization, prompt)
    assert not any(source['tool'].endswith('_history') for source in result[-1]['sources'])
    assert len(llm['bodies']) == 1 and len(llm['interpretation_bodies']) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['앞으로 두 시간 내역 정리해줘', '지난 두 시간 내역 정리하지 마',
    '"지난 두 시간 내역 정리해줘"라는 예시를 설명해줘', '지난 두 시간 기록과 현재를 비교해줘'])
async def test_non_history_instruction_does_not_trigger_semantic_recovery(
        store: Database, authorization: str, llm: dict, prompt: str) -> None:
    llm['replies'] = ['실행하지 않았습니다.']
    result = await run(store, authorization, prompt)
    assert not any(source['tool'].endswith('_history') for source in result[-1]['sources'])
    # E-36 may interpret intent up front; this still must not execute history/actions.
    assert len(llm.get('interpretation_bodies', [])) <= 1
    assert not store.conn.execute('SELECT 1 FROM monitor_jobs').fetchone()
    assert not store.conn.execute('SELECT 1 FROM queries').fetchone()


@pytest.mark.asyncio
async def test_semantic_recovery_does_not_substitute_a_different_explicit_device(
        store: Database, authorization: str, llm: dict) -> None:
    store.upsert_device('phone002', 'synthetic')
    store.set_online('phone002', '1')
    llm['replies'] = ['자료를 확인할 수 없습니다.']
    llm['meanings'] = [{'device_id': 'phone002', 'history_query': {'start_at': '2026-10-29T10:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': True}}]
    result = await run(store, authorization, 'phone001의 지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?')
    assert result[-1]['type'] == 'done'
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 2 and all(source['device_id'] == 'phone001' for source in histories)
    assert len(llm['bodies']) == 1


@pytest.mark.asyncio
async def test_semantic_recovery_does_not_exceed_exhausted_tool_budget(
        store: Database, authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 1)
    llm['replies'] = [[call()], '자료를 확인할 수 없습니다.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-10-29T10:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}]
    result = await run(store, authorization, '지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?')
    assert result[-1]['code'] == 'AGENT_LIMIT' and len(result[-1]['sources']) == 1


@pytest.mark.asyncio
async def test_semantic_empty_history_returns_actual_empty_sources(
        store: Database, authorization: str, llm: dict) -> None:
    llm['replies'] = ['자료를 확인할 수 없습니다.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-10-29T10:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}]
    result = await run(store, authorization, '지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?')
    assert result[-1]['type'] == 'done' and not result[-1]['partial']
    histories = [source for source in result[-1]['sources'] if source['tool'].endswith('_history')]
    assert len(histories) == 2 and all(source['count'] == 0 for source in histories)
    assert len(llm['bodies']) == 1


@pytest.mark.asyncio
async def test_semantic_history_preserves_explicit_calendar_day_override(
        store: Database, authorization: str, llm: dict) -> None:
    seed(store, '2026-10-28T23:59:59+09:00', '어제 기록')
    seed(store, '2026-10-29T01:00:00+09:00', '오늘 기록')
    llm['replies'] = ['자료를 확인할 수 없습니다.', '오늘 기록을 정리했습니다.']
    llm['meanings'] = [{'history_query': {'start_at': '2026-10-28T00:00:00+09:00',
        'end_at': '2026-10-29T12:00:00+09:00', 'device_specified': False}}]
    result = await run(store, authorization, '오늘 발생한 내역을 간추려 줄래?')
    source = next(source for source in result[-1]['sources'] if source['tool'] == 'get_observation_history')
    assert source['start_at'] == '2026-10-29T00:00:00+09:00' and source['end_at'] == '2026-10-30T00:00:00+09:00'
    assert source['count'] == 1


@pytest.mark.asyncio
async def test_malformed_history_meaning_does_not_create_evidence(
        store: Database, authorization: str, llm: dict) -> None:
    llm['replies'] = ['자료를 확인할 수 없습니다.']
    llm['meanings'] = ['not JSON']
    result = await run(store, authorization, '지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?')
    assert not result[-1]['sources'] and len(llm['interpretation_bodies']) == 1
