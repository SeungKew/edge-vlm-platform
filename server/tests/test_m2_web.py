"""M2 gates: single-process UI serving + UI-driven API flow (M1 contract unchanged)."""
from __future__ import annotations

import json
import os
import time

from .conftest import DEVICE_ID, do_hello, env

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "web")


def test_M2_index_served(setup):
    c = setup["client"]
    r = c.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    for el in ("login-form", "device-select", "device-status", "query-form",
               "prompt", "ask-btn", "query-status", "query-answer",
               "report-rows", "report-empty"):
        assert f'id="{el}"' in r.text, el


def test_M2_static_assets(setup):
    c = setup["client"]
    js = c.get("/static/app.js").text
    assert "pollQuery" in js
    # Markdown-lite renderer pins (readability of VLM Markdown answers)
    assert "function mdLite" in js and "escHTML" in js
    assert "function escHTML(s)" in js  # escape first -> XSS-safe
    css = c.get("/static/styles.css").text
    assert ".mlist" in css and "-webkit-line-clamp" in css


def test_M2_detail_modal_structure(setup):
    c = setup["client"]
    html = c.get("/").text
    assert 'id="detail-body"' in html          # rendered text goes here
    js = c.get("/static/app.js").text
    assert 'createElement("details")' in js    # raw JSON collapsed in <details>
    assert 'pre.id = "detail-payload"' in js   # raw JSON inside <details>


def test_M2_login_page_leaks_no_data(setup):
    c = setup["client"]
    body = c.get("/").text
    assert "phone001" not in body and "token" not in body.lower()
    assert c.get("/api/v1/devices").status_code == 401  # M2 gate: no anon access


def test_M2_ui_query_flow_e2e(setup, ws_url):
    """Same HTTP sequence app.js performs: login->devices->POST 202->1s poll->done."""
    from .conftest import DEVICE_TOKEN
    c, h = setup["client"], setup["headers"]
    from fastapi.testclient import TestClient as TC  # noqa
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        do_hello(ws)
        devs = c.get("/api/v1/devices", headers=h).json()["devices"]
        assert any(d["device_id"] == DEVICE_ID and d["connection_state"] == "online" for d in devs)
        rid = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                     json={"prompt": "지금 사람이 몇 명?", "timeout_sec": 10}).json()["request_id"]
        q = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=rid,
                                    payload={"ack_message_id": q["message_id"], "status": "accepted"})))
        from .conftest import now_iso
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={
            "status": "success", "answer": "작업자 2명",
            "capture_timestamp": now_iso(), "inference_ms": 50})))
        deadline = time.time() + 6
        got = {}
        while time.time() < deadline:  # 1s browser poll, emulated faster
            got = c.get(f"/api/v1/queries/{rid}", headers=h).json()
            if got["status"] in ("completed", "failed", "timed_out"):
                break
            time.sleep(0.2)
        assert got["status"] == "completed" and got["answer"] == "작업자 2명"
        reps = c.get("/api/v1/reports", headers=h, params={"device_id": DEVICE_ID}).json()
        assert isinstance(reps["reports"], list)


def test_M2_offline_error_surfaced(setup):
    c, h = setup["client"], setup["headers"]
    r = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": "Q?"})
    assert r.status_code == 409 and r.json()["error_code"] == "DEVICE_OFFLINE"
    src = open(os.path.join(WEB_DIR, "app.js"), encoding="utf-8").read()
    assert "DEVICE_OFFLINE" in src and "장치가 오프라인" in src  # WEB-003 error mapping


def test_M2_js_contract_pins():
    src = open(os.path.join(WEB_DIR, "app.js"), encoding="utf-8").read()
    assert "setInterval(step, 1000)" in src  # 1s poll per protocol
    assert "if (activeRequest) return" in src  # no duplicate submit
    assert "edge_active_query" in src  # reload-resume via request_id
