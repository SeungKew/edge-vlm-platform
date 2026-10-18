"""M1 test fixtures: isolated tmp DB + provisioned device + admin headers."""
from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.abspath(ROOT))

from server.app import config as cfg  # noqa: E402
from server.app.db import Database  # noqa: E402

DEVICE_ID = "phone001"
DEVICE_TOKEN = "test-device-token-abc123"
ADMIN_USER = "admin"
ADMIN_PASS = "test-admin-pass"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def env(device_id: str = DEVICE_ID, type_: str = "report", payload: dict | None = None,
        request_id: str | None = None) -> dict:
    return {
        "protocol_version": "1.0",
        "type": type_,
        "message_id": str(uuid.uuid4()),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": request_id,
        "payload": payload or {},
    }


def good_report(text: str = "작업자 2명이 관찰되며 특이사항은 없습니다.") -> dict:
    return {"text": text, "analysis_kind": "periodic",
            "capture_timestamp": now_iso(), "inference_ms": 100}


@pytest.fixture()
def setup(tmp_path, monkeypatch):
    db_path = str(tmp_path / "t.db")
    monkeypatch.setattr(cfg, "DB_PATH", db_path)
    monkeypatch.setattr(cfg, "ADMIN_USERNAME", ADMIN_USER)
    monkeypatch.setattr(cfg, "ADMIN_PASSWORD", ADMIN_PASS)
    monkeypatch.setattr(cfg, "REQUIRE_ADMIN_AUTH", True)
    Database(db_path).upsert_device(DEVICE_ID, DEVICE_TOKEN, name="test phone")
    from server.app import main
    import importlib
    importlib.reload(main)
    with TestClient(main.app) as client:
        r = client.post("/api/v1/auth/login",
                        json={"username": ADMIN_USER, "password": ADMIN_PASS})
        assert r.status_code == 200, r.text
        headers = {"Authorization": f"Bearer {r.json()['token']}"}
        yield {"client": client, "headers": headers, "db_path": db_path, "main": main}


@pytest.fixture()
def ws_url():
    return f"/ws/v1/devices/{DEVICE_ID}"


def hello_msg() -> dict:
    return env(type_="hello", payload={"app_version": "0.1.0",
                                       "capabilities": ["report", "event", "query"],
                                       "vlm_model": "mock"})


def do_hello(ws) -> dict:
    ws.send_text(json.dumps(hello_msg(), ensure_ascii=False))
    return json.loads(ws.receive_text())
