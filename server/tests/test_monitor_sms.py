"""E-26 synthetic monitoring actions; never sends a real SMS."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from pathlib import Path

import pytest

from server.app import config, monitor_jobs
from server.app.agent_monitor import MonitorContext, MonitorTools, intent
from server.app.monitor_jobs import MonitorCreate, MonitorService
from server.app.monitor_events import EventMonitor
from .test_sms import environment, result

PROMPT = "phone001을 1분마다 30분 동안 사람이 존재하는지 확인하는 감시 작업을 등록해줘. 사람이 감지되면 010-0000-0000으로 '사람이 발견되었습니다.' 라고 문자를 보내줘."
ACTION = {"device_id": "phone001", "to": "010-0000-0000", "text": "사람이 발견되었습니다."}


def test_original_conditional_prompt_is_monitor_creation() -> None:
    assert intent("phone001으로 1분마다 30분 동안 사람이 있는지 감지해서, 있으면 010-0000-0000으로 '사람이 있습니다.' 라고 문자 보내.") == "create"


@pytest.mark.asyncio
async def test_agent_cannot_silently_drop_sms_action(monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.agent_tools import ToolError
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    store, sms, ws = await environment()
    tools = MonitorTools(store, None, PROMPT, MonitorContext(), str(uuid4()))
    with pytest.raises(ToolError):
        tools.execute("create_monitor_job", {"device_id": "phone001", "condition_text": "person_count > 0", "mode": "periodic_query", "interval_seconds": 60, "duration_seconds": 1800})
    assert not MonitorService(store).list(None)
    store.conn.close()


@pytest.mark.asyncio
async def test_web_alert_and_sms_share_configured_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.monitor_sms import MonitorSms
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 3)
    clock = [datetime.now(timezone.utc)]
    monkeypatch.setattr(monitor_jobs, "utcnow", lambda: clock[0])
    monkeypatch.setattr("server.app.db.utcnow_iso", lambda: clock[0].isoformat())
    store, sms, ws = await environment()
    jobs = MonitorService(store)
    row, _ = jobs.create(MonitorCreate(device_id="phone001", condition_text="person_count > 0", mode="event_driven", duration_seconds=1800, sms_action=ACTION), "test", None)
    worker = EventMonitor(store, asyncio.Lock())
    sender = MonitorSms(store, sms)
    for index in range(3):
        clock[0] += timedelta(seconds=1)
        store.insert_message("phone001", str(uuid4()), "report", {"text": "합성 자료", "person_count": 1}, clock[0].isoformat())
        await worker.process_batch()
        assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == (1 if index == 2 else 0)
        assert store.conn.execute("select count(*) from monitor_sms_actions").fetchone()[0] == (1 if index == 2 else 0)
    await asyncio.gather(sender.process_batch(), sender.process_batch())
    assert len(ws.messages) == 1
    assert ws.messages[0]["payload"]["text"] == "[AI 현장눈 알림] " + ACTION["text"]
    assert ws.messages[0]["payload"]["to"] == "+821000000000"
    assert row["confirmations"] == 3
    sms.record_result(store, "phone001", result(ws.messages[0]))
    await sender.process_batch()
    assert len(ws.messages) == 1
    assert store.conn.execute("select status from monitor_sms_actions").fetchone()[0] == "sent"
    assert "010-0000-0000" not in json.dumps(jobs.get(row["job_id"], None))
    store.conn.close()


@pytest.fixture()
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    value = [datetime.now(timezone.utc)]
    monkeypatch.setattr(monitor_jobs, "utcnow", lambda: value[0])
    monkeypatch.setattr("server.app.db.utcnow_iso", lambda: value[0].isoformat())
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    return value


async def triggered(clock: list[datetime], *, confirmations: int = 1, mode: str = "event_driven") -> tuple:
    from server.app.monitor_sms import MonitorSms
    store, sms, ws = await environment()
    request = {"device_id": "phone001", "condition_text": "person_count > 0", "mode": mode,
               "duration_seconds": 1800, "confirmations": confirmations, "cooldown_seconds": 0, "sms_action": ACTION}
    if mode == "periodic_query":
        request["interval_seconds"] = 60
    row, _ = MonitorService(store).create(MonitorCreate(**request), "test", None)
    if mode == "event_driven":
        for _ in range(confirmations):
            clock[0] += timedelta(seconds=1)
            store.insert_message("phone001", str(uuid4()), "report", {"text": "합성 자료", "person_count": 1}, clock[0].isoformat())
            await EventMonitor(store, asyncio.Lock()).process_batch()
    return store, sms, ws, row, MonitorSms(store, sms)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["paused", "cancelled", "deleted", "expired", "deadline", "pause_resume"])
async def test_stop_or_expiry_prevents_queued_send(clock: list[datetime], change: str) -> None:
    store, sms, ws, row, sender = await triggered(clock)
    jobs = MonitorService(store)
    if change in ("paused", "cancelled"):
        jobs.transition(row["job_id"], change, None)
    elif change == "deleted":
        jobs.delete_many([row["job_id"]], None, scope="all", device_id="phone001")
    elif change == "pause_resume":
        jobs.transition(row["job_id"], "paused", None)
        jobs.transition(row["job_id"], "active", None)
    else:
        clock[0] += timedelta(seconds=1900 if change == "expired" else 61)
    await sender.process_batch()
    assert not ws.messages
    assert store.conn.execute("select status from monitor_sms_actions").fetchone()[0] == "skipped"
    assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == 1
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,code", [("offline", "DEVICE_OFFLINE"), ("unsupported", "SMS_UNSUPPORTED"), ("limit", "SMS_RATE_LIMIT"), ("busy", "SMS_BUSY"), ("unknown", "SMS_UNRESOLVED")])
async def test_dispatch_failures_are_recorded_without_retry(clock: list[datetime], monkeypatch: pytest.MonkeyPatch, failure: str, code: str) -> None:
    store, sms, ws, row, sender = await triggered(clock)
    if failure == "offline":
        await sms.manager.unregister("phone001", ws)
    elif failure == "unsupported":
        await sms.manager.mark_hello("phone001", ws, extensions=set())
    elif failure == "limit":
        monkeypatch.setattr(config, "SMS_MAX_PER_HOUR", 0)
    else:
        await sms.submit(store, "phone001", ACTION["to"], ACTION["text"], owner="local-dev", key="other")
        if failure == "unknown":
            sms._unknown(store, ws.messages[0]["request_id"])
        ws.messages.clear()
    await sender.process_batch()
    entry = dict(store.conn.execute("select * from monitor_sms_actions").fetchone())
    assert entry["status"] == "skipped" and entry["error_code"] == code
    await sms.manager.register("phone001", ws)
    await sms.manager.mark_hello("phone001", ws, extensions={"sms_v1"})
    await sender.process_batch()
    assert not ws.messages
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("result_status", ["accepted", "sent", "failed", "expired", "unknown"])
async def test_action_follows_ledger_and_sse_revision(clock: list[datetime], result_status: str) -> None:
    from server.app.monitor_alerts import MonitorAlerts
    store, sms, ws, row, sender = await triggered(clock)
    alerts = MonitorAlerts(store)
    before = alerts._revision("local-dev")
    await sender.process_batch()
    command = ws.messages[0]
    if result_status == "accepted":
        sms.record_ack(store, "phone001", command["request_id"], command["message_id"])
    else:
        sms.record_result(store, "phone001", result(command, result_status))
    await sender.process_batch()
    page = alerts.list(None)
    entry = page["alerts"][0]
    assert entry["sms_status"] == result_status
    assert entry["sms_request_id"] == command["request_id"]
    assert alerts._revision("local-dev") != before
    assert ACTION["text"] not in json.dumps(page, ensure_ascii=False)
    assert ACTION["to"] not in json.dumps(page)
    assert len(ws.messages) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_restart_claim_never_resends_and_late_result_recovers(clock: list[datetime]) -> None:
    from server.app.monitor_sms import MonitorSms
    store, sms, ws, row, sender = await triggered(clock)
    await sender.process_batch()
    command = ws.messages[0]
    store.conn.execute("update monitor_sms_actions set status='dispatching'")
    store.conn.commit()
    recovered = MonitorSms(store, sms)
    recovered.recover()
    assert store.conn.execute("select status from monitor_sms_actions").fetchone()[0] == "unknown"
    sms.record_result(store, "phone001", result(command))
    await recovered.process_batch()
    assert store.conn.execute("select status from monitor_sms_actions").fetchone()[0] == "sent"
    assert len(ws.messages) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_restart_before_attempt_retains_single_send(clock: list[datetime]) -> None:
    from server.app.monitor_sms import MonitorSms
    store, sms, ws, row, sender = await triggered(clock)
    recovered = MonitorSms(store, sms)
    recovered.recover()
    await recovered.process_batch()
    await sender.process_batch()
    assert len(ws.messages) == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_new_occurrence_only_after_false_and_confirmations(clock: list[datetime]) -> None:
    store, sms, ws, row, sender = await triggered(clock, confirmations=2)
    worker = EventMonitor(store, asyncio.Lock())
    await sender.process_batch()
    sms.record_result(store, "phone001", result(ws.messages[0]))
    for count, alerts in [(1, 1), (1, 1), (0, 1), (1, 1), (1, 2)]:
        clock[0] += timedelta(seconds=1)
        store.insert_message("phone001", str(uuid4()), "report", {"text": "합성 자료", "person_count": count}, clock[0].isoformat())
        await worker.process_batch()
        assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == alerts
        await sender.process_batch()
    assert len(ws.messages) == 2
    store.conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["missing", "number", "body", "sender", "invented"])
async def test_agent_untrusted_or_missing_sms_cannot_create(clock: list[datetime], mutation: str) -> None:
    from server.app.agent_tools import ToolError
    store, sms, ws = await environment()
    action = dict(ACTION)
    prompt = PROMPT
    if mutation == "number":
        action["to"] = "010-0000-0001"
    elif mutation == "body":
        action["text"] = "임의로 바꿈"
    elif mutation == "sender":
        store.upsert_device("phone002", "synthetic")
        action["device_id"] = "phone002"
    elif mutation == "invented":
        prompt = "phone001을 1분마다 30분 동안 사람이 있는지 확인하는 감시 작업을 등록해줘."
    values = {"device_id": "phone001", "condition_text": "사람 존재", "mode": "periodic_query", "interval_seconds": 60, "duration_seconds": 1800}
    if mutation != "missing":
        values["sms_action"] = action
    with pytest.raises(ToolError):
        MonitorTools(store, None, prompt, MonitorContext(), str(uuid4())).execute("create_monitor_job", values)
    assert not MonitorService(store).list(None)
    assert not ws.messages
    store.conn.close()


from .test_agent import llm, authorization, call, collect  # native SDK MockTransport fixtures


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt", [PROMPT, "phone001으로 1분마다 30분 동안 사람이 있는지 감지해서, 있으면 010-0000-0000으로 '사람이 발견되었습니다.' 라고 문자 보내."])
async def test_native_registration_saves_action_and_config_no_immediate_send(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch, prompt: str) -> None:
    from server.app.agent import AgentService
    from server.app.agent_monitor import AgentRequest
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 4)
    store, sms, ws = await environment()
    args = {"device_id": "phone001", "condition_text": "사람 존재", "mode": "periodic_query", "interval_seconds": 60, "duration_seconds": 1800, "confirmations": 1, "sms_action": ACTION}
    llm["replies"] = [[call("create_monitor_job", json.dumps(args))], "등록 완료"]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    row = MonitorService(store).list(authorization)[0]
    assert row["confirmations"] == 4
    assert row["sms_action"]["recipient_masked"] == "***0000"
    assert not ws.messages
    assert events[-1]["type"] == "done"
    assert llm["bodies"][0]["tool_choice"]["function"]["name"] == "create_monitor_job"
    assert "조건부 SMS" in "".join(e.get("text", "") for e in events)
    store.conn.close()


from .test_monitor_periodic import ctx as periodic_ctx, match, Socket as QuerySocket


@pytest.mark.asyncio
async def test_periodic_query_alert_queues_sms_using_same_decision(periodic_ctx: dict, match: None) -> None:
    from server.app.monitor_sms import MonitorSms
    from server.app.sms import SmsService
    ctx = periodic_ctx
    store = ctx["store"]
    MonitorService(store).create(MonitorCreate(device_id="phone001", condition_text="사람 존재", mode="periodic_query", interval_seconds=60,
        duration_seconds=1800, confirmations=2, sms_action=ACTION), "periodic-sms", None)
    ws = QuerySocket(ctx)
    manager = ctx["service"].manager
    await manager.register("phone001", ws)
    await manager.mark_hello("phone001", ws, extensions={"sms_v1"})
    for index in range(2):
        ctx["clock"][0] += timedelta(seconds=60)
        await ctx["runner"].tick()
        await ctx["runner"].drain()
        assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == index
        assert store.conn.execute("select count(*) from monitor_sms_actions").fetchone()[0] == index
    await MonitorSms(store, SmsService(manager)).process_batch()
    commands = [m for m in ws.messages if m["type"] == "sms_send"]
    assert len(commands) == 1
    assert commands[0]["payload"]["text"] == "[AI 현장눈 알림] " + ACTION["text"]
    assert len([m for m in ws.messages if m["type"] == "query"]) == 2


@pytest.mark.asyncio
async def test_alert_and_sms_queue_rollback_together(clock: list[datetime]) -> None:
    import sqlite3
    store, sms, ws = await environment()
    row, _ = MonitorService(store).create(MonitorCreate(device_id="phone001", condition_text="person_count > 0", mode="event_driven",
        duration_seconds=1800, confirmations=1, sms_action=ACTION), "rollback", None)
    store.conn.execute("CREATE TRIGGER reject_action BEFORE INSERT ON monitor_sms_actions BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    clock[0] += timedelta(seconds=1)
    store.insert_message("phone001", str(uuid4()), "report", {"text": "합성 자료", "person_count": 1}, clock[0].isoformat())
    worker = EventMonitor(store, asyncio.Lock())
    with pytest.raises(sqlite3.IntegrityError):
        await worker.process_batch()
    assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == 0
    assert store.conn.execute("select count(*) from monitor_runs").fetchone()[0] == 0
    assert store.conn.execute("select status from monitor_observations").fetchone()[0] == "pending"
    store.conn.execute("DROP TRIGGER reject_action")
    await worker.process_batch()
    assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == 1
    assert store.conn.execute("select count(*) from monitor_sms_actions").fetchone()[0] == 1
    store.conn.close()


@pytest.mark.asyncio
async def test_job_cancelled_while_waiting_sms_dispatch_lock(clock: list[datetime]) -> None:
    store, sms, ws, row, sender = await triggered(clock)
    await sms._dispatch_lock.acquire()
    task = asyncio.create_task(sender.process_batch())
    await asyncio.sleep(0)
    MonitorService(store).transition(row["job_id"], "cancelled", None)
    sms._dispatch_lock.release()
    await task
    assert not ws.messages
    assert store.conn.execute("select error_code from monitor_sms_actions").fetchone()[0] == "MONITOR_ACTION_EXPIRED"
    store.conn.close()


@pytest.mark.asyncio
async def test_expiry_bounds_sms_command(clock: list[datetime]) -> None:
    store, sms, ws, row, sender = await triggered(clock)
    end = datetime.now(timezone.utc) + timedelta(seconds=10)
    store.conn.execute("update monitor_jobs set expires_at=?", (end.isoformat(),))
    store.conn.execute("update monitor_sms_actions set expires_at=?", (end.isoformat(),))
    store.conn.commit()
    await sender.process_batch()
    assert datetime.fromisoformat(ws.messages[0]["payload"]["expires_at"]) <= end
    store.conn.close()


@pytest.mark.asyncio
async def test_config_defaults_snapshot_survives_native_retry(clock: list[datetime], monkeypatch: pytest.MonkeyPatch) -> None:
    store, sms, ws = await environment()
    tools = MonitorTools(store, None, PROMPT, MonitorContext(), str(uuid4()))
    values = {"device_id": "phone001", "condition_text": "사람 존재", "mode": "periodic_query", "interval_seconds": 60, "duration_seconds": 1800, "sms_action": ACTION}
    first = tools.execute("create_monitor_job", values)
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 7)
    second = tools.execute("create_monitor_job", values)
    assert first["job_id"] == second["job_id"]
    assert second["confirmations"] == first["confirmations"]
    store.conn.close()


@pytest.mark.asyncio
async def test_separate_explicit_sender_is_fixed_at_registration(clock: list[datetime]) -> None:
    store, sms, ws = await environment()
    store.upsert_device("phone002", "synthetic")
    prompt = PROMPT + " 발송 장치: phone002"
    values = {"device_id": "phone001", "condition_text": "사람 존재", "mode": "periodic_query", "interval_seconds": 60, "duration_seconds": 1800,
              "sms_action": {**ACTION, "device_id": "phone002"}}
    row = MonitorTools(store, None, prompt, MonitorContext(), str(uuid4())).execute("create_monitor_job", values)
    assert row["device_id"] == "phone001" and row["sms_action"]["device_id"] == "phone002"
    store.conn.close()


def test_api_rejects_offline_sender_without_partial_job(setup: dict) -> None:
    from .test_monitor_jobs import create, body
    response = create(setup, body(sms_action=ACTION))
    assert response.status_code == 409 and response.json()["detail"]["error_code"] == "DEVICE_OFFLINE"
    assert setup["main"].db.conn.execute("select count(*) from monitor_jobs").fetchone()[0] == 0


def test_api_background_ws_reports_to_sms_and_result(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    import time
    from .conftest import DEVICE_TOKEN, hello_msg, env, good_report
    from .test_monitor_jobs import create, body
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 2)
    client = setup["client"]
    with client.websocket_connect("/ws/v1/devices/phone001", headers={"Authorization": "Bearer " + DEVICE_TOKEN}) as ws:
        hello = hello_msg()
        hello["payload"]["capabilities"].append("sms_v1")
        ws.send_json(hello)
        assert ws.receive_json()["type"] == "hello_ack"
        response = create(setup, body(condition_text="person_count > 0", sms_action=ACTION))
        assert response.status_code == 201
        for _ in range(2):
            ws.send_json(env(payload={**good_report(), "person_count": 1}))
            assert ws.receive_json()["type"] == "ack"
        command = ws.receive_json()
        assert command["type"] == "sms_send" and command["payload"]["text"] == "[AI 현장눈 알림] " + ACTION["text"]
        ws.send_json(result(command))
        assert ws.receive_json()["type"] == "ack"
        for _ in range(100):
            page = client.get("/api/v1/monitor-alerts", headers=setup["headers"]).json()
            if page["alerts"] and page["alerts"][0]["sms_status"] == "sent":
                break
            time.sleep(0.02)
        assert len(page["alerts"]) == 1 and page["alerts"][0]["sms_status"] == "sent"


@pytest.mark.asyncio
async def test_two_independent_consumers_claim_once(clock: list[datetime]) -> None:
    from server.app.monitor_sms import MonitorSms
    store, sms, ws, row, sender = await triggered(clock)
    await asyncio.gather(sender.process_batch(), MonitorSms(store, sms).process_batch())
    assert len(ws.messages) == 1
    store.conn.close()


def test_legacy_db_column_and_request_hash_preserved(clock: list[datetime], tmp_path: Path) -> None:
    from server.app.db import Database
    path = str(tmp_path / "legacy.db")
    store = Database(path)
    store.upsert_device("phone001", "synthetic")
    request = MonitorCreate(device_id="phone001", condition_text="사람 존재", mode="event_driven", duration_seconds=1800)
    first, _ = MonitorService(store).create(request, "legacy", None)
    store.conn.execute("ALTER TABLE monitor_jobs DROP COLUMN sms_action_json")
    store.conn.commit()
    store.conn.close()
    reopened = Database(path)
    row, created = MonitorService(reopened).create(request, "legacy", None)
    assert not created and first["job_id"] == row["job_id"] and row["sms_action"] is None
    assert reopened.conn.execute("select count(*) from monitor_sms_actions").fetchone()[0] == 0
    reopened.conn.close()


@pytest.mark.asyncio
async def test_sms_registration_retry_offline_returns_existing(clock: list[datetime]) -> None:
    store, sms, ws = await environment()
    request = MonitorCreate(device_id="phone001", condition_text="사람 존재", mode="event_driven", duration_seconds=1800, sms_action=ACTION)
    jobs = MonitorService(store)
    await jobs.validate_sms_registration(request, "retry", None, sms.manager)
    first, _ = jobs.create(request, "retry", None)
    await sms.manager.unregister("phone001", ws)
    await jobs.validate_sms_registration(request, "retry", None, sms.manager)
    row, created = jobs.create(request, "retry", None)
    assert not created and row["job_id"] == first["job_id"]
    store.conn.close()


UNQUOTED_PROMPTS = [
    "1분마다 30분 동안 phone001 에서 사람이 발견되면, 010-0000-0000으로 사람이 발견되었다는 문자를 보내는 감시를 등록해.",
    "1분마다 30분 동안 phone001 에서 사람이 발견되면 알려주는 감시를 등록해. 감시 알림이 발생하면 010-0000-0000으로 문자를 보내줘.",
]


@pytest.mark.parametrize("prompt", UNQUOTED_PROMPTS, ids=["unquoted_content", "condition_summary"])
def test_llm_composed_monitor_sms_body_is_not_rejected_for_missing_quotes(prompt: str) -> None:
    from server.app.monitor_sms import SmsAction, validate_instruction
    validate_instruction(prompt, SmsAction(**ACTION), "phone001", [{"device_id": "phone001"}])


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt", UNQUOTED_PROMPTS, ids=["unquoted_content", "condition_summary"])
async def test_native_unquoted_sms_registration_and_periodic_dispatch(periodic_ctx: dict, llm: dict,
                                                                      match: None, monkeypatch: pytest.MonkeyPatch,
                                                                      prompt: str) -> None:
    from server.app.agent import AgentService
    from server.app.agent_monitor import AgentRequest
    from server.app.monitor_sms import MonitorSms
    from server.app.sms import SmsService
    ctx = periodic_ctx
    store, manager = ctx["store"], ctx["service"].manager
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 2)
    ws = QuerySocket(ctx)
    await manager.register("phone001", ws)
    await manager.mark_hello("phone001", ws, extensions={"sms_v1"})
    sms = SmsService(manager)
    composed = "phone001에서 사람이 발견되었습니다."
    values = {"device_id": "phone001", "condition_text": "사람이 존재함", "mode": "periodic_query",
              "interval_seconds": 60, "duration_seconds": 1800, "sms_action": {**ACTION, "text": composed}}
    llm["replies"] = [[call("create_monitor_job", json.dumps(values))], "감시를 등록했습니다."]
    events = await collect(AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), None))
    assert events[-1]["type"] == "done"
    rows = MonitorService(store).list(None)
    assert len(rows) == 1 and rows[0]["sms_action"]
    raw = store.conn.execute("select sms_action_json from monitor_jobs").fetchone()[0]
    assert json.loads(raw)["text"] == composed
    assert not ws.messages
    for index in range(2):
        ctx["clock"][0] += timedelta(seconds=60)
        await ctx["runner"].tick()
        await ctx["runner"].drain()
        assert store.conn.execute("select count(*) from monitor_alerts").fetchone()[0] == index
    await MonitorSms(store, sms).process_batch()
    commands = [m for m in ws.messages if m["type"] == "sms_send"]
    assert len(commands) == 1 and commands[0]["payload"]["text"] == "[AI 현장눈 알림] " + composed
    assert commands[0]["payload"]["to"] == "+821000000000"


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["number", "multiple_numbers", "sender", "missing_action", "blank", "too_long", "no_sms", "negative", "explanation"])
async def test_unquoted_sms_keeps_explicit_authorization_and_body_limits(clock: list[datetime], mutation: str) -> None:
    from server.app.agent_tools import ToolError
    store, sms, ws = await environment()
    prompt, action = UNQUOTED_PROMPTS[0], dict(ACTION)
    if mutation == "number":
        action["to"] = "010-0000-0001"
    elif mutation == "multiple_numbers":
        prompt += " 010-0000-0001에도 보내줘."
    elif mutation == "sender":
        store.upsert_device("phone002", "synthetic")
        action["device_id"] = "phone002"
    elif mutation == "blank":
        action["text"] = "   "
    elif mutation == "too_long":
        action["text"] = "가" * 501
    elif mutation == "no_sms":
        prompt = "1분마다 30분 동안 phone001에서 사람이 발견되면 알려주는 감시를 등록해."
    elif mutation == "negative":
        prompt += " 문자는 보내지 마."
    elif mutation == "explanation":
        prompt += " 라는 요청의 예시를 설명해줘."
    values = {"device_id": "phone001", "condition_text": "사람 존재", "mode": "periodic_query",
              "interval_seconds": 60, "duration_seconds": 1800}
    if mutation != "missing_action":
        values["sms_action"] = action
    with pytest.raises(ToolError):
        MonitorTools(store, None, prompt, MonitorContext(), str(uuid4())).execute("create_monitor_job", values)
    assert not MonitorService(store).list(None) and not ws.messages
    store.conn.close()


@pytest.mark.parametrize("quoted", ["''", '""', "'다른 본문'", '"다른 본문"'])
def test_explicit_quoted_sms_body_cannot_be_replaced_by_generated_text(quoted: str) -> None:
    from server.app.agent_tools import ToolError
    from server.app.monitor_sms import SmsAction, validate_instruction
    prompt = UNQUOTED_PROMPTS[1].replace("문자를 보내줘", quoted + "라고 문자를 보내줘")
    with pytest.raises(ToolError):
        validate_instruction(prompt, SmsAction(**ACTION), "phone001", [{"device_id": "phone001"}])
