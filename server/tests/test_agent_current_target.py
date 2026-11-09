"""Regression: explicit current field requests must reach the requested device."""
from __future__ import annotations

import asyncio
import json

import pytest

from server.app import agent, analysis
from .test_agent import authorization, call, collect, llm
from .test_agent_multistep import RespondingSocket
from .test_visual_queries import environment


def inventory() -> list[dict]:
    return [{"device_id": "phone001", "name": "", "connection_state": "online"},
            {"device_id": "phone002", "name": "", "connection_state": "offline"}]


@pytest.mark.parametrize("prompt,target", [
    ("1번 현장의 현재 상황을 확인해 줘.", "phone001"),
    ("2번 장치의 현재 사진을 분석해 주세요.", "phone002"),
    ("phone001의 현재 현장 상황을 확인해 줘.", "phone001"),
    ("1번 현장 현재 확인해줘", "phone001"),
    ("1번 현장 지금 확인해줘", "phone001"),
    ("1번 현장 상황 어때", "phone001"),
    ("1번 현장 지금 어때", "phone001"),
    ("1번 현장 봐줘", "phone001"),
    ("1번 현장 사람 있어?", "phone001"),
    ("지금 1번 현장 어떤지 알려줘", "phone001"),
    ("지금부터 1번 현장 상황 알려줘", "phone001"),
    ("1번 현장 현재 상황을 확인할 수 있어?", None),
    ("1번 현장 현재 보고서 보여줘", None),
    ("현장 확인해줘", None),
    ("1번 현장과 2번 현장의 현재 상황 알려줘", None),
    ("지난 2시간 통로에 장애물이 있었어? 지금도 있어?", None),
    ("1번 현장의 현재 상황을 확인하지 마.", None),
    ("1번 현장의 어제 상황을 확인해 줘.", None),
    ("1번 현장의 현재 상황을 확인해 줘. 어제는 어땠어?", None),
    ("1번 현장과 2번 현장의 현재 차이점을 알려줘.", None),
    ("3번 현장의 현재 상황을 확인해 줘.", None),
    ("현재 온라인 스마트폰이 몇 대야?", None),
])
def test_resolve_registered_explicit_current(prompt: str, target: str | None) -> None:
    assert agent.required_visual_target(prompt, inventory()) == target


def test_unique_names_take_precedence_and_collisions_are_ambiguous() -> None:
    devices = inventory()
    devices[1]["name"] = "1번 현장"
    assert agent.required_visual_target("1번 현장의 현재 상황을 확인해 줘.", devices) == "phone002"
    devices[0]["name"] = "1번 현장"
    assert agent.required_visual_target("1번 현장의 현재 상황을 확인해 줘.", devices) is None
    devices = inventory() + [{"device_id": "phone1", "name": "", "connection_state": "online"}]
    assert agent.required_visual_target("1번 현장의 현재 상황을 확인해 줘.", devices) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("list_first", [False, True])
async def test_plain_text_cannot_complete_explicit_current_request(authorization: str, llm: dict, list_first: bool) -> None:
    db, service, _ = await environment()
    llm["replies"] = ([[call()]] if list_first else []) + ["phone001은 온라인입니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="1번 현장의 현재 상황을 확인해 줘."), authorization))
    assert events[-1]["type"] == "error" and events[-1]["code"] == "LIVE_QUERY_NOT_EXECUTED"
    assert not db.conn.execute("SELECT 1 FROM queries").fetchone()


@pytest.mark.asyncio
async def test_offline_target_is_not_replaced_with_online_device(authorization: str, llm: dict) -> None:
    db, service, ws = await environment()
    db.upsert_device("phone002", "synthetic")
    llm["replies"] = [[call("request_visual_analysis", json.dumps({"device_id": "phone002", "prompt": "현재 현장 확인"}))], "phone001의 현재 현장입니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="2번 현장의 현재 상황을 확인해 줘."), authorization))
    assert events[-1]["sources"][0]["device_id"] == "phone002"
    assert events[-1]["sources"][0]["error_code"] == "DEVICE_OFFLINE" and not ws.messages
    assert not db.conn.execute("SELECT 1 FROM queries").fetchone()


@pytest.mark.asyncio
async def test_force_native_visual_on_numbered_device_with_empty_name(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    ws = RespondingSocket(db, service, "phone001", "실제 새 프레임 관찰", "2026-10-30T12:00:00+09:00")
    await service.manager.register("phone001", ws)
    await service.manager.mark_hello("phone001", ws)
    llm["replies"] = [[call("request_visual_analysis", json.dumps({"device_id": "phone001", "prompt": "현재 현장 확인"}))], "새 프레임을 확인했습니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="1번 현장의 현재 상황을 확인해 줘."), authorization))
    assert events[-1]["type"] == "done" and len(ws.messages) == 1
    assert llm["bodies"][0]["tool_choice"] == {"type": "function", "function": {"name": "request_visual_analysis"}}
    assert llm["bodies"][1]["tool_choice"] == "auto"  # E-27: allow subsequent authorized tools.
    assert ws.messages[0]["device_id"] == "phone001"


@pytest.mark.asyncio
async def test_model_cannot_substitute_a_different_device(authorization: str, llm: dict) -> None:
    db, service, ws = await environment()
    db.upsert_device("phone002", "synthetic")
    args = {"device_id": "phone002", "prompt": "현재?"}
    llm["replies"] = [[call("request_visual_analysis", json.dumps(args))], "다른 장치 결과입니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="1번 현장의 현재 상황을 확인해 줘."), authorization))
    assert events[-1]["type"] == "error" and not ws.messages
    assert not db.conn.execute("SELECT 1 FROM queries").fetchone()


@pytest.mark.asyncio
async def test_force_native_visual_on_short_common_phrasing(authorization: str, llm: dict) -> None:
    db, service, _ = await environment()
    ws = RespondingSocket(db, service, "phone001", "실제 새 프레임 관찰", "2026-10-30T12:00:00+09:00")
    await service.manager.register("phone001", ws)
    await service.manager.mark_hello("phone001", ws)
    llm["replies"] = [[call("request_visual_analysis", json.dumps({"device_id": "phone001", "prompt": "현재 현장 확인"}))], "새 프레임을 확인했습니다."]
    events = await collect(agent.AgentService(asyncio.Lock(), service).events(db, analysis.AnalysisRequest(prompt="1번 현장 현재 확인해줘"), authorization))
    assert events[-1]["type"] == "done" and len(ws.messages) == 1
    assert llm["bodies"][0]["tool_choice"] == {"type": "function", "function": {"name": "request_visual_analysis"}}
    assert llm["bodies"][1]["tool_choice"] == "auto"  # E-27: allow subsequent authorized tools.
    assert ws.messages[0]["device_id"] == "phone001"
