"""알림 읽음 여부와 무관한 이력 삭제, 원장/감시 작업 보존."""
from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from server.app.agent import AgentService
from server.app.agent_monitor import AgentRequest
from server.app.monitor_alerts import MonitorAlerts
from .test_agent import llm, collect
from .test_monitor_alerts import seed


def test_delete_all_read_states_retains_jobs_runs_and_rows(setup: dict) -> None:
    ids = seed(setup, 3)
    auth = setup['headers']['Authorization']
    service = MonitorAlerts(setup['main'].db)
    service.read(ids[0], auth)
    plan = service.prepare_delete(auth)
    assert (plan['count'], plan['read_count'], plan['unread_count']) == (3, 1, 2)
    deleted = service.delete_many(plan['alert_ids'], auth)
    assert deleted['count'] == 3
    assert service.list(auth, unread_only=False)['alerts'] == []
    assert service.list(auth)['unread_count'] == 0
    conn = setup['main'].db.conn
    assert conn.execute('SELECT count(*) FROM monitor_alerts').fetchone()[0] == 3
    assert conn.execute('SELECT count(*) FROM monitor_runs').fetchone()[0] == 3
    assert conn.execute("SELECT count(*) FROM monitor_jobs WHERE status='active' AND deleted_at IS NULL").fetchone()[0] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('confirmation', ['네, 삭제해줘', '그래, 전부 지워'])
async def test_natural_delete_requires_confirmation_and_keeps_new_alert(setup: dict, llm: dict, confirmation: str) -> None:
    ids = seed(setup, 3)
    store, auth = setup['main'].db, setup['headers']['Authorization']
    alerts = MonitorAlerts(store)
    alerts.read(ids[0], auth)
    agent, cid = AgentService(asyncio.Lock()), uuid4()
    llm['status'] = 503
    events = await collect(agent.events(store, AgentRequest(prompt='최근 감시 알림 내역을 다 삭제헤줘.', conversation_id=cid), auth))
    assert events[-1]['type'] == 'done'
    assert len(alerts.list(auth)['alerts']) == 3
    assert '확인' in ''.join(e.get('text', '') for e in events)
    new = seed(setup, 1)[0]
    turn = uuid4()
    for _ in range(2):
        events = await collect(agent.events(store, AgentRequest(prompt=confirmation, conversation_id=cid, turn_id=turn), auth))
        assert events[-1]['type'] == 'done'
        assert events[-1]['sources'][0]['tool'] == 'delete_monitor_alerts'
        assert events[-1]['sources'][0]['count'] == 3
    assert [r['alert_id'] for r in alerts.list(auth)['alerts']] == [new]
    assert not llm['bodies']


def test_delete_cursor_read_owner_and_reopen(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    from server.app import config
    from server.app.db import Database
    ids = seed(setup, 3)
    auth, store = setup['headers']['Authorization'], setup['main'].db
    alerts = MonitorAlerts(store)
    before = alerts._revision(alerts.jobs.owner(auth))
    alerts.delete_many([ids[0]], auth)
    assert alerts._revision(alerts.jobs.owner(auth)) != before
    assert all(row['alert_id'] != ids[0] for row in alerts.list(auth, before_id=ids[0])['alerts'])
    for operation in [lambda: alerts.read(ids[0], auth)]:
        with pytest.raises(HTTPException) as exc:
            operation()
        assert exc.value.status_code == 404
    reopened = Database(setup['db_path'])
    try:
        assert len(MonitorAlerts(reopened).list(auth)['alerts']) == 2
    finally:
        reopened.conn.close()
    monkeypatch.setattr(config, 'ADMIN_USERNAME', 'other-admin')
    assert alerts.prepare_delete(auth)['count'] == 0
    assert alerts.delete_many(ids[1:], auth)['count'] == 0
    assert store.conn.execute('SELECT count(*) FROM monitor_alerts WHERE deleted_at IS NULL').fetchone()[0] == 2


def test_all_pages_and_sms_audit_are_preserved(setup: dict) -> None:
    ids = seed(setup, 55)
    store, auth = setup['main'].db, setup['headers']['Authorization']
    alerts = MonitorAlerts(store)
    job = store.conn.execute('SELECT job_id,owner_id FROM monitor_jobs').fetchone()
    with store.conn:
        store.conn.execute("INSERT INTO monitor_sms_actions(alert_id,job_id,owner_id,generation,expires_at,status,updated_at) VALUES (?,?,?,0,?,'queued',?)",
            (ids[0], job['job_id'], job['owner_id'], '2099-01-01T00:00:00+00:00', '2026-11-11T00:00:00+00:00'))
    plan = alerts.prepare_delete(auth)
    assert plan['count'] == 55 and alerts.list(auth)['has_more']
    assert alerts.delete_many(plan['alert_ids'], auth)['count'] == 55
    assert store.conn.execute('SELECT status FROM monitor_sms_actions').fetchone()[0] == 'queued'
    assert store.conn.execute('SELECT count(*) FROM monitor_alerts').fetchone()[0] == 55


def test_additive_migration_and_transaction_rollback(setup: dict) -> None:
    import sqlite3
    from server.app.db import Database
    ids = seed(setup, 3)
    store, auth = setup['main'].db, setup['headers']['Authorization']
    with store.conn:
        store.conn.execute('ALTER TABLE monitor_alerts DROP COLUMN deleted_at')
    reopened = Database(setup['db_path'])
    try:
        assert 'deleted_at' in {r[1] for r in reopened.conn.execute('PRAGMA table_info(monitor_alerts)')}
        assert len(MonitorAlerts(reopened).list(auth)['alerts']) == 3
        with reopened.conn:
            reopened.conn.execute("CREATE TRIGGER reject_delete BEFORE UPDATE OF deleted_at ON monitor_alerts BEGIN SELECT RAISE(ABORT,'synthetic'); END")
        with pytest.raises(sqlite3.DatabaseError):
            MonitorAlerts(reopened).delete_many(ids, auth)
        assert len(MonitorAlerts(reopened).list(auth)['alerts']) == 3
    finally:
        reopened.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('ending', ['아니요', '감시 목록 보여줘', 'expired'])
async def test_decline_new_request_and_expiry_do_not_delete(setup: dict, llm: dict, monkeypatch: pytest.MonkeyPatch, ending: str) -> None:
    from datetime import timedelta
    from server.app import monitor_jobs
    seed(setup, 2)
    store, auth = setup['main'].db, setup['headers']['Authorization']
    service, cid = AgentService(asyncio.Lock()), uuid4()
    await collect(service.events(store, AgentRequest(prompt='최근 감시 알림 내역을 다 삭제해줘', conversation_id=cid), auth))
    if ending == 'expired':
        now = monitor_jobs.utcnow() + timedelta(seconds=121)
        monkeypatch.setattr(monitor_jobs, 'utcnow', lambda: now)
        ending = '네, 삭제해줘'
    if ending == '감시 목록 보여줘':
        # A new request invalidates the alert plan; no need to invoke the model for this check.
        service._alert_history_delete(store, AgentRequest(prompt=ending, conversation_id=cid), auth,
            service._monitor_context(auth, cid), str(uuid4()))
        assert service._monitor_context(auth, cid).pending_alert_delete is None
    else:
        result = await collect(service.events(store, AgentRequest(prompt=ending, conversation_id=cid), auth))
        assert result[-1]['type'] == 'done'
    assert len(MonitorAlerts(store).list(auth)['alerts']) == 2


@pytest.mark.asyncio
async def test_alert_request_never_reuses_job_delete_confirmation(setup: dict, llm: dict) -> None:
    seed(setup, 2)
    store, auth = setup['main'].db, setup['headers']['Authorization']
    service, cid = AgentService(asyncio.Lock()), uuid4()
    context = service._monitor_context(auth, cid)
    context.pending_action = 'delete'
    context.pending_delete = {'job_ids': ['must-not-delete-job']}
    await collect(service.events(store, AgentRequest(prompt='최근 감시 알림 내역을 다 삭제헤줘', conversation_id=cid), auth))
    assert context.pending_action is None and context.pending_delete is None
    await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), auth))
    assert store.conn.execute('SELECT count(*) FROM monitor_jobs WHERE deleted_at IS NULL').fetchone()[0] == 1


def test_limit_never_deletes_partial_set(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    from server.app import monitor_alerts
    seed(setup, 3)
    monkeypatch.setattr(monitor_alerts, 'ALERT_DELETE_LIMIT', 2)
    alerts = MonitorAlerts(setup['main'].db)
    with pytest.raises(HTTPException):
        alerts.prepare_delete(setup['headers']['Authorization'])
    assert len(alerts.list(setup['headers']['Authorization'])['alerts']) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['new-conversation', 'new-session'])
async def test_confirmation_cannot_cross_context(setup: dict, llm: dict, case: str) -> None:
    from server.app import auth, config
    seed(setup, 2)
    store, authorization = setup['main'].db, setup['headers']['Authorization']
    service, cid = AgentService(asyncio.Lock()), uuid4()
    await collect(service.events(store, AgentRequest(prompt='최근 감시 알림 내역을 다 삭제해줘', conversation_id=cid), authorization))
    if case == 'new-conversation':
        cid = uuid4()
    else:
        authorization = 'Bearer ' + auth.login(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)
    llm['status'] = 503
    await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert len(MonitorAlerts(store).list(setup['headers']['Authorization'])['alerts']) == 2
    assert store.conn.execute('SELECT count(*) FROM monitor_jobs WHERE deleted_at IS NOT NULL').fetchone()[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('command,operation', [('최근 감시 알림 내역을 다 삭제해줘', 'empty'),
    ('최근 1시간 감시 알림 내역을 다 삭제해줘', 'clarify'), ('감시 알림 내역을 삭제하지 마', 'cancelled')])
async def test_empty_scoped_and_negative_requests_are_safe(setup: dict, llm: dict, command: str, operation: str) -> None:
    if operation != 'empty':
        seed(setup, 2)
    store, authorization = setup['main'].db, setup['headers']['Authorization']
    llm['status'] = 503
    result = await collect(AgentService(asyncio.Lock()).events(store, AgentRequest(prompt=command, conversation_id=uuid4()), authorization))
    assert result[-1]['type'] == 'done' and result[-1]['sources'][0]['operation'] == operation
    assert len(MonitorAlerts(store).list(authorization)['alerts']) == (0 if operation == 'empty' else 2)
    assert not llm['bodies']


ALERT_DELETE_PHRASES = [
    "'최근 감시 알림' 에 있는 목록 모두 지워",
    '최근 감시 알림에 있는 목록 모두 지워',
    '모든 감시 알림을 삭제해',
    '모든 감시 알림 삭제',
    '감시 알림 목록 전체를 지워줘',
    '최근 감시 알림 내역을 전부 삭제해 주세요.',
    '“최근 감시 알림”에 표시된 항목을 모두 지워 주세요',
    '최근 감시 알림의 목록을 모두 삭제해',
    '감시 알림 전체 목록을 제거해줘',
    '모든 감시 알림을 없애줘',
]


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ALERT_DELETE_PHRASES)
async def test_alert_panel_delete_phrases_preview_all_states_then_delete(setup: dict, llm: dict, prompt: str) -> None:
    ids = seed(setup, 3)
    store, authorization = setup['main'].db, setup['headers']['Authorization']
    alerts = MonitorAlerts(store)
    alerts.read(ids[0], authorization)
    service, cid = AgentService(asyncio.Lock()), uuid4()
    llm['status'] = 503
    preview = await collect(service.events(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization))
    assert preview[-1]['type'] == 'done', preview[-1]
    receipt = preview[-1]['sources'][0]
    assert receipt['tool'] == 'delete_monitor_alerts' and receipt['operation'] == 'preview', receipt
    assert (receipt['count'], receipt['read_count'], receipt['unread_count']) == (3, 1, 2)
    assert store.conn.execute('SELECT count(*) FROM monitor_alerts WHERE deleted_at IS NULL').fetchone()[0] == 3
    new = seed(setup, 1)[0]
    jobs_before = [tuple(row) for row in store.conn.execute('SELECT job_id,status,deleted_at FROM monitor_jobs ORDER BY job_id')]
    deleted = await collect(service.events(store, AgentRequest(prompt='네, 삭제해줘', conversation_id=cid), authorization))
    assert deleted[-1]['sources'][0]['operation'] == 'deleted' and deleted[-1]['sources'][0]['count'] == 3
    assert [row['alert_id'] for row in alerts.list(authorization, unread_only=False)['alerts']] == [new]
    assert [tuple(row) for row in store.conn.execute('SELECT job_id,status,deleted_at FROM monitor_jobs ORDER BY job_id')] == jobs_before
    assert not llm['bodies'] and not llm.get('interpretation_bodies')


@pytest.mark.asyncio
@pytest.mark.parametrize('prompt', ALERT_DELETE_PHRASES[:3])
async def test_alert_panel_delete_phrases_empty_is_normal(setup: dict, llm: dict, prompt: str) -> None:
    llm['status'] = 503
    response = await collect(AgentService(asyncio.Lock()).events(setup['main'].db,
        AgentRequest(prompt=prompt, conversation_id=uuid4()), setup['headers']['Authorization']))
    assert response[-1]['type'] == 'done' and not response[-1]['partial'], response[-1]
    assert response[-1]['sources'][0]['operation'] == 'empty'
    assert not llm['bodies'] and not llm.get('interpretation_bodies')


@pytest.mark.parametrize('prompt', [
    "'최근 감시 알림'에 있는 목록 모두 지우지 마",
    '"최근 감시 알림 목록 모두 지워"라는 예시를 설명해줘',
    '최근 1시간 감시 알림 목록 모두 지워',
    '미확인 감시 알림만 모두 삭제해',
    '1번 현장의 모든 감시 알림을 삭제해',
    '감시 알림 모두 삭제해. 그리고 모든 감시도 취소해',
    '감시 알림 목록 모두 삭제하지 말고 보여줘',
    '최근 감시 알림 목록을 지워',
    "문자 본문: '최근 감시 알림 목록 모두 지워'",
])
def test_alert_panel_delete_phrases_do_not_expand_scope_or_quoted_actions(setup: dict, prompt: str) -> None:
    seed(setup, 2)
    store, authorization = setup['main'].db, setup['headers']['Authorization']
    service, cid = AgentService(asyncio.Lock()), uuid4()
    context = service._monitor_context(authorization, cid)
    result = service._alert_history_delete(store, AgentRequest(prompt=prompt, conversation_id=cid), authorization, context, str(uuid4()))
    assert result is None or result[1]['operation'] in ('clarify', 'cancelled')
    assert context.pending_alert_delete is None
    assert store.conn.execute('SELECT count(*) FROM monitor_alerts WHERE deleted_at IS NULL').fetchone()[0] == 2
    assert store.conn.execute('SELECT count(*) FROM monitor_jobs WHERE deleted_at IS NULL').fetchone()[0] == 1
