"""E-32: 수신 시각 기준 수동 정리, 고정된 미리보기와 보존 범위."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from server.app.db import Database

PREVIEW = '/api/v1/messages/cleanup-preview'
CLEANUP = '/api/v1/messages/cleanup'


def seed(store: Database, when: str, kind: str = 'report') -> str:
    mid = str(uuid4())
    store.insert_message('phone001', mid, kind, {'text': '합성 관찰', 'capture_timestamp': '2020-01-01T00:00:00Z'}, when)
    with store.conn:
        store.conn.execute('UPDATE messages SET received_at=? WHERE message_id=?', (when, mid))
    return mid


def preview(setup: dict, days: int = 5) -> dict:
    response = setup['client'].get(PREVIEW, params={'keep_days': days}, headers=setup['headers'])
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    return response.json()


def test_cleanup_exact_boundary_and_receipt(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    preview(setup)  # 구현 전에는 경로404로 먼저 실패한다.
    from server.app import history_cleanup
    now = datetime(2026, 11, 2, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(history_cleanup, 'utcnow', lambda: now)
    store = setup['main'].get_db()
    old_report = seed(store, '2026-10-28T14:59:59+00:00')
    old_event = seed(store, '2026-10-28T23:59:59+09:00', 'event')
    boundary = seed(store, '2026-10-29T00:00:00+09:00')
    recent = seed(store, now.isoformat())
    plan = preview(setup)
    assert plan['cutoff'] == '2026-10-28T15:00:00+00:00'
    assert (plan['delete_reports'], plan['delete_events'], plan['delete_total'], plan['remaining_messages']) == (1, 1, 2, 2)
    assert store.count_message('phone001', old_report) == 1
    # 미리보기 뒤 도착한 기록은 오래된 시각이어도 대상에 추가하지 않는다.
    added = seed(store, '2020-01-01T00:00:00Z')
    response = setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']})
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert (receipt['deleted_reports'], receipt['deleted_events'], receipt['deleted_messages'], receipt['remaining_messages']) == (1, 1, 2, 3)
    assert store.count_message('phone001', old_report) == store.count_message('phone001', old_event) == 0
    assert all(store.count_message('phone001', mid) == 1 for mid in (boundary, recent, added))
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']}).json() == receipt
    assert store.count_message('phone001', added) == 1


@pytest.mark.parametrize('days', ['0', '-1', '3651', '1.5', 'bad'])
def test_cleanup_invalid_days(setup: dict, days: str) -> None:
    assert setup['client'].get(PREVIEW, params={'keep_days': days}, headers=setup['headers']).status_code == 422


def test_cleanup_auth_and_body_validation(setup: dict) -> None:
    for path, method in ((PREVIEW, 'get'), (CLEANUP, 'post')):
        assert getattr(setup['client'], method)(path).status_code == 401
        assert getattr(setup['client'], method)(path, headers={'Authorization': 'Bearer invalid'}).status_code == 403
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': str(uuid4()), 'cutoff': '2099-01-01'}).status_code == 422
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': 'bad'}).status_code == 422


def test_cleanup_plan_expiration_and_session_binding(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import history_cleanup
    store = setup['main'].get_db()
    old = seed(store, '2020-01-01T00:00:00Z')
    plan = preview(setup)
    login = setup['client'].post('/api/v1/auth/login', json={'username': 'admin', 'password': 'test-admin-pass'})
    other = {'Authorization': 'Bearer ' + login.json()['token']}
    assert setup['client'].post(CLEANUP, headers=other, json={'preview_id': plan['preview_id']}).status_code == 409
    clock = history_cleanup.monotonic()
    monkeypatch.setattr(history_cleanup, 'monotonic', lambda: clock + 121)
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']}).status_code == 409
    assert store.count_message('phone001', old) == 1


def test_cleanup_empty_and_one_day_cutoff(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import history_cleanup
    now = datetime(2026, 11, 2, 3, tzinfo=timezone.utc)
    monkeypatch.setattr(history_cleanup, 'utcnow', lambda: now)
    plan = preview(setup, 1)
    assert plan['cutoff'] == (now - timedelta(hours=24)).isoformat()
    assert plan['delete_total'] == 0
    response = setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']})
    assert response.json()['deleted_messages'] == response.json()['remaining_messages'] == 0


def test_cleanup_preserves_queries_devices_and_monitor_ledgers(setup: dict) -> None:
    from .test_monitor_alerts import seed as seed_alerts
    store = setup['main'].get_db()
    old = seed(store, '2020-01-01T00:00:00Z')
    seed_alerts(setup)
    rid = str(uuid4())
    now = datetime.now(timezone.utc)
    later = (now + timedelta(minutes=5)).isoformat()
    store.create_query(rid, 'phone001', '합성 질의', later)
    store.finish_query(rid, 'completed', '합성 답변', None)
    with store.conn:
        store.conn.execute('INSERT INTO sms_requests(request_id,owner_id,request_key,device_id,command_message_id,recipient,body,created_at,expires_at,status) VALUES (?,?,?,?,?,?,?,?,?,?)',
            (str(uuid4()), 'admin', 'safe', 'phone001', str(uuid4()), '+821000000000', '합성 문자', now.isoformat(), later, 'sent'))
        store.conn.execute('INSERT INTO photo_requests(request_id,owner_id,request_key,device_id,command_message_id,created_at,expires_at,status) VALUES (?,?,?,?,?,?,?,?)',
            (str(uuid4()), 'admin:admin', 'safe', 'phone001', str(uuid4()), now.isoformat(), later, 'failed'))
    tables = ('devices', 'queries', 'monitor_jobs', 'monitor_runs', 'monitor_alerts', 'sms_requests', 'photo_requests')
    before = {table: [tuple(row) for row in store.conn.execute('SELECT * FROM ' + table)] for table in tables}
    plan = preview(setup)
    result = setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']})
    assert result.status_code == 200 and result.json()['deleted_messages'] == 1
    assert store.count_message('phone001', old) == 0
    assert before == {table: [tuple(row) for row in store.conn.execute('SELECT * FROM ' + table)] for table in tables}


def test_cleanup_evicted_or_revoked_plan_cannot_delete(setup: dict) -> None:
    from server.app import auth
    service, store = setup['main'].history_cleanup_service, setup['main'].get_db()
    old = seed(store, '2020-01-01T00:00:00Z')
    first = preview(setup)
    for _ in range(100):
        service.preview(store, 5, setup['headers']['Authorization'])
    assert len(service.plans) == 100
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': first['preview_id']}).status_code == 409
    last = preview(setup)
    auth.logout(setup['headers']['Authorization'])
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': last['preview_id']}).status_code == 403
    assert store.count_message('phone001', old) == 1


def test_cleanup_failed_transaction_keeps_plan_and_records(setup: dict) -> None:
    import sqlite3
    store = setup['main'].get_db()
    old = seed(store, '2020-01-01T00:00:00Z')
    plan = preview(setup)
    with store.conn:
        store.conn.execute("CREATE TRIGGER block_cleanup BEFORE DELETE ON messages BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    with pytest.raises(sqlite3.IntegrityError):
        setup['main'].history_cleanup_service.confirm(store, plan['preview_id'], setup['headers']['Authorization'])
    assert store.count_message('phone001', old) == 1
    with store.conn:
        store.conn.execute('DROP TRIGGER block_cleanup')
    assert setup['client'].post(CLEANUP, headers=setup['headers'], json={'preview_id': plan['preview_id']}).json()['deleted_messages'] == 1
