"""E-11: multi-step observable tool order, evidence and bounded partial answers."""
from __future__ import annotations

import asyncio
import json

import pytest

from server.app import agent, analysis, config
from server.app.db import Database, utcnow_iso
from server.app.queries import QueryService
from .test_agent import authorization, call, collect, llm
from .test_visual_queries import Socket, environment


class RespondingSocket(Socket):
    def __init__(self, db: Database, service: QueryService, device: str, text: str, capture: str = "2026-10-29T12:00:00+09:00") -> None:
        super().__init__()
        self.db, self.service, self.device = db, service, device
        self.text, self.capture = text, capture

    async def send_text(self, raw: str) -> None:
        await super().send_text(raw)
        rid = self.messages[-1]["request_id"]
        payload = {"status": "success", "answer": self.text, "capture_timestamp": self.capture, "inference_ms": 10}
        assert self.db.finish_query(rid, "completed", self.text, None)
        self.service.record_result(self.device, rid, payload, utcnow_iso())


async def connect(db: Database, service: QueryService, device: str, text: str, capture: str = "2026-10-29T12:00:00+09:00") -> RespondingSocket:
    db.upsert_device(device, "synthetic", name=("1번 현장" if device == "phone001" else "2번 현장"))
    db.set_online(device, "synthetic")
    ws = RespondingSocket(db, service, device, text, capture)
    await service.manager.register(device, ws)
    await service.manager.mark_hello(device, ws)
    return ws


def seed(db: Database, when: str, text: str) -> None:
    mid = "record-" + when
    db.insert_message("phone001", mid, "report", {"text": text, "capture_timestamp": when}, when)
    with db.conn:
        db.conn.execute("UPDATE messages SET received_at=? WHERE message_id=?", (when, mid))


def history(start: str = "2026-10-29T10:00:00+09:00", end: str = "2026-10-29T12:00:00+09:00") -> str:
    return json.dumps({"device_id": "phone001", "start_at": start, "end_at": end})


def visual(device: str = "phone001") -> str:
    return json.dumps({"device_id": device, "prompt": "통로에 장애물이나 사람이 보이는지 새 프레임에서 확인해 주세요."})


def answer(events: list[dict]) -> str:
    return "".join(e.get("text", "") for e in events if e["type"] == "delta")


async def execute(db: Database, service: QueryService, authorization: str, question: str) -> list[dict]:
    return await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt=question), authorization))


@pytest.mark.asyncio
async def test_history_then_current_obstacle(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    ws = await connect(db, service, "phone001", "현재 프레임에는 장애물이 보이지 않습니다.")
    seed(db, "2026-10-29T10:30:00+09:00", "통로 장애물 의심")
    llm["replies"] = [[call("get_devices")], [call("get_observation_history", history(), "h")],
                      [call("request_visual_analysis", visual(), "v")], "과거 장애물 의심 기록이 있고 현재 프레임에서는 보이지 않습니다."]
    events = await execute(db, service, authorization, "지난 2시간 동안 통로에 장애물이 있었어? 지금도 있어?")
    assert events[-1]["type"] == "done"
    assert [s["tool"] for s in events[-1]["sources"]] == ["get_devices", "get_observation_history", "request_visual_analysis"]
    assert len(ws.messages) == 1 and ws.messages[0]["payload"]["capture_mode"] == "fresh_frame"
    assert "2026-10-29 10:00:00" in answer(events) and "2026-10-29 12:00:00" in answer(events)
    assert not service.pending


@pytest.mark.asyncio
async def test_compare_two_named_sites_default_budget(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    a = await connect(db, service, "phone001", "작업자 1명")
    b = await connect(db, service, "phone002", "작업자 3명")
    llm["replies"] = [[call()], [call("request_visual_analysis", visual(), "a"), call("request_visual_analysis", visual("phone002"), "b")], "1번 현장에는 1명, 2번 현장에는 3명이 관찰됩니다."]
    events = await execute(db, service, authorization, "1번 현장과 2번 현장의 현재 차이점을 알려줘.")
    assert events[-1]["type"] == "done" and len(a.messages) == len(b.messages) == 1
    assert [s["device_id"] for s in events[-1]["sources"] if s["tool"] == "request_visual_analysis"] == ["phone001", "phone002"]
    assert all(s["same_capture_as"] is None for s in events[-1]["sources"] if s["tool"] == "request_visual_analysis")
    assert "phone001" in answer(events) and "phone002" in answer(events)


@pytest.mark.asyncio
async def test_yesterday_changes_chronological_no_visual(authorization: str, llm: dict) -> None:
    db, service, ws = await environment()
    seed(db, "2026-10-28T17:00:00+09:00", "작업자 3명")
    seed(db, "2026-10-28T15:00:00+09:00", "작업자 1명")
    seed(db, "2026-10-28T18:00:00+09:00", "구간 밖")
    llm["replies"] = [[call("get_observation_history", history("2026-10-28T15:00:00+09:00", "2026-10-28T18:00:00+09:00"))], "15시에 1명, 17시에 3명입니다."]
    events = await execute(db, service, authorization, "어제 오후 3~6시 사이 변화만 시간순으로 정리해 줘.")
    records = json.loads(llm["bodies"][1]["messages"][-1]["content"])["records"]
    assert [r["text"] for r in records] == ["작업자 1명", "작업자 3명"]
    assert events[-1]["type"] == "done" and not ws.messages


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["iterations", "tool-calls", "upstream", "timeout"])
async def test_failure_keeps_observed_partial_answer(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    db, service, _ = await environment()
    seed(db, "2026-10-29T10:30:00+09:00", "통로 장애물 의심")
    if failure == "iterations":
        monkeypatch.setattr(config, "AGENT_MAX_ITERATIONS", 1)
        llm["replies"] = [[call("get_observation_history", history())]]
    elif failure == "tool-calls":
        monkeypatch.setattr(config, "AGENT_MAX_TOOL_CALLS", 1)
        llm["replies"] = [[call("get_observation_history", history())], [call(id_="excess")]]
    else:
        original = agent.AgentTools.get_observation_history

        def fetch(self: agent.AgentTools, **kwargs: object) -> dict:
            result = original(self, **kwargs)
            if failure == "upstream":
                llm["status"] = 500
            else:
                llm["delay"] = 0.2
            return result

        monkeypatch.setattr(agent.AgentTools, "get_observation_history", fetch)
        monkeypatch.setattr(config, "AGENT_LLM_TIMEOUT_SEC", 0.03)
        llm["replies"] = [[call("get_observation_history", history())]]
    events = await execute(db, service, authorization, "과거와 현재를 확인해 줘.")
    assert events[-1]["type"] == "error" and events[-1]["partial"] is True
    assert "통로 장애물 의심" in answer(events) and "phone001" in answer(events)
    assert "현재" in answer(events) and "불확실" in answer(events)
    # The attempted excess tool call is learned from the second LLM response;
    # no further model call is permitted after that response.
    assert len(llm["bodies"]) == (2 if failure == "tool-calls" else 1)


@pytest.mark.asyncio
async def test_offline_site_retains_other_site_and_explicit_gap(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    await connect(db, service, "phone001", "작업자 1명")
    db.upsert_device("phone002", "token", name="2번 현장")
    llm["replies"] = [[call()], [call("request_visual_analysis", visual(), "a"), call("request_visual_analysis", visual("phone002"), "b")], "1번은 작업자 1명이며 2번은 확인할 수 없습니다."]
    events = await execute(db, service, authorization, "두 현장을 현재 비교해 줘.")
    assert events[-1]["type"] == "done"
    assert events[-1]["partial"] is True
    assert "DEVICE_OFFLINE" in answer(events) and "phone001" in answer(events) and "phone002" in answer(events)
    assert "불확실" in answer(events)


@pytest.mark.asyncio
async def test_same_capture_is_not_independent_confirmation(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    ws = await connect(db, service, "phone001", "장애물이 보이지 않음")
    llm["replies"] = [[call("request_visual_analysis", visual(), "a")], [call("request_visual_analysis", visual(), "b")], "두 번의 답변을 확인했습니다."]
    events = await execute(db, service, authorization, "새 프레임으로 현재 상태를 두 번 확인해 줘.")
    assert events[-1]["type"] == "done" and len(ws.messages) == 2
    second = events[-1]["sources"][-1]
    assert second["same_capture_as"] == events[-1]["sources"][0]["request_id"]
    assert "독립" in answer(events)
    response = json.loads(llm["bodies"][2]["messages"][-1]["content"])
    assert response["independent_confirmation"] is False


@pytest.mark.asyncio
async def test_third_visual_call_stops_with_partial_evidence(
        authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "AGENT_MAX_VISUAL_CALLS", 2)
    db, service, _ = await environment()
    ws = await connect(db, service, "phone001", "작업자 1명")
    llm["replies"] = [[call("request_visual_analysis", visual(), str(i))] for i in range(3)]
    events = await execute(db, service, authorization, "phone001의 현재 상태를 확인해 줘.")
    assert len(ws.messages) == 2 and len(llm["bodies"]) == 3
    assert events[-1]["code"] == "AGENT_LIMIT" and events[-1]["partial"]
    assert "한도" in answer(events) and "작업자 1명" in answer(events)
    assert not service.pending


@pytest.mark.asyncio
async def test_six_iteration_limit_no_seventh_model_call(authorization: str, llm: dict) -> None:
    db, service, ws = await environment()
    seed(db, "2026-10-29T10:30:00+09:00", "통로 장애물 의심")
    llm["replies"] = [[call("get_observation_history", history(), str(i))] for i in range(6)]
    events = await execute(db, service, authorization, "과거 변화를 정리해 줘.")
    assert len(llm["bodies"]) + len(llm.get("interpretation_bodies", [])) == 6 and not ws.messages
    assert events[-1]["code"] == "AGENT_LIMIT" and events[-1]["partial"]
    assert "통로 장애물 의심" in answer(events)


@pytest.mark.asyncio
async def test_history_and_same_live_capture_share_evidence(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    seed(db, "2026-10-29T11:30:00+09:00", "장애물 의심")
    await connect(db, service, "phone001", "관찰 반복", "2026-10-29T02:30:00Z")
    llm["replies"] = [[call("get_observation_history", history())], [call("request_visual_analysis", visual(), "b")], "같은 시각입니다."]
    events = await execute(db, service, authorization, "과거와 지금을 확인해 줘.")
    assert events[-1]["sources"][-1]["same_capture_as"].startswith("record:")
    assert "독립" in answer(events)


@pytest.mark.asyncio
async def test_revoked_auth_does_not_disclose_partial_observations(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import auth

    db, service, _ = await environment()
    seed(db, "2026-10-29T10:30:00+09:00", "공개하면 안 되는 관찰")
    original = agent.AgentTools.get_observation_history

    def fetch(self: agent.AgentTools, **kwargs: object) -> dict:
        result = original(self, **kwargs)
        auth.logout(authorization)
        return result

    monkeypatch.setattr(agent.AgentTools, "get_observation_history", fetch)
    llm["replies"] = [[call("get_observation_history", history())]]
    events = await execute(db, service, authorization, "과거 확인")
    assert events[-1]["code"] == "FORBIDDEN" and not events[-1]["partial"]
    assert not events[-1]["sources"] and not answer(events)


@pytest.mark.asyncio
async def test_overall_timeout_after_history_returns_partial_and_cleans_pending(authorization: str, llm: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    db, service, ws = await environment()
    seed(db, "2026-10-29T10:30:00+09:00", "통로 장애물 의심")
    monkeypatch.setattr(config, "AGENT_TIMEOUT_SEC", 0.1)
    monkeypatch.setattr(config, "AGENT_VISUAL_TIMEOUT_SEC", 2)
    llm["replies"] = [[call("get_observation_history", history())], [call("request_visual_analysis", visual(), "v")]]
    events = await execute(db, service, authorization, "과거와 지금 확인")
    assert events[-1]["code"] == "AGENT_TIMEOUT" and events[-1]["partial"]
    assert "통로 장애물 의심" in answer(events) and not service.pending
    assert db.get_query(ws.messages[0]["request_id"])["status"] == "failed"


@pytest.mark.asyncio
async def test_explicit_cancel_does_not_emit_partial_answer(authorization: str, llm: dict) -> None:
    db, service, ws = await environment()
    seed(db, "2026-10-29T10:30:00+09:00", "통로 장애물 의심")
    llm["replies"] = [[call("get_observation_history", history())], [call("request_visual_analysis", visual(), "v")]]
    output: list[dict] = []

    async def consume() -> None:
        async for event in agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="과거와 지금 확인"), authorization):
            output.append(json.loads(event[6:]))

    task = asyncio.create_task(consume())
    await ws.sent.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not service.pending and not answer(output)
