"""Opt-in J6 integration: real local Qwen, temporary DB/server and synthetic WS.

Run: .venv/bin/python -m server.tests.live_monitor_agent
The LLM key is read with getpass and never persisted, logged or sent to the browser.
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
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from uuid import uuid4
from urllib.parse import urlsplit

import httpx
import uvicorn
import websockets
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion

from server.app import analysis, config, protocol
from server.app.db import Database, _lock


def report(case: str, **details: object) -> None:
    print(json.dumps({"case": case, **details}, ensure_ascii=False), flush=True)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def envelope(kind: str, payload: dict, request_id: str | None = None) -> dict:
    return {"protocol_version": "1.0", "type": kind, "message_id": str(uuid4()), "device_id": "phone001",
            "timestamp": protocol.now_iso(), "request_id": request_id, "payload": payload}


class Device:
    def __init__(self) -> None:
        self.ws = None
        self.task: asyncio.Task | None = None
        self.acks: dict[str, asyncio.Future] = {}
        self.queries: list[dict] = []

    async def connect(self, base: str) -> None:
        key = "additional_headers" if "additional_headers" in inspect.signature(websockets.connect).parameters else "extra_headers"
        self.ws = await websockets.connect(base.replace("http://", "ws://") + "/ws/v1/devices/phone001",
                                          **{key: {"Authorization": "Bearer synthetic-device"}})
        await self.ws.send(json.dumps(envelope("hello", {"app_version": "live-test", "capabilities": ["report", "event", "query"], "vlm_model": "synthetic"})))
        require(json.loads(await self.ws.recv())["type"] == "hello_ack", "Synthetic WS hello failed")
        self.task = asyncio.create_task(self.receive())

    async def receive(self) -> None:
        async for raw in self.ws:
            message = json.loads(raw)
            if message["type"] == "ack":
                pending = self.acks.get(message["payload"]["ack_message_id"])
                if pending is not None and not pending.done():
                    pending.set_result(message["payload"]["status"])
            elif message["type"] == "query":
                require(message["payload"]["capture_mode"] == "fresh_frame", "Query lost fresh_frame contract")
                self.queries.append(message)
                await self.ws.send(json.dumps(envelope("ack", {"ack_message_id": message["message_id"], "status": "accepted"}, message["request_id"])))
                await self.ws.send(json.dumps(envelope("query_result", {"status": "success",
                    "answer": "통로 전체를 큰 상자들이 가로막고 있어 사람이 통과할 수 없습니다.",
                    "capture_timestamp": protocol.now_iso(), "inference_ms": 10}, message["request_id"])))

    async def send_report(self, text: str) -> None:
        message = envelope("report", {"text": text, "analysis_kind": "periodic", "capture_timestamp": protocol.now_iso(), "inference_ms": 10})
        pending = asyncio.get_running_loop().create_future()
        self.acks[message["message_id"]] = pending
        await self.ws.send(json.dumps(message))
        require(await asyncio.wait_for(pending, 5) == "accepted", "Report ACK failed")
        del self.acks[message["message_id"]]

    async def close(self) -> None:
        if self.ws is not None:
            await self.ws.close()
        if self.task is not None:
            await self.task


async def wait_for(predicate: Callable[[], object], timeout: float = 60) -> object:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        await asyncio.sleep(0.1)
    raise AssertionError("Integration condition timed out")


class Browser:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.process = None
        self.ws = None
        self.serial = 0
        self.log = None

    async def start(self, base: str) -> None:
        cached = sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/**/headless_shell"))
        executable = str(cached[-1]) if cached else (shutil.which("chromium") or shutil.which("chromium-browser"))
        require(executable is not None, "Installed Chromium not found")
        path = self.directory / "chromium.log"
        self.log = path.open("w+")
        self.process = subprocess.Popen([executable, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
            "--no-proxy-server", "--user-data-dir=" + str(self.directory / "profile"), "--remote-debugging-port=0", "about:blank"],
            stdout=self.log, stderr=self.log)
        async with httpx.AsyncClient(trust_env=False, timeout=1) as client:
            for _ in range(100):
                match = re.search(r"DevTools listening on (ws://\S+)", path.read_text())
                if match:
                    pages = (await client.get("http://" + urlsplit(match[1]).netloc + "/json/list")).json()
                    if pages:
                        self.ws = await websockets.connect(next(page["webSocketDebuggerUrl"] for page in pages if page["type"] == "page"), max_size=12_000_000)
                        break
                await asyncio.sleep(0.1)
        require(self.ws is not None, "Chromium debug endpoint missing")
        await self.command("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
        await self.command("Page.navigate", {"url": base})
        await self.until("document.readyState==='complete' && !!document.getElementById('login-form')")
        await self.evaluate("""window.__liveAgent=[]; window.__liveMonitorRefresh=0;
          const originalFetch=window.fetch; window.fetch=async (...args)=>{
          const response=await originalFetch(...args); if(String(args[0])==='/api/v1/agent') response.clone().text().then(text=>{
            window.__liveAgent.push(text.split('\\n\\n').filter(frame=>frame.startsWith('data: ')).map(frame=>JSON.parse(frame.slice(6))));
          }); if(String(args[0])==='/api/v1/monitor-alerts/stream' && response.ok) {
            (async()=>{const reader=response.clone().body.getReader(), decoder=new TextDecoder(); let pending='';
              try {while(true){const chunk=await reader.read(); if(chunk.done)break; pending+=decoder.decode(chunk.value,{stream:true});
                let end; while((end=pending.indexOf('\\n\\n'))>=0){const frame=pending.slice(0,end);pending=pending.slice(end+2);
                  if(frame.startsWith('data: ') && JSON.parse(frame.slice(6)).type==='monitor_refresh')window.__liveMonitorRefresh++;
                }} } catch(_){} })();
          } return response; };""")
        await self.evaluate("localStorage.setItem('edge_sound','off'); document.getElementById('username').value='synthetic-admin'; document.getElementById('password').value='synthetic-password'; document.getElementById('login-form').requestSubmit();")
        await self.until("!document.getElementById('dash').hidden")

    async def command(self, method: str, params: dict | None = None) -> dict:
        self.serial += 1
        serial = self.serial
        await self.ws.send(json.dumps({"id": serial, "method": method, "params": params or {}}))
        while True:
            data = json.loads(await self.ws.recv())
            if data.get("id") == serial:
                require("error" not in data, "Browser command failed")
                return data.get("result", {})

    async def evaluate(self, expression: str) -> object:
        data = await self.command("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
        require("exceptionDetails" not in data, "Browser expression failed")
        return data.get("result", {}).get("value")

    async def until(self, expression: str, timeout: float = 140) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if await self.evaluate(expression):
                return
            await asyncio.sleep(0.1)
        raise AssertionError("Live browser condition timed out")

    async def ask(self, prompt: str) -> list[dict]:
        count = await self.evaluate("window.__liveAgent.length")
        await self.evaluate("document.getElementById('agent-prompt').value=" + json.dumps(prompt) + "; document.getElementById('agent-form').requestSubmit();")
        await self.until(f"window.__liveAgent.length>{count} && !document.getElementById('agent-send').disabled")
        return await self.evaluate("window.__liveAgent.at(-1)")

    async def close(self) -> None:
        if self.ws is not None:
            await self.ws.close()
        if self.process is not None:
            self.process.terminate()
            await asyncio.to_thread(self.process.wait, 5)
        if self.log is not None:
            self.log.close()
        self.ws, self.process, self.log = None, None, None


async def run(base: str, app_main: ModuleType, loop: asyncio.AbstractEventLoop, directory: Path,
              references_only: bool = False, browser_only: bool = False, acceptance: bool = False) -> None:
    async with analysis.new_client() as client:
        models = await client.models.list()
        require(any(model.id == config.LOCAL_LLM_MODEL for model in models.data), "Configured local model missing")
    report("local_models", passed=True, model=config.LOCAL_LLM_MODEL)
    device = Device()
    browser = Browser(directory)
    await device.connect(base)
    try:
        async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=150) as client:
            token = (await client.post("/api/v1/auth/login", json={"username": "synthetic-admin", "password": "synthetic-password"})).json()["token"]
            headers = {"Authorization": f"Bearer {token}"}
            cid = str(uuid4())

            async def ask(case: str, prompt: str, expected_tool: str | None = None) -> list[dict]:
                response = await client.post("/api/v1/agent", headers=headers, json={"prompt": prompt,
                    "timezone": "Asia/Seoul", "conversation_id": cid, "turn_id": str(uuid4())})
                require(response.status_code == 200, "Agent HTTP request failed")
                events = [json.loads(frame[6:]) for frame in response.text.split("\n\n") if frame.startswith("data: ")]
                tools = [source["tool"] for event in events if event["type"] == "done" for source in event.get("sources", [])]
                passed = bool(events and events[-1]["type"] == "done" and (expected_tool is None or expected_tool in tools))
                report(case, passed=passed, tools=tools, terminal=events[-1]["type"] if events else "missing")
                require(passed, "Required native monitoring Tool was not executed: " + case)
                return events

            async def jobs() -> list[dict]:
                return (await client.get("/api/v1/monitor-jobs?limit=200", headers=headers)).json()["jobs"]

            def count(table: str, job_id: str) -> int:
                with _lock:
                    return app_main.db.conn.execute(f"SELECT count(*) FROM {table} WHERE job_id=?", (job_id,)).fetchone()[0]

            async def browser_flow() -> None:
                await browser.start(base)
                for case, prompt, expected in (
                    ("browser_create", "앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.", "create_monitor_job"),
                    ("browser_pause", "방금 등록한 감시를 일시정지해 줘.", "pause_monitor_job"),
                    ("browser_resume", "그 감시를 다시 시작해 줘.", "resume_monitor_job"),
                    ("browser_cancel", "1번 현장 감시를 취소해 줘.", "cancel_monitor_job")):
                    current_jobs = await jobs()
                    report("browser_state", case_name=case, statuses=[job["status"] for job in current_jobs])
                    events = await browser.ask(prompt)
                    sources = events[-1].get("sources", [])
                    require(events[-1]["type"] == "done" and any(source["tool"] == expected for source in sources), "Live browser Tool chain failed: " + case)
                    report(case, passed=True, tools=[source["tool"] for source in sources])
                    if acceptance and case == "browser_create":
                        item = next(job for job in await jobs() if job["status"] == "active")
                        await browser.until("window.__liveMonitorRefresh>0")
                        before_refresh = await browser.evaluate("window.__liveMonitorRefresh")
                        for _ in range(item["confirmations"]):
                            await device.send_report("작업자 한 명이 출입구로 들어와 화면 중앙 통로에 서 있습니다.")
                        await wait_for(lambda: count("monitor_alerts", item["job_id"]) == 1, timeout=120)
                        await browser.until(f"window.__liveMonitorRefresh>{before_refresh} && document.querySelectorAll('.monitor-alert').length===1")
                        report("chat_to_db_report_qwen_sse_dom", passed=True)
                        await browser.evaluate("document.querySelector('.monitor-alert button').click()")
                        await browser.until("document.getElementById('monitor-unread').textContent==='0' && document.querySelectorAll('.monitor-alert').length===0")
                        report("browser_mark_read", passed=True)
                if acceptance:
                    events = await browser.ask("앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.")
                    require(any(source["tool"] == "create_monitor_job" for source in events[-1].get("sources", [])), "Closed-window Job was not created by chat")
                    item = next(job for job in await jobs() if job["status"] == "active")
                    await browser.close()
                    for _ in range(item["confirmations"]):
                        await device.send_report("작업자 두 명이 통로 중앙에 서 있습니다.")
                    await wait_for(lambda: count("monitor_alerts", item["job_id"]) == 1, timeout=120)
                    await browser.start(base)
                    await browser.until("document.getElementById('monitor-unread').textContent==='1' && document.querySelectorAll('.monitor-alert').length===1")
                    await browser.evaluate("document.getElementById('monitor-unread-only').click()")
                    await browser.until("document.querySelectorAll('.monitor-alert').length===2 && document.querySelectorAll('.monitor-alert.unread').length===1")
                    ids = await browser.evaluate("Array.from(document.querySelectorAll('.monitor-alert'),node=>node.dataset.alertId)")
                    require(len(set(ids)) == 2, "Reopened browser duplicated an alert")
                    data = (await client.get("/api/v1/monitor-alerts", headers=headers)).json()
                    require(data["unread_count"] == 1 and sum(bool(row["read_at"]) for row in data["alerts"]) == 1, "Read mark did not survive browser close")
                    report("closed_window_accumulation_reopen_read_dedup", passed=True, alerts=2, unread=1)
                    events = await browser.ask("1번 현장 감시를 취소해 줘.")
                    require(any(source["tool"] == "cancel_monitor_job" for source in events[-1].get("sources", [])), "Reopened browser cancellation failed")
                screenshot = await browser.command("Page.captureScreenshot", {"format": "png"})
                Path("/tmp/edge-vlm-monitor-live.png").write_bytes(base64.b64decode(screenshot["data"]))
                require(all(job["status"] == "cancelled" for job in await jobs()), "Synthetic Jobs were not cancelled")
                require(not app_main.query_service.pending, "Query metadata was not cleaned")
                report("complete", passed=True, jobs=len(await jobs()), query_count=len(device.queries))

            if browser_only:
                for _ in range(2):
                    created = await client.post("/api/v1/monitor-jobs", headers={**headers, "Idempotency-Key": str(uuid4())}, json={"device_id": "phone001",
                        "condition_text": "합성 종료 이력", "duration_seconds": 3600, "mode": "event_driven"})
                    require(created.status_code == 201, "Synthetic history creation failed")
                    cancelled = await client.post("/api/v1/monitor-jobs/" + created.json()["job_id"] + "/cancel", headers=headers)
                    require(cancelled.status_code == 200, "Synthetic history cancellation failed")
                await browser_flow()
                return

            await ask("native_devices", "현재 등록된 장치 목록을 보여줘.", "get_devices")
            await ask("create_event", "앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.", "create_monitor_job")
            event_job = (await jobs())[0]
            require(event_job["mode"] == "event_driven", "Default mode changed")
            await ask("list_jobs", "현재 실행 중인 감시 목록을 보여줘.", "list_monitor_jobs")
            await ask("pause_reference", "방금 등록한 감시를 일시정지해 줘.", "pause_monitor_job")
            require((await jobs())[0]["status"] == "paused", "Pause did not persist")
            await ask("resume_reference", "그 감시를 다시 시작해 줘.", "resume_monitor_job")
            require((await jobs())[0]["status"] == "active", "Resume did not persist")
            if references_only:
                await ask("cancel_reference", "방금 만든 감시를 취소해 줘.", "cancel_monitor_job")
                report("reference_complete", passed=True)
                return
            for number in range(event_job["confirmations"]):
                require(number < 4, "Unexpected confirmations from natural registration")
                await device.send_report("작업자 한 명이 출입구로 들어와 화면 중앙 통로에 서 있습니다.")
                await wait_for(lambda: count("monitor_runs", event_job["job_id"]) >= number + 1)
            require(count("monitor_alerts", event_job["job_id"]) == 1, "Real semantic event evaluation did not alert")
            report("event_report_real_semantic_alert", passed=True, observations=event_job["confirmations"])
            await ask("get_reference", "방금 만든 감시의 상세를 보여줘.", "get_monitor_job")
            await ask("list_alerts", "미확인 감시 알림을 보여줘.", "list_monitor_alerts")
            await ask("cancel_device", "1번 현장 감시를 취소해 줘.", "cancel_monitor_job")
            require((await jobs())[0]["status"] == "cancelled", "Cancellation did not persist")
            before = len(await jobs())
            missing = await ask("missing_fields", "사람이 나타나면 알려줘.")
            answer = "".join(event.get("text", "") for event in missing if event["type"] == "delta")
            require(len(await jobs()) == before and "장치" in answer and "기간" in answer, "Missing fields were not clarified")
            await ask("create_periodic", "1번 현장을 1분마다 확인해서 통로가 막히면 2시간 동안 알려줘.", "create_monitor_job")
            periodic = next(job for job in await jobs() if job["mode"] == "periodic_query")
            require(periodic["interval_seconds"] == 60, "Explicit interval changed")
            report("periodic_wait", next_run_at=periodic["next_run_at"], confirmations=periodic["confirmations"])
            await wait_for(lambda: count("monitor_alerts", periodic["job_id"]) == 1, timeout=200)
            report("periodic_real_ws_semantic_alert", passed=True, queries=len(device.queries))
            await ask("cancel_periodic", "방금 만든 감시를 취소해 줘.", "cancel_monitor_job")

            async def semantic_cases() -> list[str]:
                from server.app.monitor_evaluator import ConditionEvaluator, Observation
                evaluator = ConditionEvaluator(app_main.get_db(), llm_lock=app_main.analysis_service.lock)
                results = []
                for text in ("통로 전체를 큰 상자가 가로막고 있어 통행이 불가능합니다.",
                             "통로 전체가 완전히 비어 있고 작업자들이 통로를 자유롭게 통과하고 있습니다.",
                             "카메라 렌즈가 가려져 통로 상태를 관찰할 수 없습니다."):
                    decision = await evaluator.judge("통로가 막히면", Observation(observation_id=str(uuid4()), device_id="phone001", observed_at=datetime.now(timezone.utc), text=text))
                    results.append(decision.match)
                return results
            matches = await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(semantic_cases(), loop))
            report("semantic_true_false_unknown", passed=matches == ["true", "false", "unknown"], matches=matches)
            require(matches == ["true", "false", "unknown"], "Semantic three-state evaluation failed")

            await browser_flow()
    finally:
        await browser.close()
        await device.close()


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--references-only", action="store_true")
    parser.add_argument("--browser-only", action="store_true", help="Reproduce browser changes with two cancelled history Jobs")
    parser.add_argument("--acceptance", action="store_true", help="J7: include real chat/report/Qwen/SSE/DOM and closed-window persistence checks")
    parser.add_argument("--trace", action="store_true", help="Print only native tool names/argument field names and safe error codes")
    arguments = parser.parse_args()
    if arguments.acceptance and not arguments.browser_only:
        parser.error("--acceptance requires --browser-only (isolated J7 alert history)")
    config.LOCAL_LLM_API_KEY = getpass.getpass("Local LLM key (hidden): ")
    analysis.validate_configuration()
    if arguments.trace:
        original_client = analysis.new_client
        def traced_client() -> AsyncOpenAI:
            client = original_client()
            original_create = client.chat.completions.create
            async def create(**kwargs: object) -> ChatCompletion:
                response = await original_create(**kwargs)
                prior_errors = []
                for message in kwargs.get("messages", []):
                    if message.get("role") == "tool":
                        parsed = json.loads(message["content"])
                        if "error" in parsed:
                            prior_errors.append(parsed["error"]["code"])
                calls = []
                if response.choices:
                    for call in response.choices[0].message.tool_calls or []:
                        try:
                            fields = sorted(json.loads(call.function.arguments))
                        except (ValueError, TypeError):
                            fields = ["invalid_json"]
                        calls.append({"name": call.function.name, "fields": fields})
                report("native_trace", calls=calls, prior_error_codes=prior_errors, tool_choice=kwargs.get("tool_choice"))
                return response
            client.chat.completions.create = create
            return client
        analysis.new_client = traced_client
    with tempfile.TemporaryDirectory(prefix="edge-vlm-live-monitor-") as temporary:
        directory = Path(temporary)
        config.DB_PATH = str(directory / "synthetic.db")
        config.ADMIN_USERNAME, config.ADMIN_PASSWORD, config.REQUIRE_ADMIN_AUTH = "synthetic-admin", "synthetic-password", True
        db = Database(config.DB_PATH)
        db.upsert_device("phone001", "synthetic-device", name="1번 현장")
        db.conn.close()
        from server.app import main as app_main
        logging.getLogger().setLevel(logging.WARNING)
        for name in ("edge-vlm", "edge-vlm.agent", "httpx", "httpcore", "openai", "apscheduler"):
            logging.getLogger(name).setLevel(logging.WARNING)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app_main.app, workers=1, log_level="warning", access_log=False))
        loops: list[asyncio.AbstractEventLoop] = []
        def serve() -> None:
            event_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(event_loop)
            loops.append(event_loop)
            event_loop.run_until_complete(server.serve(sockets=[listener]))
            event_loop.close()
        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            require(server.started, "Temporary monitor server did not start")
            asyncio.run(run(base, app_main, loops[0], directory, arguments.references_only, arguments.browser_only, arguments.acceptance))
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
            config.LOCAL_LLM_API_KEY = ""
            require(not thread.is_alive(), "Temporary monitor server did not stop")
            if app_main.db is not None:
                app_main.db.conn.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Assertion messages are local static test descriptions, never upstream responses.
        report("failed", kind=type(exc).__name__, reason=str(exc) if isinstance(exc, AssertionError) else "Integration execution failed")
        raise SystemExit(1) from None
