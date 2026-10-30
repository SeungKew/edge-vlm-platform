"""Queued report/event rejection diagnostics, without recording payload values."""
from __future__ import annotations

import json
import logging

import pytest

from server.app import protocol
from .conftest import DEVICE_ID, DEVICE_TOKEN, do_hello, env, good_report, now_iso


@pytest.mark.parametrize("kind,payload,field", [
    ("hello", {}, "app_version"),
    ("hello", {"app_version": "1", "capabilities": "report"}, "capabilities"),
    ("report", {"text": ""}, "text"),
    ("report", {"text": "x", "analysis_kind": "legacy"}, "analysis_kind"),
    ("report", {"text": "x", "analysis_kind": "periodic", "capture_timestamp": "2026-10-30T12:00:00"}, "capture_timestamp"),
    ("report", {"text": "x", "analysis_kind": "periodic", "capture_timestamp": now_iso(), "inference_ms": 1.5}, "inference_ms"),
    ("event", {"event_code": "BAD"}, "event_code"),
    ("event", {"event_code": "smoke", "severity": "high"}, "severity"),
    ("event", {"event_code": "smoke", "severity": "warning", "text": ""}, "text"),
    ("event", {"event_code": "smoke", "severity": "warning", "text": "x"}, "capture_timestamp"),
    ("status", {"battery_percent": 101}, "battery_percent"),
    ("status", {"charging": "true"}, "charging"),
    ("status", {}, "camera_state"),
    ("status", {"camera_state": "ready"}, "vlm_state"),
    ("ack", {}, "ack_message_id"),
    ("ack", {"ack_message_id": "9856d5f6-68bb-46a4-bb9f-cd9420f1b9f8", "status": "bad"}, "status"),
    ("query_result", {}, "status"),
    ("query_result", {"status": "success"}, "answer"),
    ("query_result", {"status": "success", "answer": "x"}, "capture_timestamp"),
    ("query_result", {"status": "success", "answer": "x", "capture_timestamp": now_iso()}, "inference_ms"),
    ("query_result", {"status": "error"}, "error_code"),
    ("query_result", {"status": "error", "error_code": "VLM_FAILURE"}, "error_message"),
])
def test_payload_issue_names_field_without_changing_code(kind: str, payload: dict, field: str) -> None:
    assert protocol.validate_payload(kind, payload) == "INVALID_PAYLOAD"
    issue = protocol.payload_validation_issue(kind, payload)
    assert issue is not None and f"{kind}.{field}" in issue


def test_retransmitted_queue_rejection_identifies_message_and_preserves_valid_neighbor(setup: dict, caplog: pytest.LogCaptureFixture) -> None:
    client, store = setup["client"], setup["main"].db
    caplog.set_level(logging.WARNING, logger="edge-vlm")
    secret = "private-observation-not-for-logs"
    bad = env(payload={**good_report(secret), "analysis_kind": "private-invalid-value"})
    good = env(payload=good_report("synthetic observation"))
    with client.websocket_connect(f"/ws/v1/devices/{DEVICE_ID}", headers={"Authorization": "Bearer " + DEVICE_TOKEN}) as ws:
        assert do_hello(ws)["type"] == "hello_ack"
        for _ in range(2):
            ws.send_text(json.dumps(bad))
            error = json.loads(ws.receive_text())
            assert error["type"] == "error" and error["payload"]["error_code"] == "INVALID_PAYLOAD"
            assert error["payload"]["related_message_id"] == bad["message_id"]
            assert "report.analysis_kind" in error["payload"]["error_message"]
            assert store.count_message(DEVICE_ID, bad["message_id"]) == 0
        ws.send_text(json.dumps(good))
        assert json.loads(ws.receive_text())["type"] == "ack"
        assert store.count_message(DEVICE_ID, good["message_id"]) == 1
    assert "report.analysis_kind" in caplog.text
    assert secret not in caplog.text and "private-invalid-value" not in caplog.text and DEVICE_TOKEN not in caplog.text
