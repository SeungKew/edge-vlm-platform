"""Native Agent tool calling to actual SMS ledger and synthetic WS devices."""
from __future__ import annotations

import asyncio
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from server.app import agent, auth
from server.app.agent_monitor import AgentRequest
from server.app.agent_sms import immediate_sms_intent
from .test_agent import authorization, call, collect, llm  # noqa: F401
from .test_sms import Socket, environment, result, submit
from server.app.agent_sms import SmsTools
from server.app.agent_tools import ToolError
from .conftest import DEVICE_TOKEN, hello_msg


ARGS = {"device_id": "phone001", "to": "010-2377-3999", "text": "합성 문자"}
PROMPT = 'phone001에서 010-2377-3999로 "합성 문자"라는 문자를 보내줘'


@pytest.mark.asyncio
async def test_connected_phone_uses_only_live_connection(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    store.upsert_device("phone002", "offline-token")
    prompt = '현재 접속된 폰으로 010-2377-3606으로 "현재 아무 문제 없습니다." 라고 문자 보내.'
    args = {"device_id": "phone001", "to": "010-2377-3606", "text": "현재 아무 문제 없습니다."}
    llm["replies"] = [[call("send_sms", json.dumps(args))], "발송했습니다"]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert events[-1]["type"] == "done" and ws.messages[0]["device_id"] == "phone001"
    definition = next(t for t in llm["bodies"][0]["tools"] if t["function"]["name"] == "send_sms")
    assert definition["function"]["parameters"]["properties"]["device_id"]["enum"] == ["phone001"]
    assert llm["bodies"][0]["tool_choice"]["function"]["name"] == "send_sms"


@pytest.mark.asyncio
async def test_connected_phone_selection_and_explicit_offline_are_not_substituted(authorization: str) -> None:
    store, sms, ws = await environment()
    store.upsert_device("phone002", "second")
    generic = '현재 접속된 폰으로 010-2377-3999로 "합성 문자"라는 문자를 보내줘'
    second = Socket()
    await sms.manager.register("phone002", second)
    await sms.manager.mark_hello("phone002", second, extensions={"sms_v1"})
    assert await SmsTools(store, sms, authorization, generic, "multi").resolve_device() == "phone001"
    await sms.manager.unregister("phone002", second)
    with pytest.raises(ToolError):
        await SmsTools(store, sms, authorization, generic, "wrong-target").send_sms(**{**ARGS, "device_id": "phone002"})
    explicit = 'phone002로 010-2377-3999로 "합성 문자"라는 문자를 보내줘'
    with pytest.raises(ToolError):
        await SmsTools(store, sms, authorization, explicit, "offline").send_sms(**ARGS)
    await sms.manager.unregister("phone001", ws)
    with pytest.raises(ToolError):
        await SmsTools(store, sms, authorization, generic, "none").send_sms(**ARGS)
    assert not ws.messages and not second.messages


@pytest.mark.asyncio
@pytest.mark.parametrize("first_name,second_name,expected", [
    ("나 현장", "가 현장", "phone002"), ("같은 이름", "같은 이름", "phone001"),
    ("", "가 현장", "phone002"), ("", "", "phone001"),
])
async def test_any_connected_phone_name_order(authorization: str, first_name: str, second_name: str, expected: str) -> None:
    store, sms, first = await environment()
    store.upsert_device("phone001", "first", name=first_name)
    store.upsert_device("phone002", "second", name=second_name)
    second = Socket()
    await sms.manager.register("phone002", second)
    await sms.manager.mark_hello("phone002", second, extensions={"sms_v1"})
    prompt = '현재 접속된 폰으로 010-2377-3999로 "합성 문자"라는 문자를 보내줘'
    tool = SmsTools(store, sms, authorization, prompt, "name-order")
    assert await tool.resolve_device() == expected
    await tool.send_sms(**{**ARGS, "device_id": expected})
    assert len(first.messages) + len(second.messages) == 1
    assert (first if expected == "phone001" else second).messages[0]["type"] == "sms_send"


@pytest.mark.asyncio
async def test_unspecified_phone_skips_offline_and_non_sms(authorization: str) -> None:
    store, sms, first = await environment()
    store.upsert_device("phone002", "legacy", name="A")
    store.upsert_device("phone003", "offline", name="가장 앞선 오프라인 장치")
    legacy = Socket()
    await sms.manager.register("phone002", legacy)
    await sms.manager.mark_hello("phone002", legacy)
    prompt = '010-2377-3999로 "합성 문자"라는 문자를 보내줘'
    tool = SmsTools(store, sms, authorization, prompt, "unspecified")
    assert await tool.resolve_device() == "phone001"
    await tool.send_sms(**ARGS)
    assert len(first.messages) == 1 and not legacy.messages


@pytest.mark.asyncio
async def test_native_send_retry_receipt_and_turn_idempotency(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    service = agent.AgentService(asyncio.Lock(), sms_service=sms)
    turn = uuid.uuid4()
    request = AgentRequest(prompt=PROMPT, turn_id=turn)
    llm["replies"] = [[call("send_sms", json.dumps(ARGS))], [call("send_sms", json.dumps(ARGS), id_="retry")], "수신자에게 전달 완료했습니다."]
    events = await collect(service.events(store, request, authorization))
    assert events[-1]["type"] == "done"
    assert len(ws.messages) == 1
    source = events[-1]["sources"][-1]
    assert source["tool"] == "send_sms" and source["status"] == "pending"
    text = "".join(e.get("text", "") for e in events if e["type"] == "delta")
    assert "전달 완료" not in text and "결과 대기" in text and source["request_id"] in text
    assert "2377" not in json.dumps(source) and "합성 문자" not in json.dumps(source, ensure_ascii=False)
    llm["replies"] = [[call("send_sms", json.dumps(ARGS))], "성공"]
    repeated = await collect(service.events(store, request, authorization))
    assert repeated[-1]["type"] == "done" and len(ws.messages) == 1
    sms.record_result(store, "phone001", result(ws.messages[0]))
    llm["replies"] = [[call("get_sms_status", json.dumps({"request_id": source["request_id"]}))], "전달 완료"]
    lookup = await collect(service.events(store, AgentRequest(prompt="SMS 상태를 확인해줘"), authorization))
    assert lookup[-1]["sources"][0]["status"] == "sent"
    assert "수신자 도착·열람 미확인" in "".join(e.get("text", "") for e in lookup)


@pytest.mark.asyncio
@pytest.mark.parametrize("prompt,args", [
    ("현재 현장을 조회해", ARGS),
    (PROMPT, {**ARGS, "to": "010-1111-2222"}),
    (PROMPT, {**ARGS, "device_id": "phone002"}),
    ("연기가 나면 010-2377-3999로 문자를 보내줘", ARGS),
    ('phone999에서 010-2377-3999로 "합성 문자"라는 문자를 보내줘', ARGS),
])
async def test_native_guard_blocks_model_invented_authority(authorization: str, llm: dict, prompt: str, args: dict) -> None:
    store, sms, ws = await environment()
    llm["replies"] = [[call("send_sms", json.dumps(args))], "문자를 보냈습니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(store, AgentRequest(prompt=prompt), authorization))
    assert not ws.messages
    assert store.conn.execute("SELECT COUNT(*) FROM sms_requests").fetchone()[0] == 0
    assert "문자를 보냈습니다" not in "".join(e.get("text", "") for e in events)


@pytest.mark.asyncio
async def test_missing_tool_and_revoked_auth(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    service = agent.AgentService(asyncio.Lock(), sms_service=sms)
    llm["replies"] = ["문자를 보냈습니다"]
    events = await collect(service.events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]["code"] == "SMS_NOT_EXECUTED"
    auth.logout(authorization)
    events = await collect(service.events(store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]["code"] == "FORBIDDEN" and not ws.messages


@pytest.mark.parametrize("prompt", [
    "문자 발송 중지", "SMS 발송 방법을 설명해줘", "문자 안 보내줘", "010-2377-3999로 문자 보내지 마",
    "연기 발생 시 문자를 보내줘", "사람이 있으면 문자를 보내줘", "내일 문자를 보내줘", "문자를 보낼 수 있어?",
])
def test_non_immediate_intent(prompt: str) -> None:
    assert not immediate_sms_intent(prompt)


@pytest.mark.asyncio
async def test_cancelled_transport_never_replays(authorization: str) -> None:
    store, service, ws = await environment()
    entered = asyncio.Event()

    async def stalled(raw: str) -> None:
        ws.messages.append(json.loads(raw))
        entered.set()
        await asyncio.Event().wait()

    ws.send_text = stalled
    task = asyncio.create_task(submit(store, service))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await submit(store, service))["status"] == "unknown"
    assert len(ws.messages) == 1


def test_authenticated_http_agent_to_ws_roundtrip(setup: dict, llm: dict) -> None:
    client = setup["client"]
    hello = hello_msg()
    hello["payload"]["capabilities"].append("sms_v1")
    llm["replies"] = [[call("send_sms", json.dumps(ARGS))], "수신자 전달 완료"]
    with client.websocket_connect("/ws/v1/devices/phone001", headers={"Authorization": "Bearer " + DEVICE_TOKEN}) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["payload"]["enabled_extensions"] == ["sms_v1"]
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending = executor.submit(client.post, "/api/v1/agent", headers=setup["headers"],
                                      json={"prompt": PROMPT, "turn_id": str(uuid.uuid4())})
            command = ws.receive_json()
            assert command["type"] == "sms_send"
            ws.send_json({
                "protocol_version": "1.0", "type": "ack", "message_id": str(uuid.uuid4()),
                "device_id": "phone001", "timestamp": command["timestamp"], "request_id": command["request_id"],
                "payload": {"ack_message_id": command["message_id"], "status": "accepted"},
            })
            ws.send_json(result(command))
            assert ws.receive_json()["payload"]["status"] == "accepted"
            response = pending.result(timeout=10)
        assert response.status_code == 200
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        assert events[-1]["type"] == "done" and events[-1]["sources"][0]["request_id"] == command["request_id"]
        assert "수신자 전달 완료" not in "".join(e.get("text", "") for e in events)


def test_send_sms_device_argument_is_optional() -> None:
    from server.app.agent_sms import SendSmsArgs
    schema = SendSmsArgs.model_json_schema()
    assert "device_id" not in schema.get("required", [])


@pytest.mark.parametrize("prompt", [
    "010-1234-5678로 '도착' 전송해줘",
    "010-1234-5678로 '도착' 보내줘",
])
def test_explicit_number_and_send_verb_is_immediate_sms(prompt: str) -> None:
    assert immediate_sms_intent(prompt)


@pytest.mark.asyncio
async def test_native_send_without_device_id_uses_resolved_phone(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    args = {key: value for key, value in ARGS.items() if key != "device_id"}
    llm["replies"] = [[call("send_sms", json.dumps(args), "no-device")], "발송 요청했습니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(
        store, AgentRequest(prompt=PROMPT), authorization))
    assert events[-1]["type"] == "done"
    assert len(ws.messages) == 1 and ws.messages[0]["device_id"] == "phone001"
    definition = next(t for t in llm["bodies"][0]["tools"] if t["function"]["name"] == "send_sms")
    assert "device_id" not in definition["function"]["parameters"].get("required", [])


@pytest.mark.asyncio
async def test_failed_sms_is_not_forced_to_agent_limit(authorization: str, llm: dict) -> None:
    store, sms, ws = await environment()
    wrong = {**ARGS, "to": "010-1111-2222"}
    llm["replies"] = [[call("send_sms", json.dumps(wrong), "wrong")], "수신번호를 확인해 주세요."]
    events = await collect(agent.AgentService(asyncio.Lock(), sms_service=sms).events(
        store, AgentRequest(prompt=PROMPT), authorization))
    assert len(llm["bodies"]) == 2
    assert events[-1]["type"] == "error" and events[-1]["code"] == "SMS_NOT_EXECUTED"
    assert "수신번호" in events[-1]["message"]
    assert not ws.messages


def test_mixed_sms_and_device_answer_keeps_both_results() -> None:
    sms = {"tool": "send_sms", "device_id": "phone001", "request_id": str(uuid.uuid4()),
           "status": "pending", "error_code": None}
    devices = {"tool": "get_devices", "devices": [{"device_id": "phone001", "connection_state": "online"}]}
    text = agent._answer("현재 온라인입니다.", [sms, devices])
    assert "현재 온라인입니다" in text and "장치 목록" in text
    assert "SMS 처리 결과" in text and "요청 전송" in text
