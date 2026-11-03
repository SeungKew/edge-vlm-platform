"""E-33 독립 Chromium 프로필/관리자 간 확인 공유. 임시 DB·합성 이벤트만 사용한다.

실행: .venv/bin/python server/tests/event_alarm_browser.py
실제 단말/LLM/SMS나 운영 DB를 사용하지 않는다.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.app.admin_accounts import create_account
from server.app.db import Database
from server.tests import agent_ui_browser as ui


class Acceptance:
    def __init__(self, directory: Path) -> None:
        self.database = directory / 'alarms.db'
        self.log = directory / 'server.log'
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            self.port = listener.getsockname()[1]
        self.url = f'http://127.0.0.1:{self.port}'
        self.process: subprocess.Popen | None = None
        store = Database(str(self.database))
        store.upsert_device('phone001', 'synthetic-device-token')
        create_account(store, 'alarm-test-operator', 'synthetic-operator-password')
        store.conn.close()
        self.seed('warning')
        self.seed('critical')

    def seed(self, severity: str) -> None:
        store = Database(str(self.database))
        try:
            store.insert_message('phone001', str(uuid4()), 'event', {
                'text': '합성 교차 브라우저 알림', 'event_code': 'smoke_suspected', 'severity': severity},
                datetime.now(timezone.utc).isoformat())
        finally:
            store.conn.close()

    def start(self) -> None:
        environment = dict(os.environ)
        environment.update(EDGE_VLM_DB_PATH=str(self.database), EDGE_VLM_ADMIN_USERNAME='alarm-test-admin',
            EDGE_VLM_ADMIN_PASSWORD='synthetic-admin-password', EDGE_VLM_REQUIRE_ADMIN_AUTH='true', LOCAL_LLM_API_KEY='')
        with self.log.open('a') as output:
            self.process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'server.app.main:app',
                '--host', '127.0.0.1', '--port', str(self.port), '--workers', '1', '--no-access-log', '--log-level', 'warning'],
                cwd=ROOT, env=environment, stdout=output, stderr=output)
        with httpx.Client(trust_env=False, timeout=0.3) as client:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    if client.get(self.url + '/health').status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                if self.process.poll() is not None:
                    break
                time.sleep(0.05)
        raise RuntimeError('임시 서버를 시작하지 못했습니다.')

    def stop(self) -> None:
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)
            self.process = None

    async def run(self, debug_url: str, monitor: bool = False, dashboard: bool = False,
                  dark: bool = False, photos: bool = False) -> None:
        origin = 'http://' + debug_url.split('/')[2]
        async with httpx.AsyncClient(trust_env=False) as client:
            browser_url = (await client.get(origin + '/json/version')).json()['webSocketDebuggerUrl']
        async with websockets.connect(browser_url, max_size=12000000) as connection:
            counter = 0

            async def command(method: str, params: dict | None = None, session: str | None = None) -> dict:
                nonlocal counter
                counter += 1
                message = {'id': counter, 'method': method, 'params': params or {}}
                if session:
                    message['sessionId'] = session
                await connection.send(json.dumps(message))
                while True:
                    response = json.loads(await connection.recv())
                    if response.get('id') == counter:
                        if 'error' in response:
                            raise RuntimeError(str(response['error']))
                        return response.get('result', {})

            async def evaluate(session: str, expression: str) -> object:
                result = await command('Runtime.evaluate', {'expression': expression, 'returnByValue': True, 'awaitPromise': True}, session)
                if result.get('exceptionDetails'):
                    raise AssertionError(str(result['exceptionDetails']))
                return result.get('result', {}).get('value')

            async def wait(session: str, expression: str) -> None:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    if await evaluate(session, expression):
                        return
                    await asyncio.sleep(0.05)
                raise AssertionError('브라우저 상태 대기 실패: ' + expression)

            async def login(session: str, username: str, password: str) -> None:
                await wait(session, '!!document.getElementById("login-form")')
                await evaluate(session, 'document.getElementById("username").value=' + json.dumps(username)
                    + ';document.getElementById("password").value=' + json.dumps(password)
                    + ';document.getElementById("login-form").requestSubmit();')
                await wait(session, 'typeof eventAlarmSession!=="undefined" && eventAlarmSession?.hydrated')

            contexts = []
            sessions = []
            try:
                for width in (1280, 390):
                    context = (await command('Target.createBrowserContext'))['browserContextId']
                    contexts.append(context)
                    target = (await command('Target.createTarget', {'url': 'about:blank', 'browserContextId': context}))['targetId']
                    session = (await command('Target.attachToTarget', {'targetId': target, 'flatten': True}))['sessionId']
                    sessions.append(session)
                    await command('Page.enable', session=session)
                    await command('Emulation.setDeviceMetricsOverride', {'width': width, 'height': 900, 'deviceScaleFactor': 1, 'mobile': False}, session)
                    await command('Page.navigate', {'url': self.url}, session)
                a, b = sessions
                await login(a, 'alarm-test-admin', 'synthetic-admin-password')
                await login(b, 'alarm-test-operator', 'synthetic-operator-password')
                for session in sessions:
                    await wait(session, 'activeAlerts.length===2 && !document.getElementById("alarm-banner").hidden')
                await evaluate(a, 'document.getElementById("alarm-dismiss").click()')
                await wait(a, 'activeAlerts.length===1 && document.getElementById("alarm-banner").hidden')
                await evaluate(b, 'refreshEventAlarms()')
                await wait(b, 'activeAlerts.length===1 && document.getElementById("alarm-banner").hidden')
                await evaluate(b, 'document.querySelector("#alert-list .xbtn").click()')
                await wait(b, 'activeAlerts.length===0')
                await evaluate(a, 'refreshEventAlarms()')
                await wait(a, 'activeAlerts.length===0')
                # 실제 서버 재시작 후 새 토큰으로 로그인해도 확인 상태는 DB에서 유지된다.
                self.stop()
                self.start()
                for session in sessions:
                    await evaluate(session, 'showLogin()')
                await login(a, 'alarm-test-admin', 'synthetic-admin-password')
                await login(b, 'alarm-test-operator', 'synthetic-operator-password')
                for session in sessions:
                    await wait(session, 'activeAlerts.length===0 && document.getElementById("alarm-banner").hidden')
                self.seed('critical')
                for session in sessions:
                    await evaluate(session, 'refreshEventAlarms()')
                    await wait(session, 'activeAlerts.length===1 && !document.getElementById("alarm-banner").hidden')
                await evaluate(a, 'clearAlerts()')
                await evaluate(b, 'refreshEventAlarms()')
                await wait(b, 'activeAlerts.length===0 && document.getElementById("alarm-banner").hidden')
                print('PASS: independent desktop/mobile profiles, separate admins, banner/X/all shared, server restart, new UUID event', flush=True)
            finally:
                for context in contexts:
                    await command('Target.disposeBrowserContext', {'browserContextId': context})


def main() -> None:
    with tempfile.TemporaryDirectory(prefix='edge-vlm-event-alarm-') as directory:
        acceptance = Acceptance(Path(directory))
        try:
            acceptance.start()
            ui.run_checks = acceptance.run
            sys.argv = [sys.argv[0]]
            ui.main()
        finally:
            acceptance.stop()


if __name__ == '__main__':
    main()
