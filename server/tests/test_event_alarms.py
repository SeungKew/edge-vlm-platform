"""E-33: 브라우저 저장소와 독립적인 공통 알람 확인 원장."""
from __future__ import annotations

from uuid import uuid4

import pytest

from server.app.db import Database

URL = '/api/v1/event-alarms'
ACK = URL + '/acknowledge'


def seed(store: Database, severity: str = 'critical', mid: str | None = None) -> dict:
    mid = mid or str(uuid4())
    store.insert_message('phone001', mid, 'event', {'text': '합성 관찰', 'event_code': 'smoke_suspected', 'severity': severity}, '2026-11-02T00:00:00Z')
    return {'device_id': 'phone001', 'message_id': mid}


def feed(setup: dict, headers: dict | None = None) -> dict:
    response = setup['client'].get(URL, headers=headers or setup['headers'])
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    return response.json()


def test_acknowledgement_shared_between_independent_logins_and_reopen(setup: dict) -> None:
    store = setup['main'].get_db()
    event = seed(store)
    other = setup['client'].post('/api/v1/auth/login', json={'username': 'admin', 'password': 'test-admin-pass'})
    headers = {'Authorization': 'Bearer ' + other.json()['token']}
    assert feed(setup, headers)['total'] == 1
    result = setup['client'].post(ACK, headers=setup['headers'], json={'events': [event]})
    assert result.status_code == 200 and result.json()['total'] == 0
    assert result.json()['critical'] is None
    assert feed(setup, headers)['alarms'] == []
    assert store.count_message('phone001', event['message_id']) == 1
    reopened = Database(setup['db_path'])
    try:
        assert reopened.list_event_alarms()['total'] == 0
    finally:
        reopened.conn.close()
    again = setup['client'].post(ACK, headers=headers, json={'events': [event]})
    assert again.status_code == 200 and again.json()['acknowledged_count'] == 0


def test_ack_survives_source_deletion_and_same_uuid_resend(setup: dict) -> None:
    store = setup['main'].get_db()
    event = seed(store)
    assert setup['client'].post(ACK, headers=setup['headers'], json={'events': [event]}).status_code == 200
    store.wipe_history()
    seed(store, mid=event['message_id'])
    assert feed(setup)['total'] == 0
    newer = seed(store)
    assert feed(setup)['alarms'][0]['message_id'] == newer['message_id']


def test_all_acknowledges_more_than_display_limit_but_not_future_events(setup: dict) -> None:
    store = setup['main'].get_db()
    for _ in range(55):
        seed(store, 'warning')
    critical = seed(store)
    for _ in range(51):
        seed(store, 'warning')
    before = feed(setup)
    assert len(before['alarms']) == 50 and before['total'] == 107
    assert before['critical']['message_id'] == critical['message_id']
    result = setup['client'].post(ACK, headers=setup['headers'], json={'all': True})
    assert result.json()['acknowledged_count'] == 107 and result.json()['total'] == 0
    seed(store)
    assert feed(setup)['total'] == 1
    assert store.conn.execute('SELECT COUNT(*) FROM messages').fetchone()[0] == 108


@pytest.mark.parametrize('body', [{}, {'all': False}, {'all': True, 'events': [{'device_id': 'phone001', 'message_id': str(uuid4())}]},
    {'events': [{'device_id': 'phone001', 'message_id': 'bad'}]}, {'all': 'true'}, {'all': True, 'owner_id': 'x'}])
def test_invalid_ack_request_cannot_hide_event(setup: dict, body: dict) -> None:
    seed(setup['main'].get_db())
    assert setup['client'].post(ACK, headers=setup['headers'], json=body).status_code == 422
    assert feed(setup)['total'] == 1


def test_auth_and_registered_devices(setup: dict) -> None:
    for url, method in ((URL, 'get'), (ACK, 'post')):
        assert getattr(setup['client'], method)(url).status_code == 401
        assert getattr(setup['client'], method)(url, headers={'Authorization': 'Bearer wrong'}).status_code == 403
    result = setup['client'].post(ACK, headers=setup['headers'], json={'events': [{'device_id': 'missing', 'message_id': str(uuid4())}]})
    assert result.status_code == 422


def test_legacy_keys_without_source_can_be_imported_and_info_is_not_alarm(setup: dict) -> None:
    store = setup['main'].get_db()
    event = {'device_id': 'phone001', 'message_id': str(uuid4())}
    assert setup['client'].post(ACK, headers=setup['headers'], json={'events': [event, event]}).json()['acknowledged_count'] == 1
    seed(store, mid=event['message_id'])
    seed(store, 'info')
    assert feed(setup)['total'] == 0


def test_ack_uuid_case_and_other_admin_account(setup: dict) -> None:
    from server.app.admin_accounts import create_account
    store = setup['main'].get_db()
    event = seed(store, mid=str(uuid4()).upper())
    create_account(store, 'other-operator', 'synthetic-password')
    login = setup['client'].post('/api/v1/auth/login', json={'username': 'other-operator', 'password': 'synthetic-password'})
    headers = {'Authorization': 'Bearer ' + login.json()['token']}
    assert setup['client'].post(ACK, headers=headers, json={'events': [event]}).json()['total'] == 0
    assert feed(setup)['total'] == 0


def test_ack_has_no_500_key_pruning_and_failed_commit_does_not_hide(setup: dict) -> None:
    import sqlite3
    store = setup['main'].get_db()
    event = seed(store)
    with store.conn:
        store.conn.execute("CREATE TRIGGER block_ack BEFORE INSERT ON event_alarm_acknowledgements BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    with pytest.raises(sqlite3.IntegrityError):
        store.acknowledge_event_alarms([(event['device_id'], event['message_id'])])
    assert feed(setup)['total'] == 1
    with store.conn:
        store.conn.execute('DROP TRIGGER block_ack')
    keys = [event, *[{'device_id': 'phone001', 'message_id': str(uuid4())} for _ in range(600)]]
    result = setup['client'].post(ACK, headers=setup['headers'], json={'events': keys})
    assert result.status_code == 200 and result.json()['acknowledged_count'] == 601
    assert store.conn.execute('SELECT COUNT(*) FROM event_alarm_acknowledgements').fetchone()[0] == 601
    assert feed(setup)['total'] == 0


def test_ack_batch_limit(setup: dict) -> None:
    event = seed(setup['main'].get_db())
    assert setup['client'].post(ACK, headers=setup['headers'], json={'events': [event] * 1001}).status_code == 422
    assert feed(setup)['total'] == 1


def test_ack_mixed_invalid_device_is_atomic_and_dev_auth_switch_preserved(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import config
    store = setup['main'].get_db()
    event = seed(store)
    result = setup['client'].post(ACK, headers=setup['headers'], json={'events': [event, {'device_id': 'missing', 'message_id': str(uuid4())}]})
    assert result.status_code == 422 and feed(setup)['total'] == 1
    assert store.conn.execute('SELECT COUNT(*) FROM event_alarm_acknowledgements').fetchone()[0] == 0
    monkeypatch.setattr(config, 'REQUIRE_ADMIN_AUTH', False)
    assert setup['client'].get(URL).status_code == 200
    assert setup['client'].post(ACK, json={'events': [event]}).json()['total'] == 0
