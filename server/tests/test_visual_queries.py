"""Stage 3 query tool: existing wire contract and bounded Agent waits."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from server.app import auth, config
from server.app.connections import ConnectionManager
from server.app.db import Database, utcnow_iso
from server.app.queries import QueryService, VisualAnalysisTool
from .test_agent import call, collect, llm  # reuse native SDK MockTransport fixture


class Socket:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.sent = asyncio.Event()

    async def send_text(self, raw: str) -> None:
        self.messages.append(json.loads(raw))
        self.sent.set()


@pytest.fixture()
def authorization(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    return "Bearer " + auth.login(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)


async def environment() -> tuple[Database, QueryService, Socket]:
    db = Database(":memory:")
    db.upsert_device("phone001", "token")
    manager = ConnectionManager()
    ws = Socket()
    await manager.register("phone001", ws)
    await manager.mark_hello("phone001", ws)
    return db, QueryService(manager), ws


def complete(db: Database, service: QueryService, rid: str, device: str = "phone001") -> None:
    payload = {"status": "success", "answer": "작업자 1명", "capture_timestamp": "2026-10-30T12:00:00+09:00", "inference_ms": 50}
    q = db.get_query(rid)
    if q and q["device_id"] == device and db.finish_query(rid, "completed", payload["answer"], None):
        service.record_result(device, rid, payload, utcnow_iso())


@pytest.mark.asyncio
async def test_visual_success_and_busy(authorization: str) -> None:
    db, service, ws = await environment()
    tool = VisualAnalysisTool(db, service)
    task = asyncio.create_task(tool.request_visual_analysis("phone001", "현재 사람?", authorization=authorization))
    await ws.sent.wait()
    q = ws.messages[0]
    assert q["payload"]["capture_mode"] == "fresh_frame" and q["type"] == "query"
    assert db.get_query(q["request_id"])["status"] == "pending"
    busy = await tool.request_visual_analysis("phone001", "두 번째", authorization=authorization)
    assert busy["error_code"] == "DEVICE_BUSY" and len(ws.messages) == 1
    complete(db, service, q["request_id"], "another")
    assert not task.done()
    complete(db, service, q["request_id"])
    result = await task
    assert result["status"] == "completed" and result["answer"] == "작업자 1명"
    assert result["prompt"] == "현재 사람?" and result["capture_timestamp"] == "2026-10-30T12:00:00+09:00"
    assert result["inference_ms"] == 50 and result["request_id"] == q["request_id"]
    assert result["received_at"] and not service.pending


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,code", [("timeout", "QUERY_TIMEOUT"), ("disconnect", "DEVICE_OFFLINE"), ("device-error", "CAMERA_UNAVAILABLE"), ("cancel", "INTERNAL_ERROR")])
async def test_failure_cleanup_and_late_results(authorization: str, monkeypatch: pytest.MonkeyPatch, mode: str, code: str) -> None:
    db, service, ws = await environment()
    monkeypatch.setattr(config, "AGENT_VISUAL_TIMEOUT_SEC", 0.04 if mode == "timeout" else 2)
    task = asyncio.create_task(VisualAnalysisTool(db, service).request_visual_analysis("phone001", "질문", authorization=authorization))
    await ws.sent.wait()
    rid = ws.messages[0]["request_id"]
    if mode == "disconnect":
        db.fail_device_queries("phone001")
    elif mode == "device-error":
        db.finish_query(rid, "failed", None, code)
    elif mode == "cancel":
        task.cancel()
    if mode == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        result = await task
        assert result["error_code"] == code
    assert not service.pending and db.get_query(rid)["error_code"] == code
    complete(db, service, rid)
    assert db.get_query(rid)["status"] != "completed"


@pytest.mark.asyncio
async def test_offline_auth_and_validation(authorization: str) -> None:
    from server.app.agent_tools import ToolError

    db = Database(":memory:")
    tool = VisualAnalysisTool(db, QueryService(ConnectionManager()))
    for header in (None, "Bearer invalid"):
        with pytest.raises(ToolError):
            await tool.request_visual_analysis("phone001", "질문", authorization=header)
    for device, prompt in [("bad/id", "질문"), ("phone001", " "), ("phone001", "x" * 2001)]:
        with pytest.raises(ToolError):
            await tool.request_visual_analysis(device, prompt, authorization=authorization)
    assert (await tool.request_visual_analysis("phone001", "질문", authorization=authorization))["error_code"] == "DEVICE_OFFLINE"
    db.upsert_device("phone001", "token")
    assert (await tool.request_visual_analysis("phone001", "질문", authorization=authorization))["error_code"] == "DEVICE_OFFLINE"
    assert db.conn.execute("SELECT COUNT(*) FROM queries").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_two_devices_out_of_order(authorization: str) -> None:
    db, service, first = await environment()
    db.upsert_device("phone002", "token2")
    second = Socket()
    await service.manager.register("phone002", second)
    await service.manager.mark_hello("phone002", second)
    tool = VisualAnalysisTool(db, service)
    a = asyncio.create_task(tool.request_visual_analysis("phone001", "A", authorization=authorization))
    b = asyncio.create_task(tool.request_visual_analysis("phone002", "B", authorization=authorization))
    await asyncio.gather(first.sent.wait(), second.sent.wait())
    complete(db, service, second.messages[0]["request_id"], "phone002")
    complete(db, service, first.messages[0]["request_id"])
    ra, rb = await asyncio.gather(a, b)
    assert ra["device_id"] == "phone001" and rb["device_id"] == "phone002"
    assert ra["request_id"] != rb["request_id"] and not service.pending


def test_expired_results_ignored_before_sweep(setup: dict) -> None:
    # DB terminal protection is preserved even before the periodic timeout sweep.
    from .conftest import DEVICE_TOKEN, do_hello, env

    c, h = setup["client"], setup["headers"]
    url = "/ws/v1/devices/phone001"
    with c.websocket_connect(url, headers={"Authorization": "Bearer " + DEVICE_TOKEN}) as ws:
        do_hello(ws)
        rid = c.post("/api/v1/devices/phone001/queries", headers=h, json={"prompt": "Q"}).json()["request_id"]
        ws.receive_text()
        with setup["main"].db.conn:
            setup["main"].db.conn.execute("UPDATE queries SET expires_at=? WHERE request_id=?", ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), rid))
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={"status": "success", "answer": "late", "capture_timestamp": utcnow_iso(), "inference_ms": 1})))
        # A committed report ACK is a barrier for the preceding result message.
        from .conftest import good_report
        ws.send_text(json.dumps(env(payload=good_report())))
        ws.receive_text()
        assert c.get("/api/v1/queries/" + rid, headers=h).json()["status"] == "timed_out"


@pytest.mark.parametrize("mode", ["success", "offline", "timeout", "busy"])
def test_agent_native_tool_websocket_round_trip(setup: dict, llm: dict, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from .conftest import DEVICE_TOKEN, do_hello, env

    c, h, main = setup["client"], setup["headers"], setup["main"]
    monkeypatch.setattr(config, "AGENT_VISUAL_TIMEOUT_SEC", 0.1 if mode == "timeout" else 2)
    llm["replies"] = [[call("request_visual_analysis", json.dumps({"device_id": "phone001", "prompt": "현재 사람이 있는가?"}))], "작업자 1명이 관찰됩니다."]
    with ThreadPoolExecutor(max_workers=1) as executor:
        with c.websocket_connect("/ws/v1/devices/phone001", headers={"Authorization": "Bearer " + DEVICE_TOKEN}) as ws:
            do_hello(ws)
            if mode == "busy":
                assert c.post("/api/v1/devices/phone001/queries", headers=h, json={"prompt": "기존 관리자 질의"}).status_code == 202
                ws.receive_text()
            future = executor.submit(c.post, "/api/v1/agent", headers=h, json={"prompt": "phone001의 현재 현장 상황을 확인해 줘."})
            if mode != "busy":
                query = json.loads(ws.receive_text())
                if mode == "success":
                    ws.send_text(json.dumps(env(type_="ack", request_id=query["request_id"], payload={"ack_message_id": query["message_id"], "status": "accepted"})))
                    ws.send_text(json.dumps(env(type_="query_result", request_id=query["request_id"], payload={"status": "success", "answer": "작업자 1명", "capture_timestamp": "2026-10-30T12:00:00+09:00", "inference_ms": 50})))
                elif mode == "offline":
                    ws.close()
            response = future.result(timeout=10)
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert events[-1]["type"] == "done" and not main.query_service.pending
        tool_result = json.loads(llm["bodies"][1]["messages"][-1]["content"])
        if mode == "success":
            assert tool_result["answer"] == "작업자 1명" and tool_result["inference_ms"] == 50
            assert tool_result["capture_timestamp"] == "2026-10-30T12:00:00+09:00"
            assert "2026-10-30T12:00:00+09:00" in response.text
        else:
            expected = {"offline": "DEVICE_OFFLINE", "timeout": "QUERY_TIMEOUT", "busy": "DEVICE_BUSY"}[mode]
            assert tool_result["error_code"] == expected
            assert "현재 상황을 판단할 수 없습니다" in response.text


@pytest.mark.asyncio
async def test_stale_socket_cannot_complete_query(monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import main

    db, service, old = await environment()
    monkeypatch.setattr(main, "db", db)
    monkeypatch.setattr(main, "manager", service.manager)
    monkeypatch.setattr(main, "query_service", service)
    replacement = Socket()
    await service.manager.register("phone001", replacement)
    await service.manager.mark_hello("phone001", replacement)
    row = await service.submit(db, "phone001", "Q", 60)
    payload = {"status": "success", "answer": "stale", "capture_timestamp": utcnow_iso(), "inference_ms": 1}
    await main._handle_device_message("phone001", old, {"type": "query_result", "request_id": row["request_id"], "payload": payload})
    assert db.get_query(row["request_id"])["status"] == "pending"
    await main._handle_device_message("phone001", replacement, {"type": "query_result", "request_id": row["request_id"], "payload": payload})
    assert db.get_query(row["request_id"])["status"] == "completed"


@pytest.mark.asyncio
async def test_overall_agent_timeout_cleans_visual_wait(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.agent import AgentService
    from server.app.analysis import AnalysisRequest

    db, service, ws = await environment()
    monkeypatch.setattr(config, "AGENT_TIMEOUT_SEC", 0.08)
    monkeypatch.setattr(config, "AGENT_VISUAL_TIMEOUT_SEC", 2)
    llm["replies"] = [[call("request_visual_analysis", json.dumps({"device_id": "phone001", "prompt": "현재?"}))]]
    events = await collect(AgentService(asyncio.Lock(), service).events(db, AnalysisRequest(prompt="현재?"), authorization))
    assert events[-1]["code"] == "AGENT_TIMEOUT"
    assert not service.pending and len(ws.messages) == 1
    assert db.get_query(ws.messages[0]["request_id"])["status"] == "failed"


@pytest.mark.asyncio
async def test_visual_call_limit(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app.agent import AgentService
    from server.app.analysis import AnalysisRequest

    db, service, ws = await environment()
    monkeypatch.setattr(config, "AGENT_MAX_VISUAL_CALLS", 1)
    args = json.dumps({"device_id": "phone001", "prompt": "현재?"})
    llm["replies"] = [[call("request_visual_analysis", args)], [call("request_visual_analysis", args, "call-2")], "답변"]
    task = asyncio.create_task(collect(AgentService(asyncio.Lock(), service).events(db, AnalysisRequest(prompt="현재?"), authorization)))
    await ws.sent.wait()
    complete(db, service, ws.messages[0]["request_id"])
    terminal = (await task)[-1]
    assert terminal["type"] == "error" and terminal["code"] == "AGENT_LIMIT" and terminal["partial"]
    assert len(ws.messages) == 1
    assert len(llm["bodies"]) == 2  # no extra model call after hitting the limit


@pytest.mark.asyncio
async def test_send_failure_cleanup(authorization: str) -> None:
    class BrokenSocket(Socket):
        async def send_text(self, raw: str) -> None:
            raise ConnectionError("private socket details")

    db, service, _ = await environment()
    ws = BrokenSocket()
    await service.manager.register("phone001", ws)
    await service.manager.mark_hello("phone001", ws)
    result = await VisualAnalysisTool(db, service).request_visual_analysis("phone001", "Q", authorization=authorization)
    assert result["error_code"] == "DEVICE_OFFLINE" and not service.pending
    assert db.get_query(result["request_id"])["status"] == "failed"


def test_visual_schema_rejects_camera_commands() -> None:
    from pydantic import ValidationError
    from server.app.agent_tools import VisualAnalysisArgs

    with pytest.raises(ValidationError):
        VisualAnalysisArgs.model_validate({"device_id": "phone001", "prompt": "Q", "camera_settings": {"zoom": 2}})
