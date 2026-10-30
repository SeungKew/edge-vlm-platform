"""J5 authenticated persistent alert history, read marks and refresh SSE."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest

from server.app import auth, config, monitor_jobs
from server.app.db import Database, _lock
from server.app.monitor_alerts import MonitorAlerts


def seed(setup: dict, count: int = 1) -> list[str]:
    client, headers = setup["client"], setup["headers"]
    job = client.post("/api/v1/monitor-jobs", headers={**headers, "Idempotency-Key": str(uuid4())}, json={
        "device_id": "phone001", "condition_text": "통로 장애 <img src=x>", "mode": "event_driven",
        "duration_seconds": 3600}).json()
    now = monitor_jobs.utcnow().isoformat()
    ids = []
    with _lock, setup["main"].db.conn:
        for index in range(count):
            rid, aid = str(uuid4()), str(uuid4())
            setup["main"].db.conn.execute("INSERT INTO monitor_runs(run_id,job_id,observation_id,device_id,match,evidence,reason,evaluated_at,observed_at) "
                "VALUES (?,?,?,'phone001','true','통로 상자','관찰 근거',?,?)", (rid, job["job_id"], str(index), now, now))
            setup["main"].db.conn.execute("INSERT INTO monitor_alerts(alert_id,job_id,run_id,created_at) VALUES (?,?,?,?)", (aid, job["job_id"], rid, now))
            ids.append(aid)
    return ids


def test_history_read_and_reopen(setup: dict) -> None:
    ids = seed(setup, 3)
    c, h = setup["client"], setup["headers"]
    url = "/api/v1/monitor-alerts"
    page = c.get(url, headers=h, params={"unread_only": True, "limit": 2}).json()
    assert len(page["alerts"]) == 2 and page["has_more"] and page["unread_count"] == 3
    item = page["alerts"][0]
    assert item["device_name"] == "test phone" and item["connection_state"] == "offline"
    assert item["observed_at"] and item["evidence"] == "통로 상자" and item["condition_text"]
    second = c.get(url, headers=h, params={"before_id": page["next_before_id"], "limit": 2}).json()
    assert len(second["alerts"]) == 1 and not second["has_more"]
    assert {a["alert_id"] for a in page["alerts"] + second["alerts"]} == set(ids)
    response = c.post(f"{url}/{ids[0]}/read", headers=h)
    assert response.status_code == 200 and response.json()["read_at"]
    assert c.post(f"{url}/{ids[0]}/read", headers=h).json()["read_at"] == response.json()["read_at"]
    assert len(c.get(url, headers=h, params={"unread_only": True}).json()["alerts"]) == 2
    assert len(c.get(url, headers=h).json()["alerts"]) == 3
    reopened = Database(setup["db_path"])
    try:
        persisted = MonitorAlerts(reopened).list(h["Authorization"], unread_only=False)
        assert persisted["unread_count"] == 2
        assert next(a for a in persisted["alerts"] if a["alert_id"] == ids[0])["read_at"] == response.json()["read_at"]
    finally:
        reopened.conn.close()


def test_permissions_and_invalid_cursor(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    aid = seed(setup)[0]
    c, h = setup["client"], setup["headers"]
    url = "/api/v1/monitor-alerts"
    for path in (url, url + "/stream"):
        assert c.get(path).status_code == 401
        assert c.get(path, headers={"Authorization": "Bearer bad"}).status_code == 403
    assert c.post(f"{url}/{aid}/read").status_code == 401
    for params in ({"limit": 0}, {"limit": 201}, {"before_id": "not-uuid"}):
        assert c.get(url, headers=h, params=params).status_code == 422
    monkeypatch.setattr(config, "ADMIN_USERNAME", "another-admin")
    assert c.get(url, headers=h).json()["alerts"] == []
    assert c.get(url, headers=h).json()["unread_count"] == 0
    assert c.get(url, headers=h, params={"before_id": aid}).status_code == 404
    assert c.post(f"{url}/{aid}/read", headers=h).status_code == 404
    assert c.post(f"{url}/{uuid4()}/read", headers=h).status_code == 404
    assert c.get(url + "/stream?token=bad").status_code == 401


class Request:
    def __init__(self) -> None:
        self.closed = False

    async def is_disconnected(self) -> bool:
        return self.closed


@pytest.mark.asyncio
async def test_stream_refresh_reconnect_read_and_revocation(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import monitor_alerts
    monkeypatch.setattr(monitor_alerts, "STREAM_INTERVAL_SEC", 0.01)
    service = MonitorAlerts(setup["main"].db)
    request = Request()
    authorization = setup["headers"]["Authorization"]
    stream = service.events(authorization, request)
    assert '"type": "monitor_refresh"' in await anext(stream)
    aid = seed(setup)[0]
    update = await asyncio.wait_for(anext(stream), 1)
    assert json.loads(update.removeprefix("data: "))["type"] == "monitor_refresh"
    service.read(aid, authorization)
    assert '"type": "monitor_refresh"' in await asyncio.wait_for(anext(stream), 1)
    await stream.aclose()
    again = service.events(authorization, request)
    assert '"type": "monitor_refresh"' in await anext(again)
    auth.logout(authorization)
    assert '"type": "error"' in await asyncio.wait_for(anext(again), 1)
    with pytest.raises(StopAsyncIteration):
        await anext(again)


@pytest.mark.asyncio
async def test_stream_closed_or_owner_changed(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    service = MonitorAlerts(setup["main"].db)
    request = Request()
    stream = service.events(setup["headers"]["Authorization"], request)
    await anext(stream)
    request.closed = True
    with pytest.raises(StopAsyncIteration):
        await anext(stream)
    request.closed = False
    stream = service.events(setup["headers"]["Authorization"], request)
    await anext(stream)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "other-owner")
    assert '"type": "error"' in await anext(stream)
    await stream.aclose()


def test_unread_pagination_anchor_survives_read(setup: dict) -> None:
    seed(setup, 5)
    c, h = setup["client"], setup["headers"]
    path = "/api/v1/monitor-alerts"
    first = c.get(path, headers=h, params={"limit": 2, "unread_only": True}).json()
    cursor = first["next_before_id"]
    assert c.post(f"{path}/{cursor}/read", headers=h).status_code == 200
    second = c.get(path, headers=h, params={"limit": 2, "unread_only": True, "before_id": cursor}).json()
    assert len(second["alerts"]) == 2 and second["unread_count"] == 4
    assert not ({a["alert_id"] for a in first["alerts"]} & {a["alert_id"] for a in second["alerts"]})


@pytest.mark.asyncio
async def test_unchanged_or_other_owner_alerts_do_not_emit_refresh(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import monitor_alerts
    monkeypatch.setattr(monitor_alerts, "STREAM_INTERVAL_SEC", 0.001)
    service = MonitorAlerts(setup["main"].db)
    stream = service.events(setup["headers"]["Authorization"], Request())
    await anext(stream)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "other-owner")
    seed(setup)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    assert await asyncio.wait_for(anext(stream), 1) == ": keepalive\n\n"
    await stream.aclose()


def test_service_calls_recheck_auth(setup: dict) -> None:
    from fastapi import HTTPException
    service = MonitorAlerts(setup["main"].db)
    for operation in (lambda: service.list(None), lambda: service.read(str(uuid4()), None)):
        with pytest.raises(HTTPException) as error:
            operation()
        assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_actual_http_sse_receives_websocket_alert_and_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib
    import inspect
    import socket
    import threading
    import time
    import httpx
    import uvicorn
    import websockets
    from .conftest import env, good_report, hello_msg

    path = str(tmp_path / "sse.db")
    monkeypatch.setattr(config, "DB_PATH", path)
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "synthetic")
    initial = Database(path)
    initial.upsert_device("phone001", "synthetic-device")
    initial.conn.close()
    from server.app import main
    importlib.reload(main)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{listener.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(main.app, log_level="warning", ws="websockets-sansio"))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline
            await asyncio.sleep(0.01)
        async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=5) as client:
            token = (await client.post("/api/v1/auth/login", json={"username": "admin", "password": "synthetic"})).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            response = await client.post("/api/v1/monitor-jobs", headers={**headers, "Idempotency-Key": str(uuid4())}, json={
                "device_id": "phone001", "condition_text": "person_count > 0", "mode": "event_driven", "duration_seconds": 60, "confirmations": 1})
            assert response.status_code == 201
            async with client.stream("GET", "/api/v1/monitor-alerts/stream", headers=headers) as feed:
                assert feed.status_code == 200 and feed.headers["content-type"].startswith("text/event-stream")
                assert feed.headers["cache-control"] == "no-store"
                lines = feed.aiter_lines()
                async def event() -> dict:
                    async for line in lines:
                        if line.startswith("data: "):
                            return json.loads(line[6:])
                    raise AssertionError("SSE closed unexpectedly")
                assert (await asyncio.wait_for(event(), 3))["type"] == "monitor_refresh"
                key = "additional_headers" if "additional_headers" in inspect.signature(websockets.connect).parameters else "extra_headers"
                async with websockets.connect(base.replace("http://", "ws://") + "/ws/v1/devices/phone001",
                    **{key: {"Authorization": "Bearer synthetic-device"}}) as ws:
                    await ws.send(json.dumps(hello_msg()))
                    assert json.loads(await ws.recv())["type"] == "hello_ack"
                    await ws.send(json.dumps(env(payload={**good_report(), "person_count": 1})))
                    assert json.loads(await ws.recv())["type"] == "ack"
                    assert (await asyncio.wait_for(event(), 3))["type"] == "monitor_refresh"
                    alerts = (await client.get("/api/v1/monitor-alerts?unread_only=true", headers=headers)).json()
                    assert alerts["unread_count"] == 1 and len(alerts["alerts"]) == 1
                    aid = alerts["alerts"][0]["alert_id"]
                    assert (await client.post(f"/api/v1/monitor-alerts/{aid}/read", headers=headers)).status_code == 200
                    assert (await asyncio.wait_for(event(), 3))["type"] == "monitor_refresh"
                    assert (await client.get("/api/v1/monitor-alerts?unread_only=true", headers=headers)).json()["alerts"] == []
    finally:
        server.should_exit = True
        await asyncio.to_thread(thread.join, 5)
        listener.close()
        if main.db is not None and not thread.is_alive():
            main.db.conn.close()
