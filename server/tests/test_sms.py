"""SMS-P-01~10/12: synthetic sockets only; never sends a real SMS."""
from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from server.app import auth, config, protocol
from server.app.agent_tools import ToolError
from server.app.connections import ConnectionManager
from server.app.db import Database
from server.app.sms import SmsService
from server.app.agent_sms import SmsTools
from .conftest import DEVICE_TOKEN, env, hello_msg


class Socket:
    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.fail = False

    async def send_text(self, raw: str) -> None:
        self.messages.append(json.loads(raw))
        if self.fail:
            raise OSError("sensitive transport data")


async def environment() -> tuple[Database, SmsService, Socket]:
    store = Database(":memory:")
    store.upsert_device("phone001", "synthetic")
    manager = ConnectionManager()
    ws = Socket()
    await manager.register("phone001", ws)
    await manager.mark_hello("phone001", ws, extensions={"sms_v1"})
    return store, SmsService(manager), ws


async def submit(store: Database, service: SmsService, key: str = "turn1") -> dict:
    return await service.submit(store, "phone001", "+821023773999", "합성 문자 " + key, owner="admin", key=key)


def result(command: dict, status: str = "sent") -> dict:
    payload = {"command_message_id": command["message_id"], "status": status,
               "processed_at": protocol.now_iso()}
    if status != "sent":
        payload.update(error_code={"unknown": "SMS_STATUS_UNKNOWN", "expired": "SMS_EXPIRED",
                                   "failed": "SMS_SEND_FAILED"}[status], error_message="합성 결과")
    return env(type_="sms_result", request_id=command["request_id"], payload=payload)


@pytest.mark.asyncio
@pytest.mark.parametrize("body,expected", [
    ("합성 알림", "[AI 현장눈 알림] 합성 알림"),
    ("[AI 현장눈 알림] 합성 알림", "[AI 현장눈 알림] 합성 알림"),
    ("가" * (500 - len("[AI 현장눈 알림] ")), "[AI 현장눈 알림] " + "가" * (500 - len("[AI 현장눈 알림] "))),
], ids=["plain", "already-tagged", "500-characters"])
async def test_sms_sender_tag(body: str, expected: str) -> None:
    store, service, ws = await environment()
    first = await service.submit(store, "phone001", "+821023773999", body, owner="admin", key="tag")
    assert ws.messages[0]["payload"]["text"] == expected
    assert store.conn.execute("SELECT body FROM sms_requests").fetchone()[0] == body
    assert (await service.submit(store, "phone001", "+821023773999", body, owner="admin", key="tag"))["request_id"] == first["request_id"]
    assert len(ws.messages) == 1


@pytest.mark.asyncio
async def test_sms_sender_tag_overflow_does_not_dispatch() -> None:
    store, service, ws = await environment()
    with pytest.raises(ToolError, match="태그 포함") as exc:
        await service.submit(store, "phone001", "+821023773999", "가" * (501 - len("[AI 현장눈 알림] ")),
                             owner="admin", key="overflow")
    assert exc.value.code == "INVALID_ARGUMENT"
    assert ws.messages == []
    assert store.conn.execute("SELECT COUNT(*) FROM sms_requests").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_dispatch_idempotency_owner_and_restart() -> None:
    store, service, ws = await environment()
    first = await submit(store, service)
    assert ws.messages[0]["type"] == "sms_send"
    assert ws.messages[0]["payload"]["to"] == "+821023773999"
    assert (await submit(store, service))["request_id"] == first["request_id"]
    assert len(ws.messages) == 1
    with pytest.raises(ToolError):
        await service.submit(store, "phone001", "+821023773999", "변경", owner="admin", key="turn1")
    with pytest.raises(ToolError):
        service.get_status(store, first["request_id"], owner="other")
    store.reset_for_startup()
    assert service.get_status(store, first["request_id"], owner="admin")["status"] == "unknown"
    await submit(store, SmsService(service.manager))
    assert len(ws.messages) == 1


@pytest.mark.asyncio
async def test_result_dedup_conflict_and_late_resolution() -> None:
    store, service, ws = await environment()
    row = await submit(store, service)
    unknown = result(ws.messages[0], "unknown")
    assert service.record_result(store, "phone001", unknown) is False
    assert service.record_result(store, "phone001", unknown) is True
    sent = result(ws.messages[0])
    assert service.record_result(store, "phone001", sent) is False
    assert service.record_result(store, "phone001", unknown) is True
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "sent"
    for bad in (result(ws.messages[0], "failed"), {**sent, "payload": {**sent["payload"], "status": "unknown"}}):
        with pytest.raises(ToolError):
            service.record_result(store, "phone001", bad)
    with pytest.raises(ToolError):
        service.record_result(store, "phone002", sent)


@pytest.mark.asyncio
async def test_ack_matching_timeout_and_disconnect() -> None:
    store, service, ws = await environment()
    row = await submit(store, service)
    service.record_ack(store, "phone001", row["request_id"], str(uuid.uuid4()))
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "pending"
    service.record_ack(store, "phone001", row["request_id"], ws.messages[0]["message_id"])
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "accepted"
    service.disconnect(store, "phone001")
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "unknown"
    service.record_ack(store, "phone001", row["request_id"], ws.messages[0]["message_id"])
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "unknown"
    service.record_result(store, "phone001", result(ws.messages[0]))
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "sent"


@pytest.mark.asyncio
async def test_timeouts_rate_limit_and_send_failure() -> None:
    store, service, ws = await environment()
    row = await submit(store, service)
    old = (datetime.now(timezone.utc) - timedelta(seconds=6)).isoformat()
    store.conn.execute("UPDATE sms_requests SET created_at=?", (old,))
    store.conn.commit()
    service.sweep(store)
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "unknown"
    for i in range(1, 5):
        item = await submit(store, service, str(i))
        service.record_result(store, "phone001", result(ws.messages[-1]))
        assert service.get_status(store, item["request_id"], owner="admin")["status"] == "sent"
    with pytest.raises(ToolError, match="한도"):
        await submit(store, service, "over")
    other, other_service, socket = await environment()
    socket.fail = True
    failed = await submit(other, other_service)
    assert failed["status"] == "unknown"
    assert "sensitive" not in json.dumps(failed)
    await submit(other, other_service)
    assert len(socket.messages) == 1


@pytest.mark.asyncio
async def test_unsupported_busy_and_offline() -> None:
    store, service, ws = await environment()
    await submit(store, service)
    with pytest.raises(ToolError):
        await submit(store, service, "busy")
    await service.manager.register("phone001", ws)
    await service.manager.mark_hello("phone001", ws)
    with pytest.raises(ToolError) as exc:
        await submit(store, service, "unsupported")
    assert exc.value.code == "SMS_UNSUPPORTED"
    await service.manager.unregister("phone001", ws)
    with pytest.raises(ToolError) as exc:
        await submit(store, service, "offline")
    assert exc.value.code == "DEVICE_OFFLINE"


@pytest.mark.parametrize("patch", [
    {"status": "completed"}, {"command_message_id": "bad"}, {"processed_at": "2026-10-31"},
    {"status": "failed", "error_code": "SMS_EXPIRED", "error_message": "x"},
    {"status": "unknown", "error_code": "SMS_STATUS_UNKNOWN", "error_message": "x" * 201},
])
def test_wire_validation(patch: dict) -> None:
    command = {"message_id": str(uuid.uuid4()), "request_id": str(uuid.uuid4())}
    message = result(command)
    message["payload"].update(patch)
    assert protocol.validate_payload("sms_result", message["payload"]) == "INVALID_PAYLOAD"
    message["request_id"] = None
    assert protocol.validate_envelope(message, "phone001") == "INVALID_PAYLOAD"


@pytest.mark.parametrize("code", [[], {}, None, 1])
def test_malformed_sms_protocol_error_rejected_without_exception(code: object) -> None:
    assert protocol.validate_payload("error", {"error_code": code, "error_message": "safe"}) == "INVALID_PAYLOAD"


@pytest.mark.asyncio
async def test_agent_sms_authorization_prompt_guard_and_duplicate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    header = "Bearer " + auth.login(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)
    store, service, ws = await environment()
    prompt = 'phone001에서 010-2377-3999로 "현장 확인 바랍니다"라는 문자를 보내줘'
    tools = SmsTools(store, service, header, prompt, "turn1")
    args = {"device_id": "phone001", "to": "010-2377-3999", "text": "현장 확인 바랍니다"}
    first = await tools.send_sms(**args)
    assert (await tools.send_sms(**args))["request_id"] == first["request_id"]
    assert len(ws.messages) == 1
    for bad in ({**args, "to": "010-1111-2222"}, {**args, "device_id": "phone002"}, {**args, "text": "다른 내용"}):
        with pytest.raises(ToolError):
            await tools.send_sms(**bad)
    for user_prompt in ("현재 현장을 확인해", "010-2377-3999로 문자를 보내지 마", "연기가 나면 010-2377-3999로 문자를 보내줘"):
        with pytest.raises(ToolError):
            await SmsTools(store, service, header, user_prompt, "turn2").send_sms(**args)
    auth.logout(header)
    with pytest.raises(ToolError):
        await tools.send_sms(**args)


def test_ws_negotiation_commit_ack_and_reconnect(setup: dict) -> None:
    client, main = setup["client"], setup["main"]
    url = "/ws/v1/devices/phone001"
    headers = {"Authorization": "Bearer " + DEVICE_TOKEN}
    hello = hello_msg()
    hello["payload"]["capabilities"].append("sms_v1")
    with client.websocket_connect(url, headers=headers) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["payload"]["enabled_extensions"] == ["sms_v1"]
        row = client.portal.call(submit, main.get_db(), main.sms_service)
        command = ws.receive_json()
        received = result(command)
        ws.send_json(received)
        assert ws.receive_json()["payload"]["status"] == "accepted"
        assert main.sms_service.get_status(main.get_db(), row["request_id"], owner="admin")["status"] == "sent"
        ws.send_json(received)
        assert ws.receive_json()["payload"]["status"] == "duplicate"
    with client.websocket_connect(url, headers=headers) as ws:
        ws.send_json(hello)
        ws.receive_json()
        ws.send_json(received)
        assert ws.receive_json()["payload"]["status"] == "duplicate"
    with client.websocket_connect(url, headers=headers) as ws:
        ws.send_json(hello_msg())
        assert not ws.receive_json()["payload"].get("enabled_extensions")
        ws.send_json(received)
        assert ws.receive_json()["type"] == "error"


@pytest.mark.asyncio
async def test_result_commit_failure_keeps_request_recoverable() -> None:
    store, service, ws = await environment()
    row = await submit(store, service)
    received = result(ws.messages[0])
    store.conn.execute("CREATE TRIGGER sms_fail BEFORE INSERT ON sms_results BEGIN SELECT RAISE(ABORT,'synthetic'); END")
    store.conn.commit()
    with pytest.raises(sqlite3.IntegrityError):
        service.record_result(store, "phone001", received)
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "pending"
    assert store.conn.execute("SELECT COUNT(*) FROM sms_results").fetchone()[0] == 0
    store.conn.execute("DROP TRIGGER sms_fail")
    assert service.record_result(store, "phone001", received) is False


@pytest.mark.asyncio
async def test_accepted_timeout_protocol_error_and_persisted_recovery(tmp_path: Path) -> None:
    memory, service, ws = await environment()
    store = Database(str(tmp_path / "sms.db"))
    store.upsert_device("phone001", "synthetic")
    row = await submit(store, service)
    command = ws.messages[0]
    service.record_ack(store, "phone001", row["request_id"], command["message_id"])
    old = (datetime.now(timezone.utc) - timedelta(seconds=121)).isoformat()
    store.conn.execute("UPDATE sms_requests SET created_at=?", (old,))
    store.conn.commit()
    assert service.get_status(store, row["request_id"], owner="admin")["status"] == "unknown"
    store.conn.close()
    reopened = Database(str(tmp_path / "sms.db"))
    reopened.reset_for_startup()
    service.record_result(reopened, "phone001", result(command))
    assert service.get_status(reopened, row["request_id"], owner="admin")["status"] == "sent"
    error = protocol.build_error("phone001", "INTERNAL_ERROR", "safe", command["message_id"], row["request_id"])
    assert service.record_error(reopened, "phone001", error)
    assert service.get_status(reopened, row["request_id"], owner="admin")["status"] == "sent"
    assert not service.record_error(reopened, "phone002", error)


@pytest.mark.asyncio
async def test_daily_limit_and_unspecified_device_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    store, service, ws = await environment()
    row = await submit(store, service)
    command = ws.messages[0]
    service.record_result(store, "phone001", result(command))
    two_hours_ago = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    store.conn.execute("UPDATE sms_requests SET created_at=?", (two_hours_ago,))
    for i in range(19):
        store.conn.execute("INSERT INTO sms_requests SELECT ?,owner_id,?,device_id,?,recipient,body,created_at,expires_at,status,error_code,processed_at"
                           " FROM sms_requests WHERE request_id=?", (str(uuid.uuid4()), f"seed-{i}", str(uuid.uuid4()), row["request_id"]))
    store.conn.commit()
    with pytest.raises(ToolError) as exc:
        await submit(store, service, "daily")
    assert exc.value.code == "SMS_RATE_LIMIT"
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    store.upsert_device("phone002", "other")
    tool = SmsTools(store, service, None, '010-2377-3999로 "합성 문자"라는 문자를 보내줘', "ambiguous")
    with pytest.raises(ToolError) as exc:
        await tool.send_sms("phone001", "010-2377-3999", "합성 문자")
    assert exc.value.code == "SMS_RATE_LIMIT"


@pytest.mark.asyncio
async def test_new_turn_unknown_resend_requires_trusted_explicit_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    store, service, ws = await environment()
    prompt = 'phone001에서 010-2377-3999로 "합성 문자"라는 문자를 보내줘'
    await SmsTools(store, service, None, prompt, "one").send_sms("phone001", "010-2377-3999", "합성 문자")
    service.disconnect(store, "phone001")
    with pytest.raises(ToolError) as exc:
        await SmsTools(store, service, None, prompt, "two").send_sms("phone001", "010-2377-3999", "합성 문자")
    assert exc.value.code == "SMS_UNRESOLVED" and len(ws.messages) == 1
    await SmsTools(store, service, None, "중복 가능성을 감수하고 " + prompt, "three").send_sms("phone001", "010-2377-3999", "합성 문자")
    assert len(ws.messages) == 2
