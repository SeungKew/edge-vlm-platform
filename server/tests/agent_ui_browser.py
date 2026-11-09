"""Run focused UI behavior checks in installed Chromium; no extra packages.

Usage: .venv/bin/python server/tests/agent_ui_browser.py
Synthetic API/SSE only; requires a locally installed Chromium executable.
"""
from __future__ import annotations

import asyncio
import base64
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[2]


async def run_checks(debug_url: str, monitor: bool = False, dashboard: bool = False, dark: bool = False,
                     photos: bool = False, timezone_name: str | None = None) -> None:
    async with websockets.connect(debug_url, max_size=12_000_000) as socket:
        next_id = 0

        async def command(method: str, params: dict | None = None) -> dict:
            nonlocal next_id
            next_id += 1
            id_ = next_id
            await socket.send(json.dumps({"id": id_, "method": method, "params": params or {}}))
            while True:
                reply = json.loads(await socket.recv())
                if reply.get("id") == id_:
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply.get("result", {})

        if timezone_name is not None:
            await command("Emulation.setTimezoneOverride", {"timezoneId": timezone_name})

        html = (ROOT / "web/index.html").read_text()
        css = (ROOT / "web/styles.css").read_text()
        app = (ROOT / "web/app.js").read_text()
        theme = (ROOT / "web/theme.js").read_text()
        harness = (ROOT / "server/tests/browser" / ("monitor_ui.js" if monitor else "agent_ui.js")).read_text()
        if dashboard:
            prelude = harness.split("// BROWSER_CHECKS\n", 1)[0]
            harness = prelude + "// BROWSER_CHECKS\n" + (ROOT / "server/tests/browser/dashboard_ui.js").read_text()
        if photos:
            prelude = harness.split("// BROWSER_CHECKS\n", 1)[0]
            harness = prelude + "// BROWSER_CHECKS\n" + (ROOT / "server/tests/browser/photo_ui.js").read_text()
        artifact = "photo" if photos else "dashboard" if dashboard else "monitor" if monitor else "agent"
        if dark:
            artifact += "-dark"
        if timezone_name is not None:
            artifact += "-" + timezone_name.replace("/", "-")
        import re

        html = re.sub(r'<link rel="stylesheet"[^>]+>', "<style>" + css + "</style>", html)
        html = re.sub(r'<script src="/static/app.js[^>]*></script>', lambda _: "<script>" + app + "</script>", html)
        html = re.sub(r'<script src="/static/theme.js[^>]*></script>', lambda _: "<script>" + theme + "</script>", html)
        # data: pages have no local origin; embed the same production asset for rendering.
        intro = "data:image/webp;base64," + base64.b64encode((ROOT / "web/agent-intro.webp").read_bytes()).decode()
        html = re.sub(r'src="/static/agent-intro\.webp(?:\?[^"\s]*)?"', lambda _: 'src="' + intro + '"', html)
        # Prelude mocks storage/network before app bootstrap; tests run after app.
        prelude, checks = harness.split("// BROWSER_CHECKS\n", 1)
        html = html.replace("<head>", "<head><script>" + prelude + "</script>", 1)
        html = html.replace("</body>", "<script>" + checks + "</script></body>")
        sizes = [(1366, 768), (1920, 1080), (1024, 900), (768, 1024), (390, 844)] if dashboard else [(1280, 1000), (390, 844)]
        for width, height in sizes:
            await command("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
            await command("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}]})
            # Avoid Chromium's data-URL size limit when the real image is embedded.
            await command("Page.navigate", {"url": "about:blank"})
            tree = await command("Page.getFrameTree")
            await command("Page.setDocumentContent", {"frameId": tree["frameTree"]["frame"]["id"], "html": html})
            deadline = time.monotonic() + 30
            report = None
            while time.monotonic() < deadline:
                result = await command("Runtime.evaluate", {"expression": "window.__uiResult || null", "returnByValue": True})
                report = result.get("result", {}).get("value")
                if report:
                    break
                await asyncio.sleep(0.05)
            if report is None:
                error = await command("Runtime.evaluate", {"expression": "window.__uiError || document.body.innerText.slice(-1000)", "returnByValue": True})
                raise AssertionError(str(error))
            screenshot = await command("Page.captureScreenshot", {"format": "png"})
            Path(f"/tmp/edge-vlm-{artifact}-ui-{width}.png").write_bytes(base64.b64decode(screenshot["data"]))
            target = "monitor-panel" if monitor else "agent-card"
            await command("Runtime.evaluate", {"expression": f"document.getElementById('{target}').scrollIntoView({{block:'start'}}); window.scrollBy(0, -document.getElementById('topbar').offsetHeight - document.getElementById('alarm-banner').offsetHeight - 8)"})
            focused = await command("Page.captureScreenshot", {"format": "png"})
            Path(f"/tmp/edge-vlm-{artifact}-ui-focused-{width}.png").write_bytes(base64.b64decode(focused["data"]))
            print(json.dumps({"width": width, **report}, ensure_ascii=False), flush=True)
            if report["failures"]:
                raise AssertionError(report["failures"])
            if dashboard:
                await command("Runtime.evaluate", {"expression": "resetAgent(); window.scrollTo(0,0)"})
                intro_image = await command("Page.captureScreenshot", {"format": "png"})
                Path(f"/tmp/edge-vlm-{artifact}-intro-{width}.png").write_bytes(base64.b64decode(intro_image["data"]))
                for severity in ("warning", "critical"):
                    await command("Runtime.evaluate", {"expression":
                        "clearAlerts(); addAlert({device_id:'phone001',message_id:'preview',received_at:new Date().toISOString(),"
                        "payload:{event_code:'PERSON_DETECTED',severity:" + json.dumps(severity) + ","
                        "text:'합성 검증: 통로에서 움직임이 관찰되었습니다. 현장 확인이 필요합니다.'}},false);"
                        "document.getElementById('alert-panel').scrollIntoView({block:'start'}); window.scrollBy(0,-document.getElementById('topbar').offsetHeight-12)"})
                    state_image = await command("Page.captureScreenshot", {"format": "png"})
                    Path(f"/tmp/edge-vlm-{artifact}-{severity}-{width}.png").write_bytes(base64.b64decode(state_image["data"]))


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--monitor", action="store_true", help="Run J5 monitoring UI cases")
    parser.add_argument("--dashboard", action="store_true", help="Run text dashboard layout and interaction cases")
    parser.add_argument("--dark", action="store_true", help="Emulate a dark system theme")
    parser.add_argument("--photos", action="store_true", help="Run E-23 photo dialog behavior cases")
    parser.add_argument("--timezone", default=None, help="Emulate an IANA browser timezone")
    arguments = parser.parse_args()
    cached = sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/chrome-linux/headless_shell"))
    cached += sorted((Path.home() / ".cache/ms-playwright").glob("chromium_headless_shell-*/chrome-headless-shell-linux64/headless_shell"))
    executable = str(cached[-1]) if cached else (shutil.which("chromium") or shutil.which("chromium-browser"))
    if executable is None:
        raise RuntimeError("Chromium is required for the focused browser check")
    with tempfile.TemporaryDirectory(prefix="edge-vlm-ui-") as directory:
        log_path = Path(directory) / "chromium.log"
        with log_path.open("w+") as log:
            process = subprocess.Popen([executable, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
                "--user-data-dir=" + directory + "/profile", "--no-proxy-server", "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=0", "--remote-allow-origins=*", "about:blank"], stdout=log, stderr=log)
            try:
                with httpx.Client(trust_env=False, timeout=1) as client:
                    deadline = time.monotonic() + 15
                    pages = []
                    while time.monotonic() < deadline:
                        try:
                            import re
                            match = re.search(r"DevTools listening on (ws://\S+)", log_path.read_text())
                            if match:
                                origin = "http://" + urlsplit(match.group(1)).netloc
                                pages = client.get(origin + "/json/list").json()
                                if pages:
                                    break
                        except httpx.HTTPError:
                            pass
                        if process.poll() is not None:
                            raise RuntimeError(log_path.read_text()[-2000:])
                        time.sleep(0.1)
                if not pages:
                    raise RuntimeError("Chromium debug endpoint did not start: " + log_path.read_text()[-2000:])
                asyncio.run(run_checks(next(page["webSocketDebuggerUrl"] for page in pages if page["type"] == "page"), arguments.monitor, arguments.dashboard, arguments.dark, arguments.photos, arguments.timezone))
            finally:
                try:
                    process.terminate()
                except (PermissionError, ProcessLookupError):
                    pass  # Do not suppress a test failure if a Snap launcher re-execs.
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                        process.wait(timeout=5)
                    except PermissionError:
                        pass


if __name__ == "__main__":
    main()
