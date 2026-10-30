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


async def run_checks(debug_url: str, monitor: bool = False) -> None:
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

        html = (ROOT / "web/index.html").read_text()
        css = (ROOT / "web/styles.css").read_text()
        app = (ROOT / "web/app.js").read_text()
        harness = (ROOT / "server/tests/browser" / ("monitor_ui.js" if monitor else "agent_ui.js")).read_text()
        artifact = "monitor" if monitor else "agent"
        import re

        html = re.sub(r'<link rel="stylesheet"[^>]+>', "<style>" + css + "</style>", html)
        html = re.sub(r'<script src="/static/app.js[^>]*></script>', lambda _: "<script>" + app + "</script>", html)
        # Prelude mocks storage/network before app bootstrap; tests run after app.
        prelude, checks = harness.split("// BROWSER_CHECKS\n", 1)
        html = html.replace("<body>", "<body><script>" + prelude + "</script>", 1)
        html = html.replace("</body>", "<script>" + checks + "</script></body>")
        url = "data:text/html;base64," + base64.b64encode(html.encode()).decode()
        for width, height in [(1280, 1000), (390, 844)]:
            await command("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False})
            await command("Page.navigate", {"url": url})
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


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--monitor", action="store_true", help="Run J5 monitoring UI cases")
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
                asyncio.run(run_checks(next(page["webSocketDebuggerUrl"] for page in pages if page["type"] == "page"), arguments.monitor))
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
