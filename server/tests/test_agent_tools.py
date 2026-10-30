"""Stage 1: bounded admin-only tools (SRV-004/006, NFR-001/002/007)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest

from server.app.agent_tools import AgentTools, DevicesArgs, HistoryArgs, ToolError, resolve_relative_period
from server.app.db import Database


@pytest.fixture()
def tools() -> AgentTools:
    return AgentTools(Database(":memory:"))


@pytest.fixture()
def authorization(monkeypatch: pytest.MonkeyPatch) -> str:
    from server.app import auth, config

    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", True)
    return "Bearer " + auth.login(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)


def seed(tools: AgentTools, device_id: str, kind: str, when: str, text: str = "관찰") -> None:
    store = tools.store
    if store.get_device(device_id) is None:
        store.upsert_device(device_id, "test-token")
    mid = str(uuid.uuid4())
    payload = {"text": text, "capture_timestamp": when, "private_extra": "omit"}
    if kind == "event":
        payload.update(event_code="smoke_suspected", severity="warning")
    store.insert_message(device_id, mid, kind, payload, when)
    with store.conn:
        store.conn.execute("UPDATE messages SET received_at=? WHERE message_id=?", (when, mid))


def history_args() -> dict:
    return {"device_id": "phone001", "start_at": "2026-10-29T00:00:00+09:00",
            "end_at": "2026-10-30T00:00:00+09:00"}


def test_devices_safe_projection_and_empty(tools: AgentTools, authorization: str) -> None:
    assert tools.get_devices(authorization=authorization) == {"devices": []}
    tools.store.upsert_device("phone001", "secret")
    tools.store.set_online("phone001", "1")
    result = tools.get_devices(authorization=authorization)
    assert result["devices"][0]["connection_state"] == "online"
    assert result["devices"][0]["last_seen_at"] is not None
    assert "token" not in json.dumps(result)


def test_history_filters_before_limit_and_keeps_sources(tools: AgentTools, authorization: str) -> None:
    seed(tools, "other", "report", "2026-10-29T00:00:00+09:00")
    seed(tools, "phone001", "event", "2026-10-29T01:00:00+09:00")
    seed(tools, "phone001", "report", "2026-10-29T02:00:00+09:00", "first")
    seed(tools, "phone001", "report", "2026-10-29T03:00:00+09:00", "second")
    result = tools.get_observation_history(**history_args(), limit=1, authorization=authorization)
    assert result["count"] == 1 and result["truncated"] is True
    assert result["time_basis"] == "received_at"
    row = result["records"][0]
    assert row["text"] == "first" and row["type"] == "report"
    assert row["received_at"] == row["capture_timestamp"] == row["device_timestamp"]
    assert row["message_id"] and row["id"]
    assert "private_extra" not in row
    events = tools.get_event_history(**history_args(), authorization=authorization)
    assert events["count"] == 1 and events["truncated"] is False
    assert events["records"][0]["event_code"] == "smoke_suspected"
    assert events["records"][0]["severity"] == "warning"


def test_boundaries_offsets_chronology_and_legacy_query(tools: AgentTools, authorization: str) -> None:
    seed(tools, "phone001", "report", "2026-10-30T00:00:00+09:00", "end")
    seed(tools, "phone001", "report", "2026-10-29T12:00:00+09:00", "middle")
    seed(tools, "phone001", "report", "2026-10-28T15:00:00Z", "start")
    seed(tools, "other", "event", "2026-10-29T02:00:00+09:00")
    result = tools.get_observation_history(**history_args(), authorization=authorization)
    assert [row["text"] for row in result["records"]] == ["start", "middle"]
    assert len(tools.store.reports_between(history_args()["start_at"], history_args()["end_at"], 50)) == 3


def test_empty_and_offline_history(tools: AgentTools, authorization: str) -> None:
    tools.store.upsert_device("phone001", "token")
    result = tools.get_event_history(**history_args(), authorization=authorization)
    assert result["records"] == [] and result["count"] == 0 and not result["truncated"]
    seed(tools, "phone001", "report", "2026-10-29T01:00:00+09:00")
    assert tools.get_observation_history(**history_args(), authorization=authorization)["count"] == 1


@pytest.mark.parametrize("override", [
    {"device_id": "bad/id"}, {"device_id": "phone001\n"}, {"device_id": "x" * 65},
    {"start_at": "2026-10-29T00:00:00"}, {"end_at": "bad"}, {"start_at": 1},
    {"start_at": "2026-10-30T00:00:00+09:00"},
    {"start_at": "2026-10-31T00:00:00+09:00"},
    {"start_at": "2026-09-01T00:00:00+09:00"},
    {"limit": 0}, {"limit": 201}, {"limit": True}, {"limit": "50"},
])
def test_invalid_arguments(tools: AgentTools, authorization: str, override: dict) -> None:
    with pytest.raises(ToolError) as error:
        tools.get_observation_history(**(history_args() | override), authorization=authorization)
    assert error.value.code == "INVALID_ARGUMENT"


def test_unknown_device(tools: AgentTools, authorization: str) -> None:
    with pytest.raises(ToolError) as error:
        tools.get_event_history(**history_args(), authorization=authorization)
    assert error.value.code == "DEVICE_NOT_FOUND"


@pytest.mark.parametrize("method", ["get_devices", "get_observation_history", "get_event_history"])
@pytest.mark.parametrize("header,code", [(None, "UNAUTHORIZED"), ("Bearer invalid", "FORBIDDEN")])
def test_permissions(tools: AgentTools, authorization: str, method: str, header: str | None, code: str) -> None:
    args = {} if method == "get_devices" else history_args()
    with pytest.raises(ToolError) as error:
        getattr(tools, method)(**args, authorization=header)
    assert error.value.code == code


def test_revoked_token_and_explicit_dev_bypass(tools: AgentTools, authorization: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from server.app import auth, config

    auth.logout(authorization)
    with pytest.raises(ToolError):
        tools.get_devices(authorization=authorization)
    monkeypatch.setattr(config, "REQUIRE_ADMIN_AUTH", False)
    assert tools.get_devices(authorization=None) == {"devices": []}


def test_byte_limit_is_explicit(tools: AgentTools, authorization: str) -> None:
    for _ in range(10):
        seed(tools, "phone001", "report", "2026-10-29T01:00:00+09:00", "가" * 4000)
    with pytest.raises(ToolError) as error:
        tools.get_observation_history(**history_args(), authorization=authorization)
    assert error.value.code == "TOO_MUCH_DATA"


def test_limit_boundary_and_full_page(tools: AgentTools, authorization: str) -> None:
    for _ in range(200):
        seed(tools, "phone001", "report", "2026-10-29T01:00:00+09:00")
    result = tools.get_observation_history(**history_args(), limit=200, authorization=authorization)
    assert result["count"] == 200 and not result["truncated"]
    seed(tools, "phone001", "report", "2026-10-29T01:00:00+09:00")
    result = tools.get_observation_history(**history_args(), limit=200, authorization=authorization)
    assert result["count"] == 200 and result["truncated"]
    assert tools.get_observation_history(**history_args(), authorization=authorization)["count"] == 50


def test_argument_schemas_exclude_auth_and_reject_extra_fields() -> None:
    from pydantic import ValidationError

    assert "authorization" not in HistoryArgs.model_json_schema()["properties"]
    with pytest.raises(ValidationError):
        HistoryArgs.model_validate(history_args() | {"authorization": "model-provided"})
    with pytest.raises(ValidationError):
        DevicesArgs.model_validate({"device_id": "model-provided"})


@pytest.mark.parametrize("term,day", [("오늘", "2026-10-30"), ("어제", "2026-10-29")])
def test_relative_days_use_seoul(term: str, day: str) -> None:
    start, end = resolve_relative_period(term, now=datetime(2026, 10, 29, 16, tzinfo=timezone.utc))
    assert start == day + "T00:00:00+09:00"
    assert (datetime.fromisoformat(end) - datetime.fromisoformat(start)).days == 1


def test_relative_period_rejects_ambiguous_or_naive() -> None:
    with pytest.raises(ToolError):
        resolve_relative_period("언젠가")
    with pytest.raises(ToolError):
        resolve_relative_period("오늘", now=datetime(2026, 10, 30))
