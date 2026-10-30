"""Opt-in acceptance: actual UI + local LLM + synthetic WS devices/temp DB.

Run from repository root: .venv/bin/python server/tests/live_agent_browser.py
Never uses the operational DB, device tokens, or administrator credentials.
"""
from __future__ import annotations

import asyncio
import base64
import getpass
import inspect
import json
import logging
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.app import analysis, config, protocol
from server.app.db import Database


def envelope(device: str, kind: str, payload: dict, rid: str | None = None) -> dict:
    return {"protocol_version": "1.0", "type": kind, "message_id": str(uuid.uuid4()),
            "device_id": device, "timestamp": protocol.now_iso(), "request_id": rid, "payload": payload}


async def synthetic_device(base: str, device: str, ready: asyncio.Event, sent: list[dict]) -> None:
    header = {"Authorization": "Bearer acceptance-device"}
    options = {"additional_headers": header} if "additional_headers" in inspect.signature(websockets.connect).parameters else {"extra_headers": header}
    async with websockets.connect(base.replace("http://", "ws://") + "/ws/v1/devices/" + device, **options) as ws:
        await ws.send(json.dumps(envelope(device, "hello", {"app_version": "acceptance", "capabilities": ["query"], "vlm_model": "synthetic"})))
        assert json.loads(await ws.recv())["type"] == "hello_ack"
        ready.set()
        async for raw in ws:
            msg = json.loads(raw)
            assert msg["type"] == "query" and msg["payload"]["capture_mode"] == "fresh_frame"
            sent.append({"device_id": device, "request_id": msg["request_id"]})
            await ws.send(json.dumps(envelope(device, "ack", {"ack_message_id": msg["message_id"], "status": "accepted"}, msg["request_id"])))
            captured = datetime.fromisoformat("2026-10-30T12:00:00+09:00") + timedelta(seconds=len(sent))
            text = "작업자 1명이 보이고 통로에 장애물은 보이지 않습니다." if device == "phone001" else "작업자 3명과 통로의 상자가 보입니다."
            await ws.send(json.dumps(envelope(device, "query_result", {"status": "success", "answer": text,
                "capture_timestamp": captured.isoformat(), "inference_ms": 10}, msg["request_id"])))


async def browser_cases(base: str, sent: list[dict], directory: Path) -> None:
    cached = sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/**/headless_shell"))
    executable = str(cached[-1]) if cached else (shutil.which("chromium") or shutil.which("chromium-browser"))
    if executable is None:
        raise RuntimeError("Installed Chromium is required")
    log_path = directory / "browser.log"
    with log_path.open("w+") as browser_log:
        process = subprocess.Popen([executable, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
            "--no-proxy-server", "--user-data-dir=" + str(directory / "profile"), "--remote-debugging-port=0", "about:blank"],
            stdout=browser_log, stderr=browser_log)
        try:
            pages = []
            async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
                for _ in range(100):
                    match = re.search(r"DevTools listening on (ws://\S+)", log_path.read_text())
                    if match:
                        pages = (await client.get("http://" + urlsplit(match.group(1)).netloc + "/json/list")).json()
                        if pages:
                            break
                    await asyncio.sleep(0.1)
            if not pages:
                raise RuntimeError("Chromium debug endpoint did not start")
            debug = next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page")
            async with websockets.connect(debug, max_size=12_000_000) as ws:
                next_id = 0

                async def command(method: str, params: dict | None = None) -> dict:
                    nonlocal next_id
                    next_id += 1
                    id_ = next_id
                    await ws.send(json.dumps({"id": id_, "method": method, "params": params or {}}))
                    while True:
                        reply = json.loads(await ws.recv())
                        if reply.get("id") == id_:
                            if "error" in reply:
                                raise RuntimeError(reply["error"])
                            return reply.get("result", {})

                async def evaluate(expression: str) -> object:
                    result = await command("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
                    if result.get("exceptionDetails"):
                        raise AssertionError("Browser script failed during live acceptance")
                    return result.get("result", {}).get("value")

                async def wait_for(expression: str, timeout: float = 10) -> None:
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        if await evaluate(expression):
                            return
                        await asyncio.sleep(0.1)
                    raise AssertionError("Browser acceptance condition timed out")

                await command("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
                await command("Page.navigate", {"url": base})
                await wait_for("!!document.getElementById('login-form')")
                await evaluate("localStorage.setItem('edge_sound','off'); document.getElementById('username').value='acceptance-admin'; document.getElementById('password').value='acceptance-password'; document.getElementById('login-form').requestSubmit();")
                await wait_for("!document.getElementById('dash').hidden && document.querySelectorAll('.dev-card').length===2")
                # Observe real SSE without replacing transport, authentication or UI rendering.
                await evaluate("""window.__lastAcceptance=null; window.__realFetch=window.fetch;
                    window.fetch=async(...args)=>{const response=await window.__realFetch(...args);
                    if(String(args[0])==='/api/v1/agent'){response.clone().text().then(text=>{
                    window.__lastAcceptance=text.split('\\n').filter(line=>line.startsWith('data: ')).map(line=>JSON.parse(line.slice(6)));});}
                    return response;};""")
                cases = [
                    ("history", "phone001의 지난 1시간 변화를 정리해 줘."),
                    ("current", "1번 현장의 현재 상황을 확인해 줘."),
                    ("mixed", "phone001의 지난 2시간 동안 통로에 장애물이 있었어? 지금도 있어?"),
                    ("compare", "1번 현장과 2번 현장의 현재 차이점을 알려줘."),
                ]
                for label, question in cases:
                    before = len(sent)
                    await evaluate("window.__lastAcceptance=null; document.getElementById('agent-prompt').value=" + json.dumps(question) + "; document.getElementById('agent-form').requestSubmit();")
                    await wait_for("!!window.__lastAcceptance && !document.getElementById('agent-send').disabled", 130)
                    terminal = await evaluate("window.__lastAcceptance.at(-1)")
                    assert isinstance(terminal, dict)
                    sources = terminal.get("sources", [])
                    names = [s["tool"] for s in sources]
                    live = [s for s in sources if s["tool"] == "request_visual_analysis"]
                    ok = terminal["type"] == "done" and not terminal.get("partial")
                    if label == "history":
                        ok = ok and len(sent) == before and any(s.get("count") == 2 for s in sources)
                    elif label == "current":
                        ok = ok and len(sent) == before + 1 and live[0]["device_id"] == "phone001"
                    elif label == "mixed":
                        ok = ok and bool(live) and "get_observation_history" in names and names.index("get_observation_history") < names.index("request_visual_analysis")
                    else:
                        ok = ok and len(sent) == before + 2 and {s["device_id"] for s in live} == {"phone001", "phone002"}
                    rendered = await evaluate("document.querySelector('.agent-exchange:last-child .agent-sources').textContent.includes('phone001') && !!document.querySelector('.agent-exchange:last-child .agent-answer').textContent.trim()")
                    ok = ok and bool(rendered)
                    print(json.dumps({"case": label, "passed": ok, "terminal": terminal["type"], "code": terminal.get("code"), "tools": names, "device_requests": len(sent) - before}), flush=True)
                    assert ok, "Live browser case did not meet acceptance"
                await evaluate("document.getElementById('agent-card').scrollIntoView({block:'start'}); window.scrollBy(0,-document.getElementById('topbar').offsetHeight-8)")
                screenshot = await command("Page.captureScreenshot", {"format": "png"})
                Path("/tmp/edge-vlm-agent-live-acceptance.png").write_bytes(base64.b64decode(screenshot["data"]))
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


async def run(base: str, directory: Path) -> None:
    sent: list[dict] = []
    ready = [asyncio.Event(), asyncio.Event()]
    tasks = [asyncio.create_task(synthetic_device(base, device, flag, sent)) for device, flag in zip(("phone001", "phone002"), ready)]
    try:
        await asyncio.wait_for(asyncio.gather(*(flag.wait() for flag in ready)), timeout=10)
        await browser_cases(base, sent, directory)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def main() -> None:
    if not config.LOCAL_LLM_API_KEY:
        config.LOCAL_LLM_API_KEY = getpass.getpass("Local LLM key: ")
    analysis.validate_configuration()
    with tempfile.TemporaryDirectory(prefix="edge-vlm-live-acceptance-") as temporary:
        directory = Path(temporary)
        config.DB_PATH = str(directory / "synthetic.db")
        config.ADMIN_USERNAME, config.ADMIN_PASSWORD, config.REQUIRE_ADMIN_AUTH = "acceptance-admin", "acceptance-password", True
        config.AGENT_MAX_ITERATIONS, config.AGENT_MAX_VISUAL_CALLS, config.AGENT_TIMEOUT_SEC = 6, 2, 120
        analysis.local_now = lambda tz: datetime(2026, 10, 30, 12, tzinfo=tz)
        db = Database(config.DB_PATH)
        for device, name in [("phone001", "1번 현장"), ("phone002", "2번 현장")]:
            db.upsert_device(device, "acceptance-device", name=name)
        for when, text in [("10:30:00", "통로에 장애물로 의심되는 상자가 있습니다."), ("11:10:00", "작업자 1명이 관찰됩니다."), ("11:40:00", "작업자 3명이 관찰되며 장애물은 보이지 않습니다.")]:
            stamp, mid = "2026-10-30T" + when + "+09:00", str(uuid.uuid4())
            db.insert_message("phone001", mid, "report", {"text": text, "analysis_kind": "periodic", "capture_timestamp": stamp, "inference_ms": 1}, stamp)
            with db.conn:
                db.conn.execute("UPDATE messages SET received_at=? WHERE message_id=?", (stamp, mid))
        db.conn.close()
        from server.app import main as app_main
        for name in ("edge-vlm", "edge-vlm.agent", "httpx"):
            logging.getLogger(name).setLevel(logging.WARNING)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app_main.app, host="127.0.0.1", port=port, workers=1, log_level="warning", access_log=False))
        thread = threading.Thread(target=lambda: asyncio.run(server.serve(sockets=[listener])), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started, "Temporary acceptance server did not start"
            asyncio.run(run(f"http://127.0.0.1:{port}", directory))
            assert not app_main.query_service.pending
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
            if thread.is_alive():
                raise RuntimeError("Temporary acceptance server did not stop")


if __name__ == "__main__":
    main()
