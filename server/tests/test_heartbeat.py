"""E-08: server JSON -> hello_ack -> simulator status interval."""
from __future__ import annotations

import asyncio
import json

import pytest

from simulator import virtual_device as sim
from .conftest import DEVICE_TOKEN, do_hello
from .test_llm_config import load_config_module, write_settings


def test_status_interval_loaded_independently_of_llm(tmp_path, monkeypatch) -> None:
    path = write_settings(tmp_path, model="")  # invalid LLM must not hide server settings
    data = json.loads(path.read_text())
    data["server"] = {"heartbeat_interval_sec": 60}
    path.write_text(json.dumps(data))
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    cfg = load_config_module()
    assert cfg.LOCAL_LLM_CONFIG_ERROR
    assert cfg.HEARTBEAT_INTERVAL_SEC == 60


@pytest.mark.parametrize("value", [0, -1, True, "60", None])
def test_invalid_status_interval_falls_back_to_protocol_default(tmp_path, monkeypatch, value) -> None:
    path = write_settings(tmp_path)
    data = json.loads(path.read_text())
    data["server"] = {"heartbeat_interval_sec": value}
    path.write_text(json.dumps(data))
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    assert load_config_module().HEARTBEAT_INTERVAL_SEC == 30


def test_missing_status_interval_uses_protocol_default(tmp_path, monkeypatch) -> None:
    path = write_settings(tmp_path)
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    assert load_config_module().HEARTBEAT_INTERVAL_SEC == 30


@pytest.mark.parametrize("interval", [60, 90])
def test_hello_ack_delivers_configured_status_interval(setup, ws_url, monkeypatch, interval) -> None:
    monkeypatch.setattr(setup["main"].config, "HEARTBEAT_INTERVAL_SEC", interval)
    with setup["client"].websocket_connect(ws_url,
            headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        assert do_hello(ws)["payload"]["heartbeat_interval_sec"] == interval


@pytest.mark.asyncio
@pytest.mark.parametrize("announced,expected", [(60, 60), (90, 90), (0, 30), (True, 30)])
async def test_simulator_uses_announced_interval(tmp_path, monkeypatch, announced, expected) -> None:
    device = sim.VirtualDevice("ws://localhost/ws", "phone001", "synthetic-token",
                               queue_path=str(tmp_path / "queue.jsonl"))

    class Socket:
        async def __aenter__(self) -> Socket:
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def send(self, text: str) -> None:
            pass

        async def recv(self) -> str:
            return json.dumps({"type": "hello_ack", "payload": {"heartbeat_interval_sec": announced}})

    def connect(*args: object, **kwargs: object) -> Socket:
        return Socket()

    async def listen(ws: Socket) -> None:
        pass

    monkeypatch.setattr(sim.websockets, "connect", connect)
    monkeypatch.setattr(device, "_listen", listen)
    await device._session(0, False)
    delays = []

    async def sleep(delay: float) -> None:
        delays.append(delay)
        raise asyncio.CancelledError()

    monkeypatch.setattr(sim.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        await device._status_loop(Socket())
    assert delays == [expected]
