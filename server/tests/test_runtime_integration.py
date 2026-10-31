"""Policy changes reach services and file prompts reach all four LLM request roles."""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from server.app import agent, config
from server.app.agent_monitor import AgentRequest
from server.app.agent_sms import SmsTools
from server.app.agent_tools import ToolError
from server.app.db import Database
from server.app.monitor_jobs import MonitorCreate, MonitorService
from server.app.monitor_evaluator import ConditionEvaluator, Observation
from server.app.runtime_settings import load_runtime_settings
from .test_agent import llm as agent_llm, authorization, call, collect  # noqa: F401
from .test_analysis import llm as analysis_llm, seed_at, ask, events  # noqa: F401
from .test_llm_config import load_config_module
from .test_monitor_evaluator import semantic  # noqa: F401
from .test_monitor_periodic import ctx as periodic_ctx, job, Socket, connect, rows  # noqa: F401
from .test_runtime_settings import write_runtime
from .test_sms import environment, result, submit, Socket as SmsSocket


def test_policy_config_mapping_and_environment_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write_runtime(tmp_path, monitoring={"defaults": {"confirmations": 1, "cooldown_seconds": 10},
                         "limits": {"min_interval_seconds": 45, "max_interval_seconds": 600, "max_duration_seconds": 7200}},
                         scheduler={"max_concurrent_total": 2, "query_timeout_seconds": 25},
                         agent={"max_iterations": 3}, sms={"max_per_device_per_hour": 2, "max_per_device_per_day": 8})
    monkeypatch.setenv("EDGE_VLM_RUNTIME_CONFIG_PATH", str(path))
    for name in ("EDGE_VLM_MONITOR_MIN_INTERVAL_SEC", "EDGE_VLM_MONITOR_MAX_INTERVAL_SEC",
                 "EDGE_VLM_MONITOR_MAX_DURATION_SEC", "EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC", "EDGE_VLM_AGENT_MAX_ITERATIONS"):
        monkeypatch.delenv(name, raising=False)
    loaded = load_config_module()
    assert (loaded.MONITOR_DEFAULT_CONFIRMATIONS, loaded.MONITOR_DEFAULT_COOLDOWN_SEC) == (1, 10)
    assert (loaded.MONITOR_MIN_INTERVAL_SEC, loaded.MONITOR_MAX_INTERVAL_SEC, loaded.MONITOR_MAX_DURATION_SEC) == (45, 600, 7200)
    assert (loaded.MONITOR_MAX_CONCURRENT, loaded.MONITOR_QUERY_TIMEOUT_SEC) == (2, 25)
    assert loaded.AGENT_MAX_ITERATIONS == 3 and loaded.SMS_MAX_PER_DAY == 8
    monkeypatch.setenv("EDGE_VLM_AGENT_MAX_ITERATIONS", "4")
    monkeypatch.setenv("EDGE_VLM_MONITOR_MIN_INTERVAL_SEC", "60")
    monkeypatch.setenv("EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC", "40")
    loaded = load_config_module()
    assert loaded.AGENT_MAX_ITERATIONS == 4 and loaded.MONITOR_MIN_INTERVAL_SEC == 60
    assert loaded.MONITOR_QUERY_TIMEOUT_SEC == 40


def test_invalid_runtime_prevents_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EDGE_VLM_RUNTIME_CONFIG_PATH", str(write_runtime(tmp_path, password="private-do-not-display")))
    with pytest.raises(ValueError) as exc:
        load_config_module()
    assert "private-do-not-display" not in str(exc.value)


@pytest.mark.parametrize("url", ["/runtime-config.json", "/prompts/agent_system.md",
                                "/static/runtime-config.json", "/static/prompts/agent_system.md"])
def test_runtime_files_are_not_web_resources(setup: dict, url: str) -> None:
    assert setup["client"].get(url).status_code == 404


def test_new_defaults_explicit_values_existing_job_preserved(monkeypatch: pytest.MonkeyPatch, authorization: str) -> None:
    store = Database(":memory:")
    store.upsert_device("phone001", "synthetic")
    service = MonitorService(store)
    values = {"device_id": "phone001", "condition_text": "사람이 있으면", "mode": "event_driven", "duration_seconds": 1800}
    old = service.create(MonitorCreate(**values), "before", authorization)[0]
    monkeypatch.setattr(config, "MONITOR_DEFAULT_CONFIRMATIONS", 1)
    monkeypatch.setattr(config, "MONITOR_DEFAULT_COOLDOWN_SEC", 0)
    new = service.create(MonitorCreate(**values), "after", authorization)[0]
    explicit = service.create(MonitorCreate(**values, confirmations=3, cooldown_seconds=60), "explicit", authorization)[0]
    assert (new["confirmations"], new["cooldown_seconds"]) == (1, 0)
    assert (explicit["confirmations"], explicit["cooldown_seconds"]) == (3, 60)
    saved = service.get(old["job_id"], authorization)
    assert (saved["confirmations"], saved["cooldown_seconds"]) == (2, 300)
    retried, created = service.create(MonitorCreate(**values), "before", authorization)
    assert not created and retried["job_id"] == old["job_id"] and retried["confirmations"] == 2
    schema = next(t["function"]["parameters"] for t in agent.tool_definitions() if t["function"]["name"] == "create_monitor_job")
    assert schema["properties"]["confirmations"]["default"] == 1


def install_prompts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = {}
    for role in ("agent_system", "period_parser", "history_analysis", "monitor_evaluator"):
        text = f"external-{role}"
        if role in ("agent_system", "period_parser"):
            text += " {{now}} {{timezone}}"
        filename = role + ".md"
        (tmp_path / filename).write_text(text, encoding="utf-8")
        paths[role] = filename
    bundle = load_runtime_settings(write_runtime(tmp_path, prompts=paths))
    monkeypatch.setattr(config, "PROMPTS", bundle.prompts)


@pytest.mark.asyncio
async def test_agent_uses_file_prompt_with_server_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, authorization: str, agent_llm: dict) -> None:
    install_prompts(tmp_path, monkeypatch)
    store = Database(":memory:")
    agent_llm["replies"] = [[call("get_devices")], "없습니다"]
    await collect(agent.AgentService(asyncio.Lock()).events(store, AgentRequest(prompt="장치 목록"), authorization))
    system = agent_llm["bodies"][0]["messages"][0]["content"]
    assert "external-agent_system" in system and "Asia/Seoul" in system and "2026-10-29" in system
    assert "{{now}}" not in system


def test_analysis_uses_both_file_prompts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, setup: dict, analysis_llm: dict) -> None:
    install_prompts(tmp_path, monkeypatch)
    seed_at(setup, "2026-10-28T16:00:00+09:00", "합성 관찰")
    assert events(ask(setup))[-1]["type"] == "done"
    bodies = [json.loads(r.content) for r in analysis_llm["requests"] if r.url.path.endswith("/chat/completions")]
    assert "external-period_parser" in bodies[0]["messages"][0]["content"]
    assert "external-history_analysis" in bodies[1]["messages"][0]["content"]
    assert "{{now}}" not in bodies[0]["messages"][0]["content"]


@pytest.mark.asyncio
async def test_evaluator_uses_file_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, semantic: dict) -> None:
    install_prompts(tmp_path, monkeypatch)
    obs = Observation(observation_id=str(uuid4()), device_id="phone001", observed_at="2026-10-31T00:00:00Z", text="통로가 막혔습니다.")
    decision = await ConditionEvaluator(Database(":memory:"), llm_lock=asyncio.Lock()).judge("통로가 막히면", obs)
    assert decision.match == "true"
    body = json.loads(semantic["requests"][1].content)
    assert body["messages"][0]["content"] == "external-monitor_evaluator"


@pytest.mark.asyncio
async def test_scheduler_obeys_configured_capacity(periodic_ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = periodic_ctx
    monkeypatch.setattr(config, "MONITOR_MAX_CONCURRENT", 1)
    job(ctx)
    job(ctx, device_id="phone002")
    a, b = Socket(ctx, answer=False), Socket(ctx, answer=False)
    await connect(ctx, a)
    await connect(ctx, b, "phone002")
    ctx["clock"][0] += timedelta(seconds=30)
    try:
        await ctx["runner"].tick()
        await asyncio.sleep(0.02)
        assert len(a.messages) + len(b.messages) == 1
        assert any(row["error_code"] == "MONITOR_BUSY" for row in rows(ctx, "monitor_checks"))
    finally:
        await ctx["runner"].stop()


@pytest.mark.asyncio
async def test_sms_configured_limit_and_device_order(monkeypatch: pytest.MonkeyPatch, authorization: str) -> None:
    store, service, first = await environment()
    store.upsert_device("phone001", "a", name="Z")
    store.upsert_device("phone002", "b", name="A")
    second = SmsSocket()
    await service.manager.register("phone002", second)
    await service.manager.mark_hello("phone002", second, extensions={"sms_v1"})
    monkeypatch.setattr(config, "SMS_DEVICE_SELECTION", "device_id")
    tool = SmsTools(store, service, authorization, "문자를 보내줘", "select")
    assert await tool.resolve_device() == "phone001"
    monkeypatch.setattr(config, "SMS_MAX_PER_HOUR", 1)
    await submit(store, service)
    service.record_result(store, "phone001", result(first.messages[0]))
    with pytest.raises(ToolError) as exc:
        await submit(store, service, "second")
    assert exc.value.code == "SMS_RATE_LIMIT"
