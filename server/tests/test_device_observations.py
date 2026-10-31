"""E-22 read projection: no synthesized report/event and no alert requirement."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from server.app import config
from server.app.db import Database
from server.app.monitor_jobs import MonitorCreate, MonitorService
from .conftest import good_report
from .test_monitor_periodic import ctx, match, job, Socket, connect  # noqa: F401


def monitor_answer(setup: dict, received_at: str, *, status: str = "completed") -> tuple[str, str]:
    store = setup["main"].get_db()
    job = MonitorService(store).create(MonitorCreate(device_id="phone001", condition_text="사람이 있으면",
        mode="periodic_query", interval_seconds=180, duration_seconds=1800), str(uuid4()), setup["headers"]["Authorization"])[0]
    rid = str(uuid4())
    store.create_query(rid, "phone001", "private condition", (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat())
    store.finish_query(rid, status, "감시 원문 <img src=x onerror=alert(1)>" if status == "completed" else None,
                       None if status == "completed" else "CAMERA_UNAVAILABLE")
    with store.conn:
        store.conn.execute("UPDATE queries SET completed_at=? WHERE request_id=?", (received_at, rid))
        store.conn.execute("INSERT INTO monitor_checks(check_id,job_id,generation,request_id,scheduled_at,started_at,status,answer,capture_timestamp,received_at)"
                           " VALUES (?,?,0,?,?,?,'done',?,?,?)", (str(uuid4()), job["job_id"], rid, received_at, received_at,
                           "감시 원문 <img src=x onerror=alert(1)>" if status == "completed" else None,
                           "2026-10-31T03:00:00Z", received_at))
    return job["job_id"], rid


def report(store: Database, when: str, kind: str = "report") -> None:
    mid = str(uuid4())
    payload = good_report("주기 원문") if kind == "report" else {
        "text": "이벤트 원문", "event_code": "person_present", "severity": "info", "capture_timestamp": when}
    store.insert_message("phone001", mid, kind, payload, when)
    with store.conn:
        store.conn.execute("UPDATE messages SET received_at=? WHERE message_id=?", (when, mid))


def latest(setup: dict) -> dict | None:
    response = setup["client"].get("/api/v1/devices", headers=setup["headers"])
    assert response.status_code == 200
    return response.json()["devices"][0]["latest_observation"]


def test_monitor_result_shown_without_alert_or_fake_report(setup: dict) -> None:
    job, rid = monitor_answer(setup, "2026-10-31T03:01:00Z")
    item = latest(setup)
    assert item["source"] == "monitor_query" and item["type"] == "query_result"
    assert item["job_id"] == job and item["request_id"] == rid
    assert item["payload"]["answer"].startswith("감시 원문")
    assert item["payload"]["capture_timestamp"] == "2026-10-31T03:00:00Z"
    assert item["device_timestamp"] is None  # Original result-envelope timestamp is not persisted.
    assert item["received_at"] == "2026-10-31T03:01:00Z"
    assert "private condition" not in str(item)
    store = setup["main"].get_db()
    assert store.conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0
    assert store.conn.execute("SELECT COUNT(*) FROM monitor_alerts").fetchone()[0] == 0
    assert setup["client"].get("/api/v1/reports", headers=setup["headers"]).json()["reports"] == []


@pytest.mark.parametrize("kind", ["report", "event"])
def test_latest_received_wins_across_sources(setup: dict, kind: str) -> None:
    store = setup["main"].get_db()
    report(store, "2026-10-31T03:00:00Z", kind)
    monitor_answer(setup, "2026-10-31T03:01:00Z")
    assert latest(setup)["source"] == "monitor_query"
    report(store, "2026-10-31T03:02:00Z", kind)
    assert latest(setup)["source"] == kind


def test_failed_manual_and_other_owner_results_excluded(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    store = setup["main"].get_db()
    assert latest(setup) is None
    monitor_answer(setup, "2026-10-31T03:01:00Z", status="failed")
    rid = str(uuid4())
    store.create_query(rid, "phone001", "manual", "2026-10-31T04:00:00Z")
    store.finish_query(rid, "completed", "manual answer", None)
    assert latest(setup) is None
    monitor_answer(setup, "2026-10-31T03:02:00Z")
    assert latest(setup)["source"] == "monitor_query"
    monkeypatch.setattr(config, "ADMIN_USERNAME", "other-admin")
    assert latest(setup) is None


@pytest.mark.asyncio
async def test_actual_periodic_result_visible_before_confirmations(ctx: dict, match: None) -> None:
    item = job(ctx, confirmations=2)
    ws = Socket(ctx)
    await connect(ctx, ws)
    ctx["clock"][0] += timedelta(seconds=30)
    await ctx["runner"].tick()
    await ctx["runner"].drain()
    store = ctx["store"]
    assert store.conn.execute("SELECT COUNT(*) FROM monitor_alerts").fetchone()[0] == 0
    observation = store.latest_device_observations("local-dev")["phone001"]
    assert observation["source"] == "monitor_query" and observation["job_id"] == item["job_id"]
    assert observation["payload"]["answer"] == "통로가 막혔습니다."
    assert observation["request_id"] == ws.messages[0]["request_id"]
