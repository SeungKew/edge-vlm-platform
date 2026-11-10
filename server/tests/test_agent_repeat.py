"""직전 사용자 질의 한 건의 세션별 반복. 실제 장치/LLM/SMS를 사용하지 않는다."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from uuid import uuid4

import pytest

from server.app import agent, analysis, auth, config
from server.app.agent_monitor import AgentRequest
from server.app.db import Database
from server.app.monitor_jobs import MonitorCreate, MonitorService
from .test_agent import authorization, llm, call, collect
from .test_sms import environment, result


async def ask(service: agent.AgentService, store: Database, authorization: str, llm: dict,
              prompt: str, cid: object, turn: object = None, replies: list | None = None) -> list[dict]:
    llm['replies'] = replies if replies is not None else [[call()], '확인했습니다.']
    return await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid, turn_id=turn), authorization))


@pytest.mark.asyncio
@pytest.mark.parametrize('repeat', ['다시 해줘', '다시 해', '다시해줘.', '다시 해 주세요', '다시 해봐', '다시 해 봐', '다시해봐.', '다시 해봐줘', '다시 해보세요'])
async def test_repeat_uses_original_prompt_and_can_repeat_again(authorization: str, llm: dict, repeat: str) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    original = '등록된 장치 목록을 보여줘.'
    await ask(service, store, authorization, llm, original, cid)
    for prompt in [repeat, '다시 해']:
        events = await ask(service, store, authorization, llm, prompt, cid)
        assert events[-1]['type'] == 'done'
        assert llm['bodies'][-2]['messages'][1]['content'] == original
    assert service._monitor_context(authorization, cid).last_prompt == original
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('scope', ['new-conversation', 'new-session', 'expired', 'no-conversation'])
async def test_repeat_without_accessible_previous_prompt_does_not_call_model(authorization: str, llm: dict, scope: str) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    await ask(service, store, authorization, llm, '등록 장치 목록을 보여줘.', cid)
    if scope == 'new-conversation':
        cid = uuid4()
    elif scope == 'new-session':
        authorization = 'Bearer ' + auth.login(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)
    elif scope == 'expired':
        service._monitor_context(authorization, cid).touched = time.monotonic() - 1801
    else:
        cid = None
    before = len(llm['bodies'])
    events = await ask(service, store, authorization, llm, '다시 해줘', cid)
    assert events[-1]['type'] == 'done' and not events[-1]['sources']
    assert '이전 질의가 없습니다' in ''.join(e.get('text', '') for e in events)
    assert len(llm['bodies']) == before and not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['다시 하지 마', '"다시 해줘"는 무슨 뜻이야?', '다시 해줘. 이번엔 phone002로', '감시를 다시 시작해줘', '다시 해보지 마', '"다시 해봐"는 무슨 뜻이야?', '다시 해봐. 이번엔 phone002로'])
async def test_repeat_only_expands_standalone_commands(authorization: str, llm: dict, prompt: str) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    await ask(service, store, authorization, llm, '등록된 장치를 보여줘.', cid)
    await ask(service, store, authorization, llm, prompt, cid)
    assert llm['bodies'][-2]['messages'][1]['content'] == prompt
    store.conn.close()


@pytest.mark.asyncio
async def test_new_prompt_replaces_previous_and_memory_is_bounded(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    for prompt in ['등록 장치 목록', '현재 등록 장치는 몇 대?', '다시 해줘']:
        await ask(service, store, authorization, llm, prompt, cid)
    assert llm['bodies'][-2]['messages'][1]['content'] == '현재 등록 장치는 몇 대?'
    for _ in range(129):
        service._monitor_context(authorization, uuid4())
    assert len(service.monitor_contexts) == 128
    assert service._monitor_context(authorization, cid).last_prompt is None
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('sent', [True, False])
async def test_repeated_sms_keeps_ledger_guards(authorization: str, llm: dict, sent: bool) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock(), sms_service=sms), uuid4()
    body = {'device_id': 'phone001', 'to': '010-0000-0000', 'text': '합성 알림'}
    prompt = 'phone001로 010-0000-0000에 "합성 알림" 문자를 보내줘.'
    def replies() -> list:
        return [[call('send_sms', json.dumps(body))], '처리했습니다.']
    await ask(service, store, authorization, llm, prompt, cid, replies=replies())
    if sent:
        sms.record_result(store, 'phone001', result(ws.messages[0]))
    else:
        sms.disconnect(store, 'phone001')
    turn = uuid4()
    events = await ask(service, store, authorization, llm, '다시 해줘', cid, turn, replies())
    assert len(ws.messages) == (2 if sent else 1)
    if sent:
        assert events[-1]['type'] == 'done'
        await ask(service, store, authorization, llm, '다시 해줘', cid, turn, replies())
        assert len(ws.messages) == 2
    else:
        assert 'SMS_UNRESOLVED' in json.dumps(llm['bodies'])
    store.conn.close()


@pytest.mark.asyncio
async def test_relative_history_repeat_uses_new_request_time(authorization: str, llm: dict,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from .test_agent_history_summary import seed
    store, sms, ws = await environment()
    store.set_online('phone001', 'synthetic')
    seed(store, '2026-10-29T11:30:00+09:00', '첫 관찰')
    seed(store, '2026-10-29T12:30:00+09:00', '다음 관찰')
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    results = []
    for hour, prompt in [(12, '최근 1시간 동안 일어난 일을 요약해줘'), (13, '다시 해줘')]:
        monkeypatch.setattr(analysis, 'local_now', lambda tz: datetime(2026, 10, 29, hour, tzinfo=tz))
        events = await ask(service, store, authorization, llm, prompt, cid, replies=['합성 요약'])
        assert events[-1]['type'] == 'done'
        source = next(s for s in events[-1]['sources'] if s['tool'] == 'get_observation_history')
        results.append(source)
    assert results[0]['start_at'] == '2026-10-29T11:00:00+09:00'
    assert results[1]['start_at'] == '2026-10-29T12:00:00+09:00'
    assert results[0]['observations'][0]['id'] != results[1]['observations'][0]['id']
    store.conn.close()


@pytest.mark.asyncio
async def test_repeat_monitor_create_is_new_turn_but_retry_is_idempotent(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    service, cid, turn = agent.AgentService(asyncio.Lock()), uuid4(), uuid4()
    values = {'device_id': 'phone001', 'condition_text': '사람이 존재함', 'duration_seconds': 600}
    for prompt, tid in [('phone001에서 앞으로 10분 동안 사람이 나타나면 알려줘', uuid4()),
                        ('다시 해줘', turn), ('다시 해줘', turn)]:
        events = await ask(service, store, authorization, llm, prompt, cid, tid,
                           [[call('create_monitor_job', json.dumps(values))], '등록했습니다.'])
        assert events[-1]['type'] == 'done'
    assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs').fetchone()[0] == 2
    store.conn.close()


@pytest.mark.asyncio
async def test_repeat_delete_request_still_requires_confirmation(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    jobs = MonitorService(store)
    jobs.create(MonitorCreate(device_id='phone001', condition_text='사람 존재', mode='event_driven', duration_seconds=600), 'initial', authorization)
    for prompt in ['phone001의 모든 감시를 삭제해줘', '다시 해줘']:
        events = await ask(service, store, authorization, llm, prompt, cid,
                           replies=[[call('delete_monitor_jobs')], '삭제했습니다.'])
        assert events[-1]['type'] == 'done'
        assert store.conn.execute('SELECT COUNT(*) FROM monitor_jobs WHERE deleted_at IS NOT NULL').fetchone()[0] == 0
        assert '삭제할까요' in ''.join(e.get('text', '') for e in events)
    store.conn.close()


def test_repeat_api_reuses_conversation_without_changing_input(setup: dict, llm: dict) -> None:
    from .test_analysis import events
    cid = str(uuid4())
    original = '등록된 장치 목록을 보여줘.'
    for prompt in [original, '다시 해줘', '다시 해', '다시 해봐']:
        llm['replies'] = [[call()], '조회했습니다.']
        response = setup['client'].post('/api/v1/agent', headers=setup['headers'],
                                        json={'prompt': prompt, 'conversation_id': cid, 'turn_id': str(uuid4())})
        assert events(response)[-1]['type'] == 'done'
        assert llm['bodies'][-2]['messages'][1]['content'] == original


@pytest.mark.asyncio
async def test_camera_failure_then_explicit_repeat_creates_fresh_query(authorization: str, llm: dict) -> None:
    from server.app.db import utcnow_iso
    from .test_agent_multistep import RespondingSocket
    from .test_visual_queries import environment as visual_environment, Socket

    store, queries, _ = await visual_environment()
    store.set_online('phone001', 'synthetic')

    class FailingCamera(Socket):
        async def send_text(self, raw: str) -> None:
            await super().send_text(raw)
            rid = self.messages[-1]['request_id']
            assert store.finish_query(rid, 'failed', None, 'CAMERA_UNAVAILABLE')
            queries.record_result('phone001', rid, {'status': 'error', 'error_code': 'CAMERA_UNAVAILABLE',
                'error_message': '카메라 프레임을 취득할 수 없습니다.'}, utcnow_iso())

    failed = FailingCamera()
    await queries.manager.register('phone001', failed)
    await queries.manager.mark_hello('phone001', failed)
    service, cid = agent.AgentService(asyncio.Lock(), queries), uuid4()
    original = '현재 뭐가 보여?'
    def replies() -> list:
        return ['합성 답변']
    first = await ask(service, store, authorization, llm, original, cid, replies=replies())
    assert first[-1]['partial']
    assert len(failed.messages) == 1
    old_id = failed.messages[0]['request_id']
    assert store.get_query(old_id)['status'] == 'failed'
    assert store.get_query(old_id)['error_code'] == 'CAMERA_UNAVAILABLE'

    succeeded = RespondingSocket(store, queries, 'phone001', '새 프레임에서 작업자 1명', capture=utcnow_iso())
    await queries.manager.register('phone001', succeeded)
    await queries.manager.mark_hello('phone001', succeeded)
    second = await ask(service, store, authorization, llm, '다시 해봐', cid, replies=replies())
    assert second[-1]['type'] == 'done' and not second[-1]['partial']
    assert len(succeeded.messages) == 1
    new_id = succeeded.messages[0]['request_id']
    assert new_id != old_id
    assert succeeded.messages[0]['payload']['capture_mode'] == 'fresh_frame'
    assert store.get_query(new_id)['status'] == 'completed'
    assert store.get_query(old_id)['status'] == 'failed'
    assert next(s for s in second[-1]['sources'] if s['tool'] == 'request_visual_analysis')['request_id'] == new_id
    assert service._monitor_context(authorization, cid).last_prompt == original
    store.conn.close()
