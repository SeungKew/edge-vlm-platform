"""E-28: 추가 계정 인증과 기존 소유자 범위 보존."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException

from server.app import auth, config
from server.app.db import Database
from server.app import admin_accounts as accounts


def test_hash_salt_and_persistence(tmp_path: Path) -> None:
    path = str(tmp_path / 'accounts.db')
    store = Database(path)
    accounts.create_account(store, '운영자', '비밀번호')
    first = store.conn.execute('SELECT * FROM admin_accounts').fetchone()
    assert '비밀번호' not in str(tuple(first))
    accounts.create_account(store, 'second', '비밀번호')
    second = store.conn.execute('SELECT password_hash FROM admin_accounts WHERE username=?', ('second',)).fetchone()[0]
    assert first['password_hash'] != second
    store.conn.close()
    reopened = Database(path)
    token = auth.login('운영자', '비밀번호', reopened)
    auth.validate_admin('Bearer ' + token)
    for username, password in [('운영자', 'wrong'), ('missing', '비밀번호')]:
        with pytest.raises(HTTPException) as exc:
            auth.login(username, password, reopened)
        assert exc.value.status_code == 401


def test_duplicate_env_conflict_and_reset(tmp_path: Path) -> None:
    store = Database(str(tmp_path / 'accounts.db'))
    with pytest.raises(ValueError):
        accounts.create_account(store, config.ADMIN_USERNAME, 'secret')
    accounts.create_account(store, 'operator', 'old')
    with pytest.raises(ValueError):
        accounts.create_account(store, 'operator', 'other')
    accounts.reset_password(store, 'operator', 'new')
    with pytest.raises(HTTPException):
        auth.login('operator', 'old', store)
    assert auth.login('operator', 'new', store)
    with pytest.raises(ValueError):
        accounts.reset_password(store, 'missing', 'new')


@pytest.mark.parametrize('username,password', [('', 'x'), (' bad', 'x'), ('bad\nname', 'x'), ('x'*65, 'x'), ('ok', ''), ('ok', 'x'*1025)])
def test_invalid_credentials(tmp_path: Path, username: str, password: str) -> None:
    store = Database(str(tmp_path / 'accounts.db'))
    with pytest.raises(ValueError):
        accounts.create_account(store, username, password)
    assert store.conn.execute('SELECT COUNT(*) FROM admin_accounts').fetchone()[0] == 0


def test_env_precedence_and_auth_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Database(str(tmp_path / 'accounts.db'))
    accounts.create_account(store, 'operator', 'db-password')
    monkeypatch.setattr(config, 'ADMIN_USERNAME', 'operator')
    monkeypatch.setattr(config, 'ADMIN_PASSWORD', 'env-password')
    with pytest.raises(HTTPException):
        auth.login('operator', 'db-password', store)
    assert auth.login('operator', 'env-password', store)
    monkeypatch.setattr(config, 'REQUIRE_ADMIN_AUTH', False)
    auth.validate_admin(None)
    from server.app.monitor_jobs import MonitorService
    assert MonitorService(store).owner(None) == 'local-dev'


def test_rest_accounts_share_existing_owner(setup: dict) -> None:
    from server.app.agent_sms import SmsTools
    from server.app.monitor_jobs import MonitorService
    client = setup['client']
    store = setup['main'].get_db()
    # 추가 계정 생성 전의 기존 감시/알림과 기존 소유자를 보존한다.
    from .test_monitor_alerts import seed
    alert_id = seed(setup)[0]
    owners_before = [tuple(row) for row in store.conn.execute('SELECT job_id,owner_id FROM monitor_jobs')]
    accounts.create_account(store, 'operator', 'different-password')
    response = client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'different-password'})
    assert response.status_code == 200
    headers = {'Authorization': 'Bearer ' + response.json()['token']}
    original = setup['headers']['Authorization']
    added = headers['Authorization']
    jobs = MonitorService(store)
    assert jobs.owner(original) == jobs.owner(added) == 'admin:admin'
    assert SmsTools(store, None, added, '', 'key')._owner() == SmsTools(store, None, original, '', 'key')._owner()
    assert client.get('/api/v1/devices', headers=headers).json() == client.get('/api/v1/devices', headers=setup['headers']).json()
    assert client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'wrong'}).status_code == 401
    path = '/api/v1/monitor-jobs/' + owners_before[0][0]
    assert client.get(path, headers=headers).status_code == 200
    assert client.post(path + '/pause', headers=headers).json()['status'] == 'paused'
    assert client.get(path, headers=setup['headers']).json()['status'] == 'paused'
    assert client.post('/api/v1/monitor-alerts/' + alert_id + '/read', headers=headers).status_code == 200
    assert client.get('/api/v1/monitor-alerts', headers=setup['headers']).json()['unread_count'] == 0
    assert [tuple(row) for row in store.conn.execute('SELECT job_id,owner_id FROM monitor_jobs')] == owners_before
    # 별도 CLI 프로세스가 현재 DB를 갱신해도 서버 재시작 없이 로그인한다.
    external = Database(setup['db_path'])
    try:
        accounts.reset_password(external, 'operator', 'changed-password')
    finally:
        external.conn.close()
    assert client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'different-password'}).status_code == 401
    assert client.post('/api/v1/auth/login', json={'username': 'operator', 'password': 'changed-password'}).status_code == 200
    assert client.get(path, headers=headers).status_code == 200  # 기존 토큰 수명은 유지한다.



def test_cli_hidden_input_and_reset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from server.app import admin_accounts_cli as cli
    path = str(tmp_path / 'cli.db')
    monkeypatch.setattr('sys.argv', ['admin_accounts_cli', 'create', '--username', 'operator', '--db', path])
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt: 'hidden-secret')
    cli.main()
    assert 'hidden-secret' not in capsys.readouterr().out
    assert auth.login('operator', 'hidden-secret', Database(path))
    monkeypatch.setattr('sys.argv', ['admin_accounts_cli', 'reset-password', '--username', 'operator', '--db', path])
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt: 'new-secret')
    cli.main()
    assert auth.login('operator', 'new-secret', Database(path))
    values = iter(['first', 'second'])
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt: next(values))
    with pytest.raises(SystemExit):
        cli.main()
    assert auth.login('operator', 'new-secret', Database(path))


def test_cross_account_photo_and_sms_history(setup: dict) -> None:
    from .test_photos import connected, create, upload, jpeg
    from server.app.agent_sms import SmsTools
    store, client = setup['main'].get_db(), setup['client']
    with connected(setup) as ws:
        photo = create(setup).json()
        command = ws.receive_json()
        assert upload(setup, command).status_code == 201
        accounts.create_account(store, 'viewer', 'secret')
        token = client.post('/api/v1/auth/login', json={'username': 'viewer', 'password': 'secret'}).json()['token']
        headers = {'Authorization': 'Bearer ' + token}
        path = '/api/v1/photos/' + photo['request_id']
        assert client.get(path, headers=headers).json()['status'] == 'completed'
        assert client.get(path + '/content', headers=headers).content == jpeg()
        assert store.conn.execute('SELECT owner_id FROM photo_requests').fetchone()[0] == 'admin:admin'
    rid = str(uuid4())
    with store.conn:
        store.conn.execute("INSERT INTO sms_requests(request_id,owner_id,request_key,device_id,command_message_id,recipient,body,created_at,expires_at,status) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rid, 'admin', 'synthetic', 'phone001', str(uuid4()), '+821000000000', '테스트', '2026-01-01T00:00:00+00:00', '2026-01-01T00:01:00+00:00', 'sent'))
    original = SmsTools(store, setup['main'].sms_service, setup['headers']['Authorization'], '', 'key')
    added = SmsTools(store, setup['main'].sms_service, headers['Authorization'], '', 'key')
    assert added.get_sms_status(rid) == original.get_sms_status(rid)
    assert store.conn.execute('SELECT owner_id FROM sms_requests WHERE request_id=?', (rid,)).fetchone()[0] == 'admin'


def test_corrupt_hash_fails_closed(tmp_path: Path) -> None:
    store = Database(str(tmp_path / 'bad.db'))
    with store.conn:
        store.conn.execute('INSERT INTO admin_accounts VALUES (?,?)', ('broken', 'scrypt$bad$bad'))
    with pytest.raises(HTTPException) as exc:
        auth.login('broken', 'secret', store)
    assert exc.value.status_code == 401


def test_existing_database_additive_schema(tmp_path: Path) -> None:
    path = str(tmp_path / 'existing.db')
    store = Database(path)
    store.upsert_device('existing', 'synthetic-token', '기존 장치')
    with store.conn:
        store.conn.execute('DROP TABLE admin_accounts')
    before = tuple(store.conn.execute('SELECT * FROM devices').fetchone())
    store.conn.close()
    reopened = Database(path)
    try:
        assert tuple(reopened.conn.execute('SELECT * FROM devices').fetchone()) == before
        accounts.create_account(reopened, 'new-admin', 'new-password')
        token = auth.login('new-admin', 'new-password', reopened)
        auth.logout('Bearer ' + token)
        with pytest.raises(HTTPException) as exc:
            auth.validate_admin('Bearer ' + token)
        assert exc.value.status_code == 403
    finally:
        reopened.conn.close()


def test_cli_refuses_visible_password_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import admin_accounts_cli as cli
    import warnings

    def visible_input(prompt: str) -> str:
        warnings.warn('터미널 없음', cli.getpass.GetPassWarning)
        return 'never-accepted'

    path = tmp_path / 'not-created.db'
    monkeypatch.setattr('sys.argv', ['admin_accounts_cli', 'create', '--username', 'operator', '--db', str(path)])
    monkeypatch.setattr(cli.getpass, 'getpass', visible_input)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    assert not path.exists()
