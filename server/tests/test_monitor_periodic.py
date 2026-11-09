"""J4 fixed-delay periodic checks through existing QueryService and scheduler."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from server.app import config, monitor_jobs
from server.app.connections import ConnectionManager
from server.app.db import Database
from server.app.monitor_evaluator import ConditionEvaluator, Decision
from server.app.monitor_jobs import MonitorCreate, MonitorService
from server.app.monitor_periodic import PeriodicMonitor
from server.app.queries import QueryService
from .test_monitor_evaluator import semantic  # SDK MockTransport fixture, no actual model


@pytest.fixture()
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    clock = [datetime.now(timezone.utc)]
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    monkeypatch.setattr(monitor_jobs, "utcnow", lambda: clock[0])
    store = Database(str(tmp_path / "periodic.db"))
    store.upsert_device("phone001", "synthetic")
    store.upsert_device("phone002", "synthetic")
    service = QueryService(ConnectionManager())
    runner = PeriodicMonitor(store, service, asyncio.Lock(), timeout_sec=1)
    yield {"store": store, "clock": clock, "jobs": MonitorService(store), "service": service, "runner": runner}
    store.conn.close()


def job(ctx: dict, **changes: object) -> dict:
    data = {"device_id": "phone001", "condition_text": "통로가 막히면", "mode": "periodic_query",
            "interval_seconds": 30, "duration_seconds": 3600, "confirmations": 1}
    data.update(changes)
    return ctx["jobs"].create(MonitorCreate(**data), str(uuid4()), None)[0]


def rows(ctx: dict, table: str) -> list[dict]:
    return [dict(row) for row in ctx["store"].conn.execute(f"SELECT * FROM {table}")]


class Socket:
    def __init__(self, ctx: dict, *, answer: bool = True, error: str | None = None) -> None:
        self.ctx = ctx
        self.answer = answer
        self.error = error
        self.messages: list[dict] = []
        self.sent = asyncio.Event()

    async def send_text(self, text: str) -> None:
        message = json.loads(text)
        self.messages.append(message)
        self.sent.set()
        if self.answer:
            self.complete(message)

    def complete(self, message: dict) -> None:
        store, service = self.ctx["store"], self.ctx["service"]
        rid, device = message["request_id"], message["device_id"]
        payload = {"status": "success", "answer": "통로가 막혔습니다.",
                   "capture_timestamp": self.ctx["clock"][0].isoformat(), "inference_ms": 20}
        if self.error:
            payload.update(status="error", error_code=self.error)
        if store.finish_query(rid, "failed" if self.error else "completed", None if self.error else payload["answer"], self.error):
            service.record_result(device, rid, payload, self.ctx["clock"][0].isoformat())


async def connect(ctx: dict, socket: Socket, device: str = "phone001") -> None:
    await ctx["service"].manager.register(device, socket)
    await ctx["service"].manager.mark_hello(device, socket)


async def settle(ctx: dict) -> None:
    await ctx["runner"].drain()


@pytest.fixture()
def match(monkeypatch: pytest.MonkeyPatch) -> None:
    async def judge(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        return Decision(match="true", evidence="통로가 막혔습니다.", reason="synthetic")
    monkeypatch.setattr(ConditionEvaluator, "judge", judge)


@pytest.mark.asyncio
async def test_due_query_fresh_frame_and_atomic_alert(ctx: dict, match: None) -> None:
    item = job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    await ctx["runner"].tick()
    assert not ws.messages
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await settle(ctx)
    assert len(ws.messages) == 1
    assert ws.messages[0]["payload"]["capture_mode"] == "fresh_frame"
    assert rows(ctx, "monitor_checks")[0]["status"] == "done"
    assert rows(ctx, "monitor_runs")[0]["observation_id"] == f"query:{ws.messages[0]['request_id']}"
    assert rows(ctx, "monitor_alerts")[0]["job_id"] == item["job_id"]
    assert not ctx["service"].pending
    assert ctx["jobs"].get(item["job_id"], None)["next_run_at"] == (ctx["clock"][0] + timedelta(seconds=30)).isoformat()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["offline", "busy", "timeout", "device_busy", "camera"])
async def test_failures_are_unknown(ctx: dict, failure: str) -> None:
    job(ctx)
    if failure != "offline":
        ws = Socket(ctx, answer=failure != "timeout", error={"device_busy": "DEVICE_BUSY", "camera": "CAMERA_UNAVAILABLE"}.get(failure))
        await connect(ctx, ws)
    if failure == "busy":
        ctx["store"].create_query(str(uuid4()), "phone001", "synthetic", (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat())
    if failure == "timeout":
        ctx["runner"].timeout_sec = 0.03
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await settle(ctx)
    assert rows(ctx, "monitor_runs")[0]["match"] == "unknown"
    assert rows(ctx, "monitor_checks")[0]["error_code"]
    assert not rows(ctx, "monitor_alerts") and not ctx["service"].pending


@pytest.mark.asyncio
async def test_same_device_many_jobs_skip_without_backlog(ctx: dict, match: None) -> None:
    for _ in range(3):
        job(ctx)
    ws = Socket(ctx, answer=False)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await asyncio.wait_for(ws.sent.wait(), 1)
    assert len(ws.messages) == 1
    assert len(rows(ctx, "monitor_checks")) == 3
    assert len([row for row in rows(ctx, "monitor_runs") if row["reason"] == "DEVICE_BUSY"]) == 2
    ctx["clock"][0] += timedelta(seconds=60)
    await ctx["runner"].tick()
    assert len(ws.messages) == 1
    ws.complete(ws.messages[0])
    await settle(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["paused", "cancelled", "expired", "pause_resume"])
async def test_late_result_after_state_change_no_alert(ctx: dict, match: None, action: str) -> None:
    item = job(ctx)
    ws = Socket(ctx, answer=False)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await asyncio.wait_for(ws.sent.wait(), 1)
    if action == "expired":
        ctx["clock"][0] += timedelta(hours=1)
    else:
        ctx["jobs"].transition(item["job_id"], "paused" if action == "pause_resume" else action, None)
        if action == "pause_resume":
            ctx["jobs"].transition(item["job_id"], "active", None)
    ws.complete(ws.messages[0])
    await settle(ctx)
    assert not rows(ctx, "monitor_alerts")
    assert rows(ctx, "monitor_checks")[0]["status"] == "skipped"
    if action != "pause_resume":
        await ctx["runner"].tick()
        assert len(ws.messages) == 1


@pytest.mark.asyncio
async def test_restart_gap_restores_future_only_and_expiry(ctx: dict) -> None:
    active, expired = job(ctx), job(ctx, duration_seconds=60)
    ctx["clock"][0] += timedelta(seconds=120)
    runner = ctx["runner"]
    runner.start()
    scheduler = runner.scheduler
    runner.start()
    assert runner.scheduler is scheduler and len(scheduler.get_jobs()) == 1
    assert ctx["jobs"].get(expired["job_id"], None)["status"] == "expired"
    assert ctx["jobs"].get(active["job_id"], None)["next_run_at"] == (ctx["clock"][0] + timedelta(seconds=30)).isoformat()
    assert any(row["reason"] == "SERVER_RESTART_GAP" for row in rows(ctx, "monitor_runs"))
    assert not rows(ctx, "queries")
    await runner.stop()
    await runner.stop()
    assert not scheduler.running


@pytest.mark.asyncio
async def test_running_check_interrupted_on_restart_never_resends(ctx: dict) -> None:
    item = job(ctx)
    ws = Socket(ctx, answer=False)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    runner = ctx["runner"]
    await runner.tick()
    await asyncio.wait_for(ws.sent.wait(), 1)
    await runner.stop()
    assert not ctx["service"].pending
    assert rows(ctx, "queries")[0]["status"] == "failed"
    runner.start()
    await asyncio.sleep(0)
    assert len(ws.messages) == 1
    assert rows(ctx, "monitor_checks")[0]["status"] == "interrupted"
    assert ctx["jobs"].get(item["job_id"], None)["next_run_at"] > ctx["clock"][0].isoformat()
    await runner.stop()


@pytest.mark.asyncio
async def test_alert_commit_failure_retries_evidence_without_query(ctx: dict, match: None) -> None:
    job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    with ctx["store"].conn:
        ctx["store"].conn.execute("CREATE TRIGGER fail_periodic_alert BEFORE INSERT ON monitor_alerts "
                                 "BEGIN SELECT RAISE(ABORT,'synthetic rollback'); END")
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await settle(ctx)
    assert len(ws.messages) == 1 and not rows(ctx, "monitor_runs")
    assert rows(ctx, "monitor_checks")[0]["status"] == "ready"
    assert rows(ctx, "monitor_jobs")[0]["next_run_at"] is None
    with ctx["store"].conn:
        ctx["store"].conn.execute("DROP TRIGGER fail_periodic_alert")
    await ctx["runner"].tick()
    await settle(ctx)
    assert len(ws.messages) == 1 and len(rows(ctx, "monitor_alerts")) == 1


@pytest.mark.asyncio
async def test_multiple_devices_and_global_cap(ctx: dict, match: None) -> None:
    sockets = []
    for number in range(1, 6):
        device = f"phone{number:03}"
        ctx["store"].upsert_device(device, "synthetic")
        job(ctx, device_id=device)
        ws = Socket(ctx, answer=False)
        sockets.append(ws)
        await connect(ctx, ws, device)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await asyncio.sleep(0)
    assert sum(len(ws.messages) for ws in sockets) == 4
    assert len(ctx["runner"].tasks) == 4
    assert rows(ctx, "monitor_runs")[0]["reason"] == "MONITOR_BUSY"
    for ws in sockets:
        if ws.messages:
            ws.complete(ws.messages[0])
    await settle(ctx)


@pytest.mark.asyncio
async def test_pause_before_dispatch_lock_prevents_send(ctx: dict) -> None:
    item = job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    await ctx["service"]._dispatch_lock.acquire()
    try:
        ctx["clock"][0] += timedelta(seconds=30)
        await ctx["runner"].tick()
        await asyncio.sleep(0)
        ctx["jobs"].transition(item["job_id"], "paused", None)
    finally:
        ctx["service"]._dispatch_lock.release()
    await settle(ctx)
    assert not ws.messages and not rows(ctx, "queries") and not rows(ctx, "monitor_alerts")


def test_scheduler_timer_over_actual_testclient_websocket(setup: dict, ws_url: str, match: None,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    import time
    from .conftest import DEVICE_TOKEN, do_hello, env, now_iso
    monkeypatch.setattr(config, "MONITOR_MIN_INTERVAL_SEC", 1)
    c, h = setup["client"], setup["headers"]
    created = c.post("/api/v1/monitor-jobs", headers={**h, "Idempotency-Key": str(uuid4())}, json={
        "device_id": "phone001", "condition_text": "통로가 막히면", "mode": "periodic_query",
        "interval_seconds": 1, "duration_seconds": 60, "confirmations": 1})
    assert created.status_code == 201
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        assert do_hello(ws)["type"] == "hello_ack"
        message = json.loads(ws.receive_text())
        assert message["type"] == "query" and message["payload"]["capture_mode"] == "fresh_frame"
        rid = message["request_id"]
        ws.send_text(json.dumps(env(type_="ack", request_id=rid, payload={
            "ack_message_id": message["message_id"], "status": "accepted"})))
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={
            "status": "success", "answer": "통로가 막혔습니다.", "capture_timestamp": now_iso(), "inference_ms": 20})))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if setup["main"].db.conn.execute("SELECT count(*) FROM monitor_alerts").fetchone()[0]:
                break
            time.sleep(0.01)
        assert setup["main"].db.conn.execute("SELECT count(*) FROM monitor_alerts").fetchone()[0] == 1
        assert c.get(f"/api/v1/queries/{rid}", headers=h).json()["status"] == "completed"
        c.post(f"/api/v1/monitor-jobs/{created.json()['job_id']}/cancel", headers=h)


@pytest.mark.asyncio
async def test_model_error_is_unknown_after_successful_device_result(ctx: dict, semantic: dict) -> None:
    semantic["status"] = 500
    job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await settle(ctx)
    assert rows(ctx, "queries")[0]["status"] == "completed"
    assert rows(ctx, "monitor_runs")[0]["match"] == "unknown"
    assert rows(ctx, "monitor_checks")[0]["error_code"] == "LLM_EVALUATION_FAILED"
    assert not rows(ctx, "monitor_alerts")


@pytest.mark.asyncio
async def test_state_change_during_condition_judge(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    item = job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    started, release = asyncio.Event(), asyncio.Event()
    async def delayed(self: ConditionEvaluator, condition: str, obs: object) -> Decision:
        started.set()
        await release.wait()
        return Decision(match="true", evidence="통로가 막혔습니다.", reason="synthetic")
    monkeypatch.setattr(ConditionEvaluator, "judge", delayed)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await asyncio.wait_for(started.wait(), 1)
    ctx["jobs"].transition(item["job_id"], "paused", None)
    ctx["jobs"].transition(item["job_id"], "active", None)
    release.set()
    await settle(ctx)
    assert not rows(ctx, "monitor_alerts") and not rows(ctx, "monitor_runs")
    assert rows(ctx, "monitor_checks")[0]["status"] == "skipped"


@pytest.mark.asyncio
async def test_future_start_and_resume_schedule(ctx: dict, match: None) -> None:
    begins = ctx["clock"][0] + timedelta(minutes=5)
    item = job(ctx, starts_at=begins.isoformat())
    assert item["next_run_at"] == begins.isoformat()
    ws = Socket(ctx)
    await connect(ctx, ws)
    ctx["clock"][0] = begins - timedelta(seconds=1)
    await ctx["runner"].tick()
    assert not ws.messages
    ctx["clock"][0] = begins
    await ctx["runner"].tick()
    await settle(ctx)
    assert len(ws.messages) == 1
    paused = ctx["jobs"].transition(item["job_id"], "paused", None)
    assert paused["next_run_at"] is None
    resumed = ctx["jobs"].transition(item["job_id"], "active", None)
    assert resumed["next_run_at"] == (begins + timedelta(seconds=30)).isoformat()


@pytest.mark.asyncio
async def test_reopened_database_restores_without_old_socket_or_query_retry(ctx: dict) -> None:
    item = job(ctx)
    ws = Socket(ctx, answer=False)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await asyncio.wait_for(ws.sent.wait(), 1)
    await ctx["runner"].stop()
    reopened = Database(ctx["store"].path)
    restored = PeriodicMonitor(reopened, QueryService(ConnectionManager()), asyncio.Lock())
    try:
        restored.start()
        assert len(ws.messages) == 1 and rows(ctx, "monitor_checks")[0]["status"] == "interrupted"
        next_run = ctx["jobs"].get(item["job_id"], None)["next_run_at"]
        ctx["clock"][0] = datetime.fromisoformat(next_run)
        await restored.tick()
        await restored.drain()
        checks = rows(ctx, "monitor_checks")
        assert len(checks) == 2 and checks[1]["error_code"] == "DEVICE_OFFLINE"
        assert checks[0]["request_id"] != checks[1]["request_id"]
        assert len(ws.messages) == 1 and not rows(ctx, "monitor_alerts")
    finally:
        await restored.stop()
        reopened.conn.close()


def test_scheduler_start_failure_cleans_other_lifespan_tasks(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    from fastapi.testclient import TestClient
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "start-failure.db"))
    def fail_start(self: PeriodicMonitor) -> None:
        raise RuntimeError("synthetic scheduler start failure")
    monkeypatch.setattr(PeriodicMonitor, "start", fail_start)
    from server.app import main
    importlib.reload(main)
    with pytest.raises(RuntimeError, match="synthetic scheduler start failure"):
        with TestClient(main.app):
            pytest.fail("startup should fail")
    assert main.event_monitor.task is None
    assert main._sweeper_task.done()
    main.db.conn.close()


@pytest.mark.asyncio
async def test_separate_query_prompt_and_condition(ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    condition = '통로에 물체가 감지됨'
    question = '통로에 어떤 물체가 있는지 종류와 위치를 설명해 주세요.'
    seen = []

    async def judge(self: ConditionEvaluator, actual: str, obs: object) -> Decision:
        seen.append(actual)
        return Decision(match='true', evidence='통로가 막혔습니다.', reason='synthetic')

    monkeypatch.setattr(ConditionEvaluator, 'judge', judge)
    item = job(ctx, condition_text=condition, query_prompt=question, interval_seconds=300, duration_seconds=10800)
    ws = Socket(ctx)
    await connect(ctx, ws)
    ctx['clock'][0] += timedelta(seconds=300)
    await ctx['runner'].tick()
    await settle(ctx)
    assert ws.messages[0]['payload']['prompt'] == question
    assert ws.messages[0]['payload']['capture_mode'] == 'fresh_frame'
    assert seen == [condition]
    assert ctx['jobs'].get(item['job_id'], None)['query_prompt'] == question


@pytest.mark.asyncio
async def test_legacy_job_still_uses_condition(ctx: dict, match: None) -> None:
    item = job(ctx)
    ws = Socket(ctx)
    await connect(ctx, ws)
    ctx['clock'][0] += timedelta(seconds=30)
    await ctx['runner'].tick()
    await settle(ctx)
    assert ws.messages[0]['payload']['prompt'] == item['condition_text']


@pytest.mark.asyncio
async def test_scheduler_routine_logs_hidden_but_warnings_retained(ctx: dict, caplog: pytest.LogCaptureFixture) -> None:
    import logging
    from apscheduler.events import EVENT_JOB_EXECUTED
    from apscheduler.executors.base import run_coroutine_job

    logger = logging.getLogger('apscheduler.executors.default')
    with caplog.at_level(logging.INFO):
        previous = logger.level
        logger.setLevel(logging.INFO)
        runner = ctx['runner']
        try:
            runner.start()
            scheduled = runner.scheduler.get_job('monitor-periodic-dispatch')
            events = await run_coroutine_job(scheduled, 'default', [datetime.now(timezone.utc)], logger.name)
            assert events[0].code == EVENT_JOB_EXECUTED
            assert not any(record.name == logger.name and record.levelno == logging.INFO for record in caplog.records)
            logger.warning('synthetic_scheduler_warning')
            logger.error('synthetic_scheduler_error')
            logging.getLogger('edge-vlm.monitor').info('synthetic_application_info')
            assert {record.getMessage() for record in caplog.records} >= {
                'synthetic_scheduler_warning', 'synthetic_scheduler_error', 'synthetic_application_info'}
        finally:
            await runner.stop()
            logger.setLevel(previous)
