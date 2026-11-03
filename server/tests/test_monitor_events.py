"""J3: committed reports -> durable evaluation -> atomic SQLite alerts."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from server.app import config, monitor_jobs
from server.app.db import Database
from server.app.monitor_evaluator import ConditionEvaluator, Decision
from server.app.monitor_events import EventMonitor
from server.app.monitor_jobs import MonitorCreate, MonitorService
from .conftest import DEVICE_TOKEN, do_hello, env, good_report
from .test_monitor_evaluator import semantic  # shared SDK MockTransport fixture


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    clock = [datetime(2026, 10, 30, tzinfo=timezone.utc)]
    monkeypatch.setattr(monitor_jobs, "utcnow", lambda: clock[0])
    # Receipt timestamps use the same clock in this deterministic DB-only fixture.
    monkeypatch.setattr("server.app.db.utcnow_iso", lambda: clock[0].isoformat())
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    store = Database(str(tmp_path / "events.db"))
    store.upsert_device("phone001", "synthetic")
    store.upsert_device("phone002", "synthetic")
    yield {"store": store, "clock": clock, "jobs": MonitorService(store), "lock": asyncio.Lock()}
    store.conn.close()


def job(ctx: dict, **changes: object) -> dict:
    fields = {"device_id": "phone001", "condition_text": "person_count > 0", "mode": "event_driven",
              "duration_seconds": 3600, "confirmations": 1, "cooldown_seconds": 0}
    fields.update(changes)
    return ctx["jobs"].create(MonitorCreate(**fields), str(uuid4()), None)[0]


def report(ctx: dict, *, device_id: str = "phone001", message_id: str | None = None,
           kind: str = "report", **changes: object) -> bool:
    ctx["clock"][0] += timedelta(seconds=1)
    payload = {"text": "작업자 1명", "person_count": 1,
               "capture_timestamp": ctx["clock"][0].isoformat()}
    if kind == "event":
        payload.update(event_code="person_present", severity="info")
    payload.update(changes)
    return ctx["store"].insert_message(device_id, message_id or str(uuid4()), kind, payload, ctx["clock"][0].isoformat())


def rows(ctx: dict, table: str) -> list[dict]:
    return [dict(row) for row in ctx["store"].conn.execute(f"SELECT * FROM {table}")]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["report", "event"])
async def test_report_and_event_durable_alert(ctx: dict, kind: str) -> None:
    item = job(ctx)
    assert report(ctx, kind=kind)
    assert len(rows(ctx, "monitor_observations")) == 1
    worker = EventMonitor(ctx["store"], ctx["lock"])
    assert await worker.process_batch() == 1
    run, alert = rows(ctx, "monitor_runs")[0], rows(ctx, "monitor_alerts")[0]
    assert run["match"] == "true" and run["applied"] == 1
    assert alert["job_id"] == item["job_id"] and alert["run_id"] == run["run_id"]
    assert rows(ctx, "monitor_observations")[0]["status"] == "done"
    assert await worker.process_batch() == 0


@pytest.mark.asyncio
async def test_duplicate_concurrent_processing_and_jobs(ctx: dict) -> None:
    first, second = job(ctx), job(ctx)
    third = job(ctx, device_id="phone002")
    periodic = job(ctx, mode="periodic_query", interval_seconds=60)
    mid = str(uuid4())
    assert report(ctx, message_id=mid)
    assert not report(ctx, message_id=mid)
    assert report(ctx, device_id="phone002")
    workers = [EventMonitor(ctx["store"], ctx["lock"]) for _ in range(2)]
    await asyncio.gather(*(w.process_batch() for w in workers))
    alerts = rows(ctx, "monitor_alerts")
    assert {row["job_id"] for row in alerts} == {first["job_id"], second["job_id"], third["job_id"]}
    assert len(alerts) == len(rows(ctx, "monitor_runs")) == len(rows(ctx, "monitor_observations")) == 3
    assert all(row["job_id"] != periodic["job_id"] for row in alerts)


@pytest.mark.asyncio
async def test_multiple_owners_use_persisted_authority(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import auth
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    items = []
    for owner in ("admin-one", "admin-two"):
        monkeypatch.setattr(config, "ADMIN_USERNAME", owner)
        token = auth.login(owner, config.ADMIN_PASSWORD)
        item = ctx["jobs"].create(MonitorCreate(device_id="phone001", condition_text="person_count > 0",
            mode="event_driven", duration_seconds=3600, confirmations=1), str(uuid4()), f"Bearer {token}")[0]
        items.append(item)
        auth.logout(f"Bearer {token}")
    assert report(ctx)
    await EventMonitor(ctx["store"], ctx["lock"]).process_batch()
    joined = ctx["store"].conn.execute("SELECT j.owner_id,a.job_id,r.device_id FROM monitor_alerts a "
        "JOIN monitor_jobs j ON j.job_id=a.job_id JOIN monitor_runs r ON r.run_id=a.run_id").fetchall()
    assert {(r["owner_id"], r["job_id"], r["device_id"]) for r in joined} == {
        (item["owner_id"], item["job_id"], "phone001") for item in items}


@pytest.mark.asyncio
async def test_restart_recovers_committed_pending_and_existing_decision(ctx: dict) -> None:
    item = job(ctx)
    report(ctx)
    source = ctx["store"].list_reports(None, 1)[0]
    from server.app.monitor_evaluator import Observation
    # J2 may have committed a decision before J3 consumes this observation.
    await ConditionEvaluator(ctx["store"], llm_lock=ctx["lock"]).evaluate(
        item["job_id"], Observation.from_record(source), None)
    reopened = Database(ctx["store"].path)
    try:
        worker = EventMonitor(reopened, ctx["lock"])
        await worker.process_batch()
        await worker.process_batch()
        assert len(rows(ctx, "monitor_runs")) == len(rows(ctx, "monitor_alerts")) == 1
        assert rows(ctx, "monitor_observations")[0]["status"] == "done"
    finally:
        reopened.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["paused", "cancelled", "expired", "pause_resume"])
async def test_late_evaluation_cannot_create_alert(ctx: dict, monkeypatch: pytest.MonkeyPatch, action: str) -> None:
    item = job(ctx, condition_text="통로 장애")
    report(ctx)
    started, release = asyncio.Event(), asyncio.Event()
    async def judge(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await release.wait()
        return Decision(match="true", evidence="작업자", reason="synthetic")
    monkeypatch.setattr(ConditionEvaluator, "judge", judge)
    worker = EventMonitor(ctx["store"], ctx["lock"])
    task = asyncio.create_task(worker.process_batch())
    await asyncio.wait_for(started.wait(), 1)
    if action == "expired":
        ctx["clock"][0] += timedelta(hours=1)
    else:
        ctx["jobs"].transition(item["job_id"], "paused" if action == "pause_resume" else action, None)
        if action == "pause_resume":
            ctx["jobs"].transition(item["job_id"], "active", None)
    release.set()
    await task
    assert not rows(ctx, "monitor_alerts") and not rows(ctx, "monitor_runs")
    assert rows(ctx, "monitor_observations")[0]["status"] == "skipped"


@pytest.mark.asyncio
async def test_inactive_receipts_and_generation_skipped(ctx: dict) -> None:
    item = job(ctx)
    report(ctx)
    ctx["jobs"].transition(item["job_id"], "paused", None)
    report(ctx)
    ctx["jobs"].transition(item["job_id"], "active", None)
    await EventMonitor(ctx["store"], ctx["lock"]).process_batch()
    assert len(rows(ctx, "monitor_observations")) == 1
    assert not rows(ctx, "monitor_alerts")
    report(ctx)
    await EventMonitor(ctx["store"], ctx["lock"]).process_batch()
    assert len(rows(ctx, "monitor_alerts")) == 1


@pytest.mark.asyncio
async def test_alert_failure_rolls_back_everything(ctx: dict) -> None:
    item = job(ctx)
    report(ctx)
    with ctx["store"].conn:
        ctx["store"].conn.execute("CREATE TRIGGER fail_alert BEFORE INSERT ON monitor_alerts "
                                "BEGIN SELECT RAISE(ABORT,'test'); END")
    worker = EventMonitor(ctx["store"], ctx["lock"])
    with pytest.raises(sqlite3.IntegrityError):
        await worker.process_batch()
    assert not rows(ctx, "monitor_runs") and not rows(ctx, "monitor_alerts")
    assert rows(ctx, "monitor_observations")[0]["status"] == "pending"
    assert ctx["jobs"].get(item["job_id"], None)["last_condition_state"] == "unknown"
    with ctx["store"].conn:
        ctx["store"].conn.execute("DROP TRIGGER fail_alert")
    await worker.process_batch()
    assert len(rows(ctx, "monitor_alerts")) == 1


def test_enqueue_failure_does_not_ack_as_duplicate(ctx: dict) -> None:
    job(ctx)
    with ctx["store"].conn:
        ctx["store"].conn.execute("CREATE TRIGGER fail_queue BEFORE INSERT ON monitor_observations "
                                "BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        report(ctx)
    assert not ctx["store"].list_reports(None, 50)
    assert not rows(ctx, "monitor_observations")


@pytest.mark.asyncio
async def test_invalid_optional_payload_unknown_and_deleted_source(ctx: dict) -> None:
    job(ctx)
    report(ctx, person_count="invalid")
    worker = EventMonitor(ctx["store"], ctx["lock"])
    await worker.process_batch()
    assert rows(ctx, "monitor_runs")[0]["match"] == "unknown"
    assert rows(ctx, "monitor_observations")[0]["error_code"] == "OBSERVATION_INVALID"
    report(ctx)
    ctx["store"].wipe_history()
    await worker.process_batch()
    assert rows(ctx, "monitor_observations")[1]["status"] == "skipped"
    assert not rows(ctx, "monitor_alerts")


@pytest.mark.asyncio
async def test_bounded_batches_and_idempotent_lifecycle(ctx: dict) -> None:
    job(ctx)
    for _ in range(40):
        report(ctx)
    worker = EventMonitor(ctx["store"], ctx["lock"])
    assert await worker.process_batch() == 16
    assert len([r for r in rows(ctx, "monitor_observations") if r["status"] == "pending"]) == 24
    worker.start()
    task = worker.task
    worker.start()
    assert worker.task is task
    await worker.stop()
    await worker.stop()


def await_alerts(setup: dict, expected: int = 1) -> list[dict]:
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        found = [dict(row) for row in setup["main"].db.conn.execute("SELECT * FROM monitor_alerts")]
        if len(found) >= expected:
            return found
        time.sleep(0.01)
    pytest.fail("No persisted monitor alerts")


@pytest.mark.parametrize("kind", ["report", "event"])
def test_websocket_commit_ack_and_alert(setup: dict, ws_url: str, kind: str) -> None:
    c, h = setup["client"], setup["headers"]
    response = c.post("/api/v1/monitor-jobs", headers={**h, "Idempotency-Key": str(uuid4())}, json={
        "device_id": "phone001", "condition_text": "event_code == person_present" if kind == "event" else "person_count > 0",
        "mode": "event_driven", "duration_seconds": 3600, "confirmations": 1})
    assert response.status_code == 201
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        assert do_hello(ws)["type"] == "hello_ack"
        payload = good_report()
        payload["person_count"] = 1
        if kind == "event":
            payload.update(event_code="person_present", severity="info")
        message = env(type_=kind, payload=payload)
        ws.send_text(json.dumps(message))
        ack = json.loads(ws.receive_text())
        assert ack["type"] == "ack" and ack["payload"]["status"] == "accepted"
        assert len(c.get("/api/v1/reports", headers=h).json()["reports"]) == 1
        ws.send_text(json.dumps(message))
        assert json.loads(ws.receive_text())["payload"]["status"] == "duplicate"
        assert len(await_alerts(setup)) == 1
        assert setup["main"].db.conn.execute("SELECT count(*) FROM monitor_runs").fetchone()[0] == 1


def test_slow_evaluation_does_not_delay_ack_or_reports(setup: dict, ws_url: str,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    started, release = threading.Event(), threading.Event()
    async def slow(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return Decision(match="unknown", evidence="", reason="synthetic slow model")
    monkeypatch.setattr(ConditionEvaluator, "judge", slow)
    c, h = setup["client"], setup["headers"]
    c.post("/api/v1/monitor-jobs", headers={**h, "Idempotency-Key": str(uuid4())}, json={
        "device_id": "phone001", "condition_text": "통로 장애", "mode": "event_driven", "duration_seconds": 3600})
    try:
        with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
            do_hello(ws)
            ws.send_text(json.dumps(env(payload=good_report())))
            assert json.loads(ws.receive_text())["type"] == "ack"
            assert started.wait(2)
            ws.send_text(json.dumps(env(payload=good_report())))
            assert json.loads(ws.receive_text())["type"] == "ack"
            assert len(c.get("/api/v1/reports", headers=h).json()["reports"]) == 2
            assert not release.is_set()
    finally:
        release.set()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["401", "429", "500", "bad_json", "timeout"])
async def test_model_failures_record_unknown_once(ctx: dict, semantic: dict, failure: str) -> None:
    job(ctx, condition_text="통로가 막히면")
    report(ctx, text="통로가 막혔습니다.")
    worker = EventMonitor(ctx["store"], ctx["lock"])
    if failure in ("401", "429", "500"):
        semantic["status"] = int(failure)
    elif failure == "bad_json":
        semantic["content"] = "invalid JSON"
    else:
        worker.evaluator.timeout_sec = 0.02
        await ctx["lock"].acquire()
    try:
        await worker.process_batch()
    finally:
        if failure == "timeout":
            ctx["lock"].release()
    assert rows(ctx, "monitor_runs")[0]["match"] == "unknown"
    assert rows(ctx, "monitor_observations")[0]["status"] == "done"
    assert rows(ctx, "monitor_observations")[0]["error_code"].startswith("LLM_")
    assert not rows(ctx, "monitor_alerts")
    assert await worker.process_batch() == 0 and len(rows(ctx, "monitor_runs")) == 1


@pytest.mark.asyncio
async def test_stop_preserves_pending_and_restart_completes(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    job(ctx)
    report(ctx)
    started = asyncio.Event()
    original = ConditionEvaluator.judge
    async def hanging(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")
    monkeypatch.setattr(ConditionEvaluator, "judge", hanging)
    worker = EventMonitor(ctx["store"], ctx["lock"])
    worker.start()
    await asyncio.wait_for(started.wait(), 1)
    await worker.stop()
    assert rows(ctx, "monitor_observations")[0]["status"] == "pending"
    assert not rows(ctx, "monitor_runs")
    monkeypatch.setattr(ConditionEvaluator, "judge", original)
    await EventMonitor(ctx["store"], ctx["lock"]).process_batch()
    assert len(rows(ctx, "monitor_alerts")) == 1


@pytest.mark.asyncio
async def test_concurrent_receipts_all_remain_processable(ctx: dict) -> None:
    from concurrent.futures import ThreadPoolExecutor
    job(ctx)
    payload = {"text": "작업자 1명", "person_count": 1, "capture_timestamp": ctx["clock"][0].isoformat()}
    def insert(_: int) -> bool:
        return ctx["store"].insert_message("phone001", str(uuid4()), "report", payload, ctx["clock"][0].isoformat())
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(insert, range(20)))
    worker = EventMonitor(ctx["store"], ctx["lock"])
    assert await worker.process_batch() == 16
    assert await worker.process_batch() == 4
    assert len(rows(ctx, "monitor_runs")) == 20
    assert len(rows(ctx, "monitor_alerts")) == 1  # same frame time is not independent evidence


@pytest.mark.asyncio
async def test_history_wipe_during_evaluation_blocks_alert(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    job(ctx)
    report(ctx)
    started, release = asyncio.Event(), asyncio.Event()
    async def delayed(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await release.wait()
        return Decision(match="true", evidence="작업자", reason="synthetic")
    monkeypatch.setattr(ConditionEvaluator, "judge", delayed)
    task = asyncio.create_task(EventMonitor(ctx["store"], ctx["lock"]).process_batch())
    await asyncio.wait_for(started.wait(), 1)
    ctx["store"].wipe_history()
    release.set()
    await task
    assert not rows(ctx, "monitor_alerts") and not rows(ctx, "monitor_runs")
    assert rows(ctx, "monitor_observations")[0]["status"] == "skipped"


def test_fastapi_restart_recovers_without_new_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    import threading
    from fastapi.testclient import TestClient
    path = str(tmp_path / "lifespan.db")
    monkeypatch.setattr(config, "DB_PATH", path)
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "synthetic")
    provision = Database(path)
    provision.upsert_device("phone001", DEVICE_TOKEN)
    provision.conn.close()
    started = threading.Event()
    original = ConditionEvaluator.judge
    async def pending(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")
    monkeypatch.setattr(ConditionEvaluator, "judge", pending)
    from server.app import main
    importlib.reload(main)
    with TestClient(main.app) as client:
        token = client.post("/api/v1/auth/login", json={"username": "admin", "password": "synthetic"}).json()["token"]
        client.post("/api/v1/monitor-jobs", headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "restart"},
                    json={"device_id": "phone001", "condition_text": "person_count > 0", "mode": "event_driven",
                          "duration_seconds": 3600, "confirmations": 1})
        with client.websocket_connect("/ws/v1/devices/phone001", headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
            do_hello(ws)
            payload = {**good_report(), "person_count": 1}
            ws.send_text(json.dumps(env(payload=payload)))
            assert json.loads(ws.receive_text())["type"] == "ack"
            assert started.wait(2)
    assert main.event_monitor.task is None
    assert main.db.conn.execute("SELECT status FROM monitor_observations").fetchone()[0] == "pending"
    main.db.conn.close()
    monkeypatch.setattr(ConditionEvaluator, "judge", original)
    with TestClient(main.app):
        assert len(await_alerts({"main": main})) == 1
        assert main.db.conn.execute("SELECT status FROM monitor_observations").fetchone()[0] == "done"
    main.db.conn.close()


@pytest.mark.asyncio
async def test_retention_cleanup_during_evaluation_blocks_alert(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    item = job(ctx)
    report(ctx)
    started, release = asyncio.Event(), asyncio.Event()

    async def delayed(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await release.wait()
        return Decision(match='true', evidence='작업자', reason='synthetic')

    monkeypatch.setattr(ConditionEvaluator, 'judge', delayed)
    task = asyncio.create_task(EventMonitor(ctx['store'], ctx['lock']).process_batch())
    await asyncio.wait_for(started.wait(), 1)
    cutoff = (ctx['clock'][0] + timedelta(seconds=1)).isoformat()
    plan = ctx['store'].preview_message_cleanup(cutoff)
    assert ctx['store'].cleanup_old_messages(cutoff, plan['max_id'])['deleted_messages'] == 1
    release.set()
    await task
    assert not rows(ctx, 'monitor_alerts') and not rows(ctx, 'monitor_runs')
    assert rows(ctx, 'monitor_observations')[0]['status'] == 'skipped'
    assert ctx['jobs'].get(item['job_id'], None)['status'] == 'active'
