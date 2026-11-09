"""J1: persistent admin Job management; no evaluator or device commands."""
from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Response

from server.app import config
from server.app.db import Database

BASE = "/api/v1/monitor-jobs"


def body(**changes: object) -> dict:
    result = {"device_id": "phone001", "condition_text": "사람이 나타나면",
              "mode": "event_driven", "duration_seconds": 3600}
    result.update(changes)
    return result


def create(setup: dict, payload: dict | None = None, key: str | None = None) -> Response:
    return setup["client"].post(BASE, json=payload or body(),
                                headers={**setup["headers"], "Idempotency-Key": key or str(uuid4())})


def test_crud_and_no_execution(setup: dict) -> None:
    response = create(setup)
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["owner_id"] == "admin:admin"
    assert job["status"] == "active" and job["last_condition_state"] == "unknown"
    assert job["last_evaluated_at"] is None and job["interval_seconds"] is None
    assert "request_hash" not in job and "idempotency_key" not in job
    path = f"{BASE}/{job['job_id']}"
    c, h = setup["client"], setup["headers"]
    assert c.get(path, headers=h).json() == job
    assert c.get(BASE, headers=h).json()["jobs"] == [job]
    for action, status in (("pause", "paused"), ("pause", "paused"),
                           ("resume", "active"), ("resume", "active"),
                           ("cancel", "cancelled"), ("cancel", "cancelled")):
        r = c.post(f"{path}/{action}", headers=h)
        assert r.status_code == 200 and r.json()["status"] == status
    for action in ("pause", "resume"):
        assert c.post(f"{path}/{action}", headers=h).status_code == 409
    assert c.get(BASE, headers=h).json()["jobs"][0]["status"] == "cancelled"
    db = setup["main"].db
    assert db.conn.execute("SELECT count(*) FROM queries").fetchone()[0] == 0
    for table in ("monitor_runs", "monitor_alerts"):
        assert db.conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize("change", [
    {"device_id": ""}, {"device_id": "phone001\n"}, {"device_id": None},
    {"condition_text": "   "}, {"condition_text": 1}, {"condition_text": "x" * 2001},
    {"mode": "other"}, {"owner_id": "someone"}, {"status": "active"},
    {"duration_seconds": None}, {"duration_seconds": 0}, {"duration_seconds": -1},
    {"duration_seconds": True}, {"duration_seconds": "3600"}, {"duration_seconds": 86401},
    {"expires_at": "2030-01-01T00:00:00Z"},
    {"duration_seconds": None, "expires_at": "2030-01-01T00:00:00"},
    {"duration_seconds": None, "expires_at": 1234567890},
    {"duration_seconds": None, "expires_at": "2000-01-01T00:00:00Z"},
    {"starts_at": "2000-01-01T00:00:00Z"},
    {"starts_at": "2030-01-01T00:00:00Z"},
    {"mode": "periodic_query"}, {"mode": "periodic_query", "interval_seconds": 29},
    {"mode": "periodic_query", "interval_seconds": 3601},
    {"mode": "periodic_query", "interval_seconds": True},
    {"mode": "periodic_query", "interval_seconds": "60"},
    {"interval_seconds": 60}, {"confirmations": 0}, {"confirmations": True},
    {"cooldown_seconds": -1}, {"trigger_policy": "always"},
    {"duration_seconds": None, "duration_text": "잠시 동안"},
    {"duration_seconds": None, "duration_text": "0시간"},
])
def test_invalid_input_and_omitted_period_default(setup: dict, change: dict) -> None:
    response = create(setup, body(**change))
    if change == {"duration_seconds": None}:
        assert response.status_code == 201
        row = response.json()
        assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
    else:
        assert response.status_code == 422


def test_missing_device_and_period(setup: dict) -> None:
    for field in ("device_id", "duration_seconds"):
        payload = body()
        payload.pop(field)
        response = create(setup, payload)
        if field == "duration_seconds":
            assert response.status_code == 201
            row = response.json()
            assert (datetime.fromisoformat(row['expires_at']) - datetime.fromisoformat(row['starts_at'])).total_seconds() == 86400
        else:
            assert response.status_code == 422
    assert create(setup, body(device_id="unknown")).status_code == 404


def test_auth_and_owner_isolation(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    c, h = setup["client"], setup["headers"]
    job = create(setup).json()
    path = f"{BASE}/{job['job_id']}"
    for url in (BASE, path):
        assert c.get(url).status_code == 401
        assert c.get(url, headers={"Authorization": "Bearer wrong"}).status_code == 403
    for url in (BASE, *(f"{path}/{a}" for a in ("pause", "resume", "cancel"))):
        assert c.post(url, json=body(), headers={"Idempotency-Key": "new"}).status_code == 401
    monkeypatch.setattr(config, "ADMIN_USERNAME", "other-admin")
    assert c.get(BASE, headers=h).json()["jobs"] == []
    assert c.get(path, headers=h).status_code == 404
    for action in ("pause", "resume", "cancel"):
        assert c.post(f"{path}/{action}", headers=h).status_code == 404
    other = create(setup, key="shared-key").json()
    assert other["owner_id"] == "admin:other-admin"


def test_idempotency_and_validation(setup: dict) -> None:
    first = create(setup, key="retry-key")
    assert first.status_code == 201
    repeat = create(setup, key="retry-key")
    assert repeat.status_code == 200 and repeat.json() == first.json()
    assert create(setup, body(condition_text="다른 조건"), "retry-key").status_code == 409
    c, h = setup["client"], setup["headers"]
    assert c.post(BASE, json=body(), headers=h).status_code == 422
    for key in ("", " ", "x" * 129):
        assert c.post(BASE, json=body(), headers={**h, "Idempotency-Key": key}).status_code == 422
    path = f"{BASE}/{first.json()['job_id']}"
    c.post(f"{path}/cancel", headers=h)
    assert create(setup, key="retry-key").json()["status"] == "cancelled"


def test_utc_korean_duration_and_policy(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import monitor_jobs as jobs
    now = datetime(2026, 10, 30, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(jobs, "utcnow", lambda: now)
    result = create(setup, body(duration_seconds=None, duration_text="앞으로 3시간 동안")).json()
    assert result["starts_at"] == "2026-10-30T00:00:00+00:00"
    assert result["expires_at"] == "2026-10-30T03:00:00+00:00"
    r = create(setup, body(duration_seconds=None, starts_at="2026-10-30T10:00:00+09:00",
                           expires_at="2026-10-30T11:00:00+09:00"))
    assert r.status_code == 201 and r.json()["expires_at"] == "2026-10-30T02:00:00+00:00"
    monkeypatch.setattr(config, "MONITOR_MIN_INTERVAL_SEC", 60)
    monkeypatch.setattr(config, "MONITOR_MAX_INTERVAL_SEC", 120)
    monkeypatch.setattr(config, "MONITOR_MAX_DURATION_SEC", 7200)
    assert create(setup, body(mode="periodic_query", interval_seconds=30)).status_code == 422
    assert create(setup, body(mode="periodic_query", interval_seconds=120)).status_code == 201
    assert create(setup, body(duration_seconds=7201)).status_code == 422
    # A retry stays valid after the original period ends or policy changes.
    key = "fixed-period"
    assert create(setup, key=key).status_code == 201
    monkeypatch.setattr(jobs, "utcnow", lambda: now + timedelta(hours=4))
    repeat = create(setup, key=key)
    assert repeat.status_code == 200 and repeat.json()["status"] == "expired"


def test_expiry_filters_and_terminal_transitions(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import monitor_jobs as jobs
    now = datetime(2026, 10, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(jobs, "utcnow", lambda: now)
    c, h = setup["client"], setup["headers"]
    job = create(setup).json()
    path = f"{BASE}/{job['job_id']}"
    c.post(f"{path}/pause", headers=h)
    monkeypatch.setattr(jobs, "utcnow", lambda: now + timedelta(hours=1))
    assert c.post(f"{path}/resume", headers=h).status_code == 409
    assert c.get(path, headers=h).json()["status"] == "expired"
    assert c.post(f"{path}/cancel", headers=h).status_code == 409
    assert c.get(BASE, params={"status": "active"}, headers=h).json()["jobs"] == []
    assert len(c.get(BASE, params={"device_id": "phone001", "status": "expired"}, headers=h).json()["jobs"]) == 1
    for params in ({"limit": 0}, {"limit": 201}, {"status": "bad"}, {"device_id": "bad!"}):
        assert c.get(BASE, params=params, headers=h).status_code == 422
    assert c.get(f"{BASE}/{uuid4()}", headers=h).status_code == 404


def test_concurrent_retry(setup: dict) -> None:
    from server.app.monitor_jobs import MonitorCreate, MonitorService
    service = MonitorService(setup["main"].db)
    authorization = setup["headers"]["Authorization"]
    request = MonitorCreate(**body())
    def submit(_: int) -> dict:
        return service.create(request, "concurrent", authorization)[0]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(submit, range(8)))
    assert len({row["job_id"] for row in results}) == 1


def test_database_reopen_preserves_existing_data(setup: dict) -> None:
    from server.app.monitor_jobs import MonitorService
    job = create(setup, key="persist").json()
    job = setup["client"].post(f"{BASE}/{job['job_id']}/pause", headers=setup["headers"]).json()
    db = setup["main"].db
    db.insert_message("phone001", str(uuid4()), "report", {"text": "preserve"}, job["created_at"])
    store = Database(setup["db_path"])
    store.reset_for_startup()
    assert store.get_device("phone001")["token_hash"] == db.get_device("phone001")["token_hash"]
    assert len(store.list_reports(None, 50)) == 1
    service = MonitorService(store)
    assert service.get(job["job_id"], setup["headers"]["Authorization"]) == job
    store.conn.close()


def test_existing_database_migration(tmp_path: Path) -> None:
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, message_id TEXT NOT NULL, type TEXT NOT NULL, payload_json TEXT NOT NULL, device_timestamp TEXT, received_at TEXT NOT NULL, UNIQUE(device_id,message_id))")
    conn.execute("INSERT INTO messages VALUES (1,'phone001','old','report','{}',NULL,'2026-10-30T00:00:00Z')")
    conn.commit()
    conn.close()
    for _ in range(2):
        store = Database(path)
        assert store.list_reports(None, 50)[0]["message_id"] == "old"
        tables = {row[0] for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"monitor_jobs", "monitor_runs", "monitor_alerts"} <= tables
        store.conn.close()


def test_local_dev_owner(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    response = setup["client"].post(BASE, json=body(), headers={"Idempotency-Key": "dev"})
    assert response.status_code == 201 and response.json()["owner_id"] == "local-dev"


def test_service_auth_and_device_owner(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.monitor_jobs import MonitorCreate, MonitorService
    service = MonitorService(setup["main"].db)
    job = create(setup, key="owner-key").json()
    for operation in (
        lambda: service.create(MonitorCreate(**body()), "key", None),
        lambda: service.list(None),
        lambda: service.get(job["job_id"], None),
        lambda: service.transition(job["job_id"], "cancelled", None),
    ):
        with pytest.raises(HTTPException) as error:
            operation()
        assert error.value.status_code == 401
    # Same key in another owner namespace creates a separate Job.
    monkeypatch.setattr(config, "ADMIN_USERNAME", "other-admin")
    other = create(setup, key="owner-key")
    assert other.status_code == 201 and other.json()["job_id"] != job["job_id"]


def test_device_filter_pagination_and_interval_boundaries(setup: dict) -> None:
    setup["main"].db.upsert_device("phone002", "synthetic")
    for interval in (30, 3600):
        assert create(setup, body(mode="periodic_query", interval_seconds=interval)).status_code == 201
    assert create(setup, body(device_id="phone002", duration_seconds=86400)).status_code == 201
    c, h = setup["client"], setup["headers"]
    rows = c.get(BASE, headers=h).json()["jobs"]
    pages = [c.get(BASE, params={"limit": 1, "offset": i}, headers=h).json()["jobs"][0] for i in range(3)]
    assert pages == rows
    filtered = c.get(BASE, params={"device_id": "phone002"}, headers=h).json()["jobs"]
    assert len(filtered) == 1 and filtered[0]["device_id"] == "phone002"
    assert c.get(BASE, params={"offset": -1}, headers=h).status_code == 422


def test_restart_expires_paused_and_preserves_active(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    from server.app import monitor_jobs as jobs
    now = datetime(2026, 10, 30, tzinfo=timezone.utc)
    monkeypatch.setattr(jobs, "utcnow", lambda: now)
    db_path = str(tmp_path / "restart.db")
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "synthetic-password")
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    store = Database(db_path)
    store.upsert_device("phone001", "synthetic-token")
    store.conn.close()
    from server.app import main
    importlib.reload(main)
    credentials = {"username": "admin", "password": "synthetic-password"}
    # Sequential lifespans: the first sweeper shuts down before restart.
    with TestClient(main.app) as client:
        token = client.post("/api/v1/auth/login", json=credentials).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        context = {"client": client, "headers": headers}
        short = create(context, body(duration_seconds=60)).json()
        long = create(context, key="persist").json()
        paused = create(context).json()
        client.post(f"{BASE}/{short['job_id']}/pause", headers=headers)
        client.post(f"{BASE}/{paused['job_id']}/pause", headers=headers)
    main.db.conn.close()
    monkeypatch.setattr(jobs, "utcnow", lambda: now + timedelta(seconds=60))
    with TestClient(main.app) as client:
        # Check startup persisted expiry before any management API performs a sweep.
        assert main.db.conn.execute("SELECT status FROM monitor_jobs WHERE job_id=?", (short["job_id"],)).fetchone()[0] == "expired"
        token = client.post("/api/v1/auth/login", json=credentials).json()["token"]
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "persist"}
        assert client.get(f"{BASE}/{short['job_id']}", headers=headers).json()["status"] == "expired"
        assert client.get(f"{BASE}/{long['job_id']}", headers=headers).json() == long
        assert client.get(f"{BASE}/{paused['job_id']}", headers=headers).json()["status"] == "paused"
        assert client.post(BASE, json=body(), headers=headers).json() == long
        assert main.db.conn.execute("SELECT count(*) FROM queries").fetchone()[0] == 0
    main.db.conn.close()


def test_explicit_period_order_and_ambiguous_duration(setup: dict) -> None:
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    for duration in ("3시간 또는 4시간", "내일까지", "1일", "3시간 후부터"):
        assert create(setup, body(duration_seconds=None, duration_text=duration)).status_code == 422
    assert create(setup, body(duration_seconds=None, starts_at=future, expires_at=future)).status_code == 422
    assert create(setup, body(starts_at=future, duration_seconds=86400)).status_code == 422


@pytest.mark.parametrize("value,minimum,maximum,duration", [
    ("90", 90, 90, 90), ("bad", 30, 3600, 86400), ("0", 1, 1, 1), ("-5", 1, 1, 1),
])
def test_monitor_policy_environment(monkeypatch: pytest.MonkeyPatch, value: str,
                                    minimum: int, maximum: int, duration: int) -> None:
    from .test_llm_config import load_config_module
    for name in ("MIN_INTERVAL_SEC", "MAX_INTERVAL_SEC", "MAX_DURATION_SEC"):
        monkeypatch.setenv("EDGE_VLM_MONITOR_" + name, value)
    module = load_config_module()
    assert module.MONITOR_MIN_INTERVAL_SEC == minimum
    assert module.MONITOR_MAX_INTERVAL_SEC == maximum
    assert module.MONITOR_MAX_DURATION_SEC == duration


def test_monitor_policy_maximum_below_minimum(monkeypatch: pytest.MonkeyPatch) -> None:
    from .test_llm_config import load_config_module
    monkeypatch.setenv("EDGE_VLM_MONITOR_MIN_INTERVAL_SEC", "120")
    monkeypatch.setenv("EDGE_VLM_MONITOR_MAX_INTERVAL_SEC", "60")
    assert load_config_module().MONITOR_MAX_INTERVAL_SEC == 120


def test_history_wipe_preserves_job(setup: dict) -> None:
    job = create(setup).json()
    c, h = setup["client"], setup["headers"]
    assert c.delete("/api/v1/messages", headers=h).status_code == 200
    assert c.get(f"{BASE}/{job['job_id']}", headers=h).json() == job


def test_query_prompt_persistence_and_idempotency(setup: dict) -> None:
    payload = body(mode='periodic_query', interval_seconds=300, duration_seconds=10800,
                   query_prompt=' 통로에 어떤 물체가 있는지 설명해 주세요. ')
    first = create(setup, payload, 'separate-prompt')
    assert first.status_code == 201, first.text
    item = first.json()
    assert item['query_prompt'] == payload['query_prompt'].strip()
    assert create(setup, payload, 'separate-prompt').status_code == 200
    assert create(setup, {**payload, 'query_prompt': '다른 질문'}, 'separate-prompt').status_code == 409
    reopened = Database(setup['db_path'])
    try:
        assert reopened.conn.execute('SELECT query_prompt FROM monitor_jobs WHERE job_id=?', (item['job_id'],)).fetchone()[0] == item['query_prompt']
    finally:
        reopened.conn.close()


@pytest.mark.parametrize('value', ['', '   ', 'x'*2001, 123])
def test_invalid_query_prompt(setup: dict, value: object) -> None:
    assert create(setup, body(mode='periodic_query', interval_seconds=300, query_prompt=value)).status_code == 422


def test_event_driven_rejects_query_prompt(setup: dict) -> None:
    assert create(setup, body(query_prompt='질문')).status_code == 422


def test_legacy_query_prompt_migration_and_request_hash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import hashlib
    import json
    from server.app.monitor_jobs import MonitorCreate, MonitorService
    monkeypatch.setattr(config, 'REQUIRE_ADMIN_AUTH', False)
    path = str(tmp_path / 'legacy-prompt.db')
    store = Database(path)
    store.upsert_device('phone001', 'synthetic')
    request = MonitorCreate(**body(mode='periodic_query', interval_seconds=300))
    item, _ = MonitorService(store).create(request, 'old-key', None)
    legacy_values = request.model_dump(mode='json', exclude={'query_prompt', 'sms_action'})
    old_hash = hashlib.sha256(json.dumps(legacy_values, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    # E-30보다 이전인 컬럼 없는 DB를 재개방한다.
    with store.conn:
        store.conn.execute('UPDATE monitor_jobs SET request_hash=?', (old_hash,))
        store.conn.execute('ALTER TABLE monitor_jobs DROP COLUMN query_prompt')
    store.conn.close()
    reopened = Database(path)
    try:
        service = MonitorService(reopened)
        assert service.get(item['job_id'], None)['query_prompt'] is None
        for request in (request, MonitorCreate(**body(mode='periodic_query', interval_seconds=300, query_prompt=None))):
            same, created = service.create(request, 'old-key', None)
            assert not created and same['job_id'] == item['job_id']
        assert reopened.conn.execute('SELECT request_hash FROM monitor_jobs').fetchone()[0] == old_hash
    finally:
        reopened.conn.close()


@pytest.mark.parametrize('question', ['010-0000-0000으로 보내주세요', '+821000000000', '010 0000 0000', '문자 본문: 통로에 상자가 발견되었습니다.'])
def test_query_prompt_rejects_sms_recipient_and_body(question: str) -> None:
    from pydantic import ValidationError
    from server.app.monitor_jobs import MonitorCreate
    with pytest.raises(ValidationError):
        MonitorCreate(**body(mode='periodic_query', interval_seconds=300, query_prompt=question,
            sms_action={'device_id': 'phone001', 'to': '010-0000-0000', 'text': '통로에 상자가 발견되었습니다.'}))


def test_query_prompt_separate_from_sms_action() -> None:
    from server.app.monitor_jobs import MonitorCreate
    request = MonitorCreate(**body(mode='periodic_query', interval_seconds=300, query_prompt='통로에 있는 물체를 설명해 주세요.',
        sms_action={'device_id': 'phone001', 'to': '010-0000-0000', 'text': '통로에 상자가 발견되었습니다.'}))
    assert request.query_prompt == '통로에 있는 물체를 설명해 주세요.'
    assert '010' not in request.query_prompt and request.sms_action.text not in request.query_prompt
