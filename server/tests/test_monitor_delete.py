"""E-24 owner-scoped list removal, with server-bound confirmation snapshots."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from server.app import agent, config
from server.app.agent_monitor import AgentRequest, MonitorContext, intent
from server.app.agent_tools import ToolError
from server.app.db import Database
from server.app.monitor_jobs import MonitorCreate, MonitorService
from .test_agent import authorization, store, llm, call, collect
from .test_agent_monitor import args, tools


@pytest.mark.parametrize('prompt', ['등록된 모든 감시 목록을 지워줘', '만료된 감시 목록을 지워'])
def test_delete_utterances_are_not_read_or_cancel(prompt: str) -> None:
    assert intent(prompt) == 'delete'


@pytest.mark.parametrize('expired_only', [False, True])
def test_confirmed_removal_uses_snapshot_and_scope(store: Database, authorization: str, expired_only: bool) -> None:
    jobs = MonitorService(store)
    old = tools(store, authorization).execute('create_monitor_job', args())
    active = tools(store, authorization).execute('create_monitor_job', args())
    with store.conn:
        store.conn.execute('UPDATE monitor_jobs SET expires_at=? WHERE job_id=?',
            ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), old['job_id']))
    context = MonitorContext()
    prompt = '만료된 감시 목록을 지워' if expired_only else '등록된 모든 감시 목록을 지워줘'
    preview = tools(store, authorization, prompt, context).execute('delete_monitor_jobs', {})
    assert preview['operation'] == 'preview' and preview['count'] == (1 if expired_only else 2)
    assert len(jobs.list(authorization)) == 2
    added = tools(store, authorization).execute('create_monitor_job', args())
    if expired_only:
        with store.conn:
            store.conn.execute('UPDATE monitor_jobs SET expires_at=? WHERE job_id=?',
                ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), added['job_id']))
    result = tools(store, authorization, '네, 삭제해줘', context).execute('delete_monitor_jobs', {})
    assert result['operation'] == 'deleted' and result['count'] == (1 if expired_only else 2)
    remaining = {r['job_id'] for r in jobs.list(authorization)}
    assert remaining == ({active['job_id'], added['job_id']} if expired_only else {added['job_id']})
    with pytest.raises(HTTPException) as missing:
        jobs.get(old['job_id'], authorization)
    assert missing.value.status_code == 404
    if not expired_only:
        row = store.conn.execute('SELECT status,next_run_at,deleted_at FROM monitor_jobs WHERE job_id=?', (active['job_id'],)).fetchone()
        assert row['status'] == 'cancelled' and row['next_run_at'] is None and row['deleted_at']


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['등록된 모든 감시 목록을 지워줘', '만료된 감시 목록을 지워'])
async def test_native_deletion_is_called_after_lookup_and_confirmation(store: Database, authorization: str, llm: dict, prompt: str) -> None:
    created = tools(store, authorization).execute('create_monitor_job', args())
    if '만료' in prompt:
        with store.conn:
            store.conn.execute('UPDATE monitor_jobs SET expires_at=?', ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    llm['replies'] = [[call('get_devices')], [call('delete_monitor_jobs', '{}', 'preview')], '목록을 삭제했습니다.']
    preview = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
    assert len(MonitorService(store).list(authorization)) == 1
    assert preview[-1]['sources'][-1]['operation'] == 'preview'
    text = ''.join(event.get('text', '') for event in preview if event['type'] == 'delta')
    assert '삭제할까요' in text and '삭제했습니다' not in text
    assert llm['bodies'][0]['tool_choice']['function']['name'] == 'delete_monitor_jobs'
    assert llm['bodies'][1]['tool_choice']['function']['name'] == 'delete_monitor_jobs'
    llm['replies'] = [[call('delete_monitor_jobs', '{}', 'remove')], '완료']
    done = await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert done[-1]['type'] == 'done' and done[-1]['sources'][0]['operation'] == 'deleted'
    assert done[-1]['sources'][0]['count'] == 1
    assert MonitorService(store).list(authorization) == []
    assert store.conn.execute('SELECT deleted_at FROM monitor_jobs WHERE job_id=?', (created['job_id'],)).fetchone()[0]


@pytest.mark.parametrize('reply', ['아니', '네, 모두 취소해줘', '네, 삭제하지 마', '네, 지우지 마',
    '그래, 삭제하지 마', '그래, 지우지 마', '응, 모두 취소해줘', '좋아요, 삭제는 안 해'])
def test_delete_confirmation_cannot_be_replaced_by_negation_or_cancel(store: Database, authorization: str, reply: str) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    context = MonitorContext()
    tools(store, authorization, '등록된 모든 감시 목록을 지워줘', context).execute('delete_monitor_jobs', {})
    with pytest.raises(ToolError):
        tools(store, authorization, reply, context).execute('delete_monitor_jobs', {})
    assert len(MonitorService(store).list(authorization)) == 1


@pytest.mark.parametrize('reply', ['그래, 지워', '그래 지워', '그래', '그래요, 삭제해 주세요', '응, 지워줘', '좋아요, 삭제해줘'])
def test_natural_delete_agreement_applies_only_pending_expired_snapshot(store: Database, authorization: str, reply: str) -> None:
    expired = tools(store, authorization).execute('create_monitor_job', args())
    active = tools(store, authorization).execute('create_monitor_job', args())
    with store.conn:
        store.conn.execute('UPDATE monitor_jobs SET expires_at=? WHERE job_id=?',
            ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), expired['job_id']))
    context = MonitorContext()
    preview = tools(store, authorization, '만료된 감시 목록 지워줘', context).execute('delete_monitor_jobs', {})
    assert preview['count'] == 1
    result = tools(store, authorization, reply, context).execute('delete_monitor_jobs', {})
    assert result['operation'] == 'deleted' and result['count'] == 1
    assert [row['job_id'] for row in MonitorService(store).list(authorization)] == [active['job_id']]
    with pytest.raises(ToolError):
        tools(store, authorization, reply, MonitorContext()).execute('delete_monitor_jobs', {})


@pytest.mark.asyncio
async def test_exact_reported_confirmation_runs_native_deletion(store: Database, authorization: str, llm: dict) -> None:
    created = tools(store, authorization).execute('create_monitor_job', args())
    with store.conn:
        store.conn.execute('UPDATE monitor_jobs SET expires_at=?', ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    llm['replies'] = [[call('delete_monitor_jobs')], '확인해 주세요.']
    await collect(service.events(store, AgentRequest(prompt='만료된 감시 목록 지워줘', conversation_id=cid), authorization))
    llm['replies'] = [[call('delete_monitor_jobs')], '완료했습니다.']
    result = await collect(service.events(store, AgentRequest(prompt='그래, 지워', conversation_id=cid), authorization))
    assert result[-1]['type'] == 'done' and result[-1]['sources'][0]['operation'] == 'deleted'
    assert store.conn.execute('SELECT deleted_at FROM monitor_jobs WHERE job_id=?', (created['job_id'],)).fetchone()[0]
    assert llm['bodies'][-2]['tool_choice']['function']['name'] == 'delete_monitor_jobs'


def test_confirmation_has_time_and_conversation_bounds(store: Database, authorization: str) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    context = MonitorContext()
    tools(store, authorization, '모든 감시 목록을 지워줘', context).execute('delete_monitor_jobs', {})
    with pytest.raises(ToolError):
        tools(store, authorization, '네, 삭제해줘', MonitorContext()).execute('delete_monitor_jobs', {})
    context.pending_delete['expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with pytest.raises(ToolError) as error:
        tools(store, authorization, '네, 삭제해줘', context).execute('delete_monitor_jobs', {})
    assert error.value.code == 'CONFIRMATION_EXPIRED'
    assert len(MonitorService(store).list(authorization)) == 1


def test_agreement_with_changed_scope_requires_new_preview(store: Database, authorization: str) -> None:
    expired = tools(store, authorization).execute('create_monitor_job', args())
    tools(store, authorization).execute('create_monitor_job', args())
    with store.conn:
        store.conn.execute('UPDATE monitor_jobs SET expires_at=? WHERE job_id=?',
            ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), expired['job_id']))
    context = MonitorContext()
    tools(store, authorization, '만료된 감시 목록 지워줘', context).execute('delete_monitor_jobs', {})
    result = tools(store, authorization, '그래, 모든 감시를 지워', context).execute('delete_monitor_jobs', {})
    assert result['operation'] == 'preview' and result['count'] == 2
    assert len(MonitorService(store).list(authorization)) == 2


def test_owner_scope_and_atomic_missing_target(store: Database, authorization: str) -> None:
    first = tools(store, authorization).execute('create_monitor_job', args())
    second = tools(store, authorization).execute('create_monitor_job', args())
    with store.conn:
        store.conn.execute("UPDATE monitor_jobs SET owner_id='other-admin' WHERE job_id=?", (second['job_id'],))
    jobs = MonitorService(store)
    assert jobs.prepare_delete(authorization, scope='all')['job_ids'] == (first['job_id'],)
    with pytest.raises(HTTPException):
        jobs.delete_many((first['job_id'], second['job_id']), authorization, scope='all')
    assert jobs.get(first['job_id'], authorization)['status'] == 'active'
    with pytest.raises(HTTPException):
        jobs.delete_many((first['job_id'], str(uuid4())), authorization, scope='all')
    assert jobs.get(first['job_id'], authorization)['status'] == 'active'


def test_device_scope_and_revalidation(store: Database, authorization: str) -> None:
    store.upsert_device('phone002', 'synthetic')
    first = tools(store, authorization).execute('create_monitor_job', args())
    second, _ = MonitorService(store).create(MonitorCreate(
        **args(device_id='phone002', mode='event_driven')), str(uuid4()), authorization)
    jobs = MonitorService(store)
    plan = jobs.prepare_delete(authorization, scope='all', device_id='phone001')
    assert plan['job_ids'] == (first['job_id'],)
    with pytest.raises(HTTPException):
        jobs.delete_many((second['job_id'],), authorization, scope='all', device_id='phone001')
    with pytest.raises(HTTPException):
        jobs.delete_many((first['job_id'],), authorization, scope='expired')
    assert len(jobs.list(authorization)) == 2


@pytest.mark.parametrize('prompt', ['감시 목록을 지우지 마', '모든 감시 삭제 안 해',
    '만료되지 않은 감시 목록을 지워', '만료된 감시를 제외하고 모두 지워',
    '만료된 감시와 실행 중 감시를 모두 지워', '모든 감시 목록을 지우는 방법을 설명해줘'])
def test_ambiguous_or_negative_scope_cannot_remove(store: Database, authorization: str, prompt: str) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    with pytest.raises(ToolError):
        tools(store, authorization, prompt).execute('delete_monitor_jobs', {})
    assert len(MonitorService(store).list(authorization)) == 1


def test_deleted_registration_key_never_recreates_and_repeat_is_idempotent(store: Database, authorization: str) -> None:
    jobs = MonitorService(store)
    request, key = MonitorCreate(**args(mode='event_driven')), str(uuid4())
    row, _ = jobs.create(request, key, authorization)
    assert jobs.delete_many((row['job_id'],), authorization, scope='all')['count'] == 1
    assert jobs.delete_many((row['job_id'],), authorization, scope='all')['count'] == 0
    with pytest.raises(HTTPException) as conflict:
        jobs.create(request, key, authorization)
    assert conflict.value.status_code == 409
    with pytest.raises(HTTPException):
        jobs.transition(row['job_id'], 'active', authorization)
    assert jobs.list(authorization) == []


def test_preview_limit_never_silently_deletes_a_page(store: Database, authorization: str) -> None:
    jobs = MonitorService(store)
    request = MonitorCreate(**args(mode='event_driven'))
    for _ in range(1001):
        jobs.create(request, str(uuid4()), authorization)
    with pytest.raises(HTTPException) as error:
        jobs.prepare_delete(authorization, scope='all')
    assert error.value.status_code == 422
    assert store.conn.execute('SELECT count(*) FROM monitor_jobs WHERE deleted_at IS NOT NULL').fetchone()[0] == 0


def test_invalid_auth_model_arguments_and_missing_scope_cannot_remove(store: Database, authorization: str) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    for prompt, values in [('모든 감시를 지워', {'confirmed': True}), ('감시를 지워', {})]:
        with pytest.raises(ToolError):
            tools(store, authorization, prompt).execute('delete_monitor_jobs', values)
    with pytest.raises(ToolError):
        tools(store, 'Bearer invalid', '모든 감시를 지워').execute('delete_monitor_jobs', {})
    assert len(MonitorService(store).list(authorization)) == 1


def test_delete_transaction_rolls_back_on_failure(store: Database, authorization: str) -> None:
    import sqlite3
    jobs = MonitorService(store)
    first = tools(store, authorization).execute('create_monitor_job', args())
    second = tools(store, authorization).execute('create_monitor_job', args())
    store.conn.execute("CREATE TRIGGER fail_delete BEFORE UPDATE OF deleted_at ON monitor_jobs"
                       " WHEN NEW.deleted_at IS NOT NULL BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    store.conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        jobs.delete_many((first['job_id'], second['job_id']), authorization, scope='all')
    assert all(row['status'] == 'active' for row in jobs.list(authorization))
    assert len(jobs.list(authorization)) == 2


@pytest.mark.asyncio
async def test_delete_preserves_evidence_and_blocks_late_evaluation(store: Database, authorization: str) -> None:
    from server.app.monitor_evaluator import ConditionEvaluator, Observation
    from server.app.monitor_alerts import MonitorAlerts
    row = tools(store, authorization).execute('create_monitor_job', args(condition_text='person_count >= 1', confirmations=1))
    evaluator = ConditionEvaluator(store, llm_lock=asyncio.Lock())
    obs = Observation(observation_id=str(uuid4()), device_id='phone001', observed_at=datetime.now(timezone.utc),
                      text='synthetic person', person_count=1)
    result = await evaluator.evaluate(row['job_id'], obs, authorization)
    assert result.applied and result.should_alert
    with store.conn:
        store.conn.execute('INSERT INTO monitor_alerts(alert_id,job_id,run_id,created_at) VALUES(?,?,?,?)',
            (str(uuid4()), row['job_id'], result.run_id, datetime.now(timezone.utc).isoformat()))
    jobs = MonitorService(store)
    jobs.delete_many((row['job_id'],), authorization, scope='all')
    late = Observation(observation_id=str(uuid4()), device_id='phone001', observed_at=datetime.now(timezone.utc),
                       text='synthetic person', person_count=1)
    assert not (await evaluator.evaluate(row['job_id'], late, authorization)).applied
    assert len(MonitorAlerts(store).list(authorization)['alerts']) == 1
    assert store.conn.execute('SELECT count(*) FROM monitor_runs').fetchone()[0] == 1


def test_restart_and_migration_keep_hidden_job_and_registration_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, 'REQUIRE_ADMIN_AUTH', False)
    path = str(tmp_path / 'deleted.db')
    first = Database(path)
    first.upsert_device('phone001', 'synthetic')
    request, key = MonitorCreate(**args(mode='event_driven')), str(uuid4())
    row, _ = MonitorService(first).create(request, key, None)
    first.conn.execute('ALTER TABLE monitor_jobs DROP COLUMN deleted_at')
    first.conn.commit()
    first.conn.close()
    reopened = Database(path)
    assert len(MonitorService(reopened).list(None)) == 1
    MonitorService(reopened).delete_many((row['job_id'],), None, scope='all')
    reopened.conn.close()
    restarted = Database(path)
    restarted.reset_for_startup()
    try:
        assert MonitorService(restarted).list(None) == []
        with pytest.raises(HTTPException):
            MonitorService(restarted).create(request, key, None)
    finally:
        restarted.conn.close()


@pytest.mark.asyncio
async def test_deleted_periodic_job_has_no_new_dispatch(store: Database, authorization: str) -> None:
    from server.app.connections import ConnectionManager
    from server.app.monitor_periodic import PeriodicMonitor
    from server.app.queries import QueryService
    jobs = MonitorService(store)
    row, _ = jobs.create(MonitorCreate(**args(mode='periodic_query', interval_seconds=60)), str(uuid4()), authorization)
    old_generation = store.conn.execute('SELECT evaluation_generation FROM monitor_jobs WHERE job_id=?', (row['job_id'],)).fetchone()[0]
    jobs.delete_many((row['job_id'],), authorization, scope='all')
    periodic = PeriodicMonitor(store, QueryService(ConnectionManager()), asyncio.Lock())
    await periodic.tick()
    assert not periodic.tasks
    assert store.conn.execute('SELECT count(*) FROM queries').fetchone()[0] == 0
    updated = store.conn.execute('SELECT next_run_at,evaluation_generation FROM monitor_jobs WHERE job_id=?', (row['job_id'],)).fetchone()
    assert updated['next_run_at'] is None and updated['evaluation_generation'] > old_generation


def test_device_scoped_list_delete_previews_and_confirms(store: Database, authorization: str) -> None:
    created = tools(store, authorization).execute('create_monitor_job', args())
    context = MonitorContext()
    preview = tools(store, authorization, '감시목록에 있는 phone001 감시는 삭제해줘', context).execute('delete_monitor_jobs', {})
    assert preview['operation'] == 'preview' and preview['count'] == 1
    assert preview['device_id'] == 'phone001'
    assert len(MonitorService(store).list(authorization)) == 1
    result = tools(store, authorization, '네, 삭제해줘', context).execute('delete_monitor_jobs', {})
    assert result['operation'] == 'deleted' and result['count'] == 1
    assert MonitorService(store).list(authorization) == []
    assert created['job_id']


@pytest.mark.asyncio
async def test_native_device_scoped_delete_previews_then_confirms(
        store: Database, authorization: str, llm: dict) -> None:
    created = tools(store, authorization).execute('create_monitor_job', args())
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    llm['replies'] = [[call('delete_monitor_jobs', '{}', 'preview')], '목록을 삭제했습니다.']
    preview = await collect(service.events(store, AgentRequest(
        prompt='감시목록에 있는 phone001 감시는 삭제해줘', conversation_id=cid), authorization))
    text = ''.join(event.get('text', '') for event in preview if event['type'] == 'delta')
    assert 'phone001의 모든 감시 1건' in text and '삭제할까요' in text
    assert '삭제했습니다' not in text
    assert llm['bodies'][0]['tool_choice']['function']['name'] == 'delete_monitor_jobs'
    assert len(MonitorService(store).list(authorization)) == 1
    llm['replies'] = [[call('delete_monitor_jobs', '{}', 'remove')], '완료']
    done = await collect(service.events(store, AgentRequest(
        prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert done[-1]['type'] == 'done' and done[-1]['sources'][0]['operation'] == 'deleted'
    assert MonitorService(store).list(authorization) == []
    assert created['job_id']


@pytest.mark.asyncio
async def test_delete_preview_finishes_without_repeating_tool_until_timeout(
        store: Database, authorization: str, llm: dict) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    llm['replies'] = [[call('list_monitor_jobs', '{}', 'list')],
                      [call('delete_monitor_jobs', '{}', 'preview')],
                      [call('delete_monitor_jobs', '{}', 'again')], '완료']
    events = await collect(agent.AgentService(asyncio.Lock()).events(
        store, AgentRequest(prompt='감시목록에 있는 phone001 감시는 삭제해'), authorization))
    text = ''.join(event.get('text', '') for event in events if event['type'] == 'delta')
    assert 'phone001의 모든 감시 1건' in text and '삭제할까요' in text
    assert len(llm['bodies']) == 2
    assert [source['tool'] for source in events[-1]['sources']] == ['list_monitor_jobs', 'delete_monitor_jobs']


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt,expired_only', [
    ('감시목록에 모든 감시 지워', False), ('만료된 모든 감시 목록 지워', True),
    ('감시목록에 있는 phone001 감시는 삭제해줘', False),
])
async def test_delete_recovers_when_model_stops_after_list(store: Database, authorization: str, llm: dict,
        prompt: str, expired_only: bool) -> None:
    item = tools(store, authorization).execute('create_monitor_job', args())
    if expired_only:
        with store.conn:
            store.conn.execute('UPDATE monitor_jobs SET expires_at=? WHERE job_id=?',
                ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), item['job_id']))
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    llm['replies'] = [[call('list_monitor_jobs')], '감시 목록을 확인했습니다.']
    preview = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
    assert preview[-1]['type'] == 'done'
    assert [source['tool'] for source in preview[-1]['sources']] == ['list_monitor_jobs', 'delete_monitor_jobs']
    assert preview[-1]['sources'][-1]['operation'] == 'preview'
    assert len(llm['bodies']) == 2
    assert len(MonitorService(store).list(authorization)) == 1
    added = tools(store, authorization).execute('create_monitor_job', args())
    llm['replies'] = [[call('list_monitor_jobs')], '삭제했습니다.']
    done = await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert done[-1]['type'] == 'done'
    assert done[-1]['sources'][-1]['operation'] == 'deleted'
    assert {row['job_id'] for row in MonitorService(store).list(authorization)} == {added['job_id']}


@pytest.mark.asyncio
async def test_delete_list_stop_empty_result_is_not_fake_success(store: Database, authorization: str, llm: dict) -> None:
    llm['replies'] = [[call('list_monitor_jobs')], '모든 감시를 삭제했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='감시목록에 모든 감시 지워'), authorization))
    assert events[-1]['type'] == 'done'
    assert events[-1]['sources'][-1]['operation'] == 'empty'
    assert events[-1]['sources'][-1]['count'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ['감시 목록 보여줘', '감시목록에서 취소된 모든 감시 지워', '네, 삭제해줘'])
async def test_delete_recovery_cannot_expand_unapproved_scope(store: Database, authorization: str, llm: dict, prompt: str) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    llm['replies'] = [[call('list_monitor_jobs')], '삭제했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=prompt), authorization))
    assert len(MonitorService(store).list(authorization)) == 1
    assert not any(source.get('operation') == 'deleted' for source in events[-1]['sources'])


@pytest.mark.asyncio
async def test_delete_recovery_obeys_tool_call_limit(store: Database, authorization: str, llm: dict,
        monkeypatch: pytest.MonkeyPatch) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    monkeypatch.setattr(config, 'AGENT_MAX_TOOL_CALLS', 1)
    llm['replies'] = [[call('list_monitor_jobs')], '삭제했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='감시목록에 모든 감시 지워'), authorization))
    assert events[-1]['type'] == 'error' and events[-1]['code'] == 'AGENT_LIMIT'
    assert len(MonitorService(store).list(authorization)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('invalid_confirmation', ['expired', 'new_conversation'])
async def test_delete_recovery_rechecks_confirmation(store: Database, authorization: str, llm: dict,
        invalid_confirmation: str) -> None:
    item = tools(store, authorization).execute('create_monitor_job', args())
    service, cid = agent.AgentService(asyncio.Lock()), uuid4()
    llm['replies'] = [[call('delete_monitor_jobs')]]
    await collect(service.events(store, AgentRequest(prompt='모든 감시 지워', conversation_id=cid), authorization))
    if invalid_confirmation == 'expired':
        context = service._monitor_context(authorization, cid)
        context.pending_delete['expires_at'] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    else:
        cid = uuid4()
    llm['replies'] = [[call('list_monitor_jobs')], '삭제했습니다.']
    events = await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert events[-1]['type'] == 'error'
    assert events[-1]['code'] == ('CONFIRMATION_EXPIRED' if invalid_confirmation == 'expired' else 'MONITOR_CLARIFY')
    assert MonitorService(store).get(item['job_id'], authorization)['status'] == 'active'
    assert len(MonitorService(store).list(authorization)) == 1


@pytest.mark.asyncio
async def test_delete_recovery_requires_real_list_result(store: Database, authorization: str, llm: dict) -> None:
    tools(store, authorization).execute('create_monitor_job', args())
    llm['replies'] = ['삭제했습니다.']
    events = await collect(agent.AgentService(asyncio.Lock()).events(store,
        AgentRequest(prompt='모든 감시 지워'), authorization))
    assert events[-1]['code'] == 'MONITOR_CHANGE_NOT_EXECUTED'
    assert events[-1]['sources'] == []
    assert len(MonitorService(store).list(authorization)) == 1
