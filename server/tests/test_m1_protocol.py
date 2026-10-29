"""P-01~P-15 acceptance tests, 1:1 with protocol SS12.2 (M1 gate)."""
from __future__ import annotations

import json
import time
import uuid

import pytest
from starlette.websockets import WebSocketDisconnect

from .conftest import DEVICE_ID, DEVICE_TOKEN, do_hello, env, good_report


def ws_connect(client, url, token=DEVICE_TOKEN):
    return client.websocket_connect(url, headers={"authorization": f"Bearer {token}"})


# P-01: valid token + hello -> hello_ack, device online
def test_P01_hello_ack_and_online(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with ws_connect(c, ws_url) as ws:
        ack = do_hello(ws)
        assert ack["type"] == "hello_ack"
        assert ack["payload"]["heartbeat_interval_sec"] == setup["main"].config.HEARTBEAT_INTERVAL_SEC
        assert ack["payload"]["max_message_bytes"] == 65536
    r = c.get("/api/v1/devices", headers=h)
    dev = [d for d in r.json()["devices"] if d["device_id"] == DEVICE_ID][0]
    assert dev["connection_state"] in ("online", "offline")  # closed after ctx; check online mid-conn below
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        r = c.get("/api/v1/devices", headers=h)
        dev = [d for d in r.json()["devices"] if d["device_id"] == DEVICE_ID][0]
        assert dev["connection_state"] == "online"


# P-02: bad token -> upgrade refused, device not registered
def test_P02_bad_token_rejected(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with pytest.raises(Exception):
        with ws_connect(c, ws_url, token="wrong-token"):
            pass
    r = c.get("/api/v1/devices", headers=h)
    dev = [d for d in r.json()["devices"] if d["device_id"] == DEVICE_ID][0]
    assert dev["connection_state"] == "offline"


# P-03: report stored + ack after commit
def test_P03_report_ack(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(env(payload=good_report()), ensure_ascii=False))
        ack = json.loads(ws.receive_text())
        assert ack["type"] == "ack" and ack["payload"]["status"] == "accepted"
    r = c.get("/api/v1/reports", headers=h, params={"device_id": DEVICE_ID})
    assert len(r.json()["reports"]) == 1
    assert r.json()["reports"][0]["type"] == "report"


# P-04: same message_id twice -> 1 row, second ack duplicate
def test_P04_duplicate_report(setup, ws_url):
    c = setup["client"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        m = env(payload=good_report())
        ws.send_text(json.dumps(m, ensure_ascii=False))
        a1 = json.loads(ws.receive_text())
        ws.send_text(json.dumps(m, ensure_ascii=False))
        a2 = json.loads(ws.receive_text())
        assert a1["payload"]["status"] == "accepted"
        assert a2["payload"]["status"] == "duplicate"
        assert a2["payload"]["ack_message_id"] == m["message_id"]
    n = setup["main"].db.count_message(DEVICE_ID, m["message_id"])
    assert n == 1


# P-05: event stored + retrievable
def test_P05_event(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    from .conftest import now_iso
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(env(type_="event", payload={
            "event_code": "smoke_suspected", "severity": "warning",
            "text": "연기 의심", "capture_timestamp": now_iso()}), ensure_ascii=False))
        ack = json.loads(ws.receive_text())
        assert ack["payload"]["status"] == "accepted"
    r = c.get("/api/v1/reports", headers=h, params={"device_id": DEVICE_ID})
    kinds = [x["type"] for x in r.json()["reports"]]
    assert "event" in kinds


# P-06: browser query -> query frame reaches device
def test_P06_query_dispatched(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        r = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                   json={"prompt": "현재 사람이 몇 명인가요?", "timeout_sec": 10})
        assert r.status_code == 202
        rid = r.json()["request_id"]
        q = json.loads(ws.receive_text())
        assert q["type"] == "query" and q["request_id"] == rid
        assert q["payload"]["capture_mode"] == "fresh_frame"


# P-07: query_result success -> completed + answer
def test_P07_query_success(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    from .conftest import now_iso
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        rid = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                     json={"prompt": "사람 수?", "timeout_sec": 10}).json()["request_id"]
        q = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=rid,
                                    payload={"ack_message_id": q["message_id"], "status": "accepted"})))
        assert c.get(f"/api/v1/queries/{rid}", headers=h).json()["status"] == "accepted"
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={
            "status": "success", "answer": "작업자 2명",
            "capture_timestamp": now_iso(), "inference_ms": 120})))
        time.sleep(0.3)
        got = c.get(f"/api/v1/queries/{rid}", headers=h).json()
        assert got["status"] == "completed" and got["answer"] == "작업자 2명"


# P-08: camera failure -> failed + CAMERA_UNAVAILABLE
def test_P08_camera_failure(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        rid = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                     json={"prompt": "Q?", "timeout_sec": 10}).json()["request_id"]
        q = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=rid,
                                    payload={"ack_message_id": q["message_id"], "status": "accepted"})))
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={
            "status": "error", "error_code": "CAMERA_UNAVAILABLE",
            "error_message": "카메라 실패"})))
        time.sleep(0.3)
        got = c.get(f"/api/v1/queries/{rid}", headers=h).json()
        assert got["status"] == "failed" and got["error_code"] == "CAMERA_UNAVAILABLE"


# P-09: offline device -> 409 DEVICE_OFFLINE
def test_P09_offline_query_409(setup):
    c, h = setup["client"], setup["headers"]
    r = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": "Q?"})
    assert r.status_code == 409
    assert r.json()["error_code"] == "DEVICE_OFFLINE"


# P-10: no result in time -> timed_out; late result ignored
def test_P10_query_timeout(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    from .conftest import now_iso
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        rid = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                     json={"prompt": "Q?", "timeout_sec": 1}).json()["request_id"]
        q = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=rid,
                                    payload={"ack_message_id": q["message_id"], "status": "accepted"})))
        time.sleep(2.2)
        got = c.get(f"/api/v1/queries/{rid}", headers=h).json()
        assert got["status"] == "timed_out" and got["error_code"] == "QUERY_TIMEOUT"
        ws.send_text(json.dumps(env(type_="query_result", request_id=rid, payload={
            "status": "success", "answer": "늦은 답변",
            "capture_timestamp": now_iso(), "inference_ms": 1})))
        time.sleep(0.3)
        again = c.get(f"/api/v1/queries/{rid}", headers=h).json()
        assert again["status"] == "timed_out" and again["answer"] is None


# P-11: reconnect + resend same message_id -> stored once
def test_P11_reconnect_resend(setup, ws_url):
    c = setup["client"]
    m = env(payload=good_report("재전송 보고"))
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(m, ensure_ascii=False))
        # close without reading ack (unacked from client view)
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(m, ensure_ascii=False))  # same message_id
        ack = json.loads(ws.receive_text())
        assert ack["payload"]["status"] == "duplicate"
    assert setup["main"].db.count_message(DEVICE_ID, m["message_id"]) == 1


# P-12: >64KiB -> 1009 close, server stays up
def test_P12_oversize_rejected(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        big = env(payload=good_report("x" * 70000))
        ws.send_text(json.dumps(big, ensure_ascii=False))
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
        assert exc.value.code == 1009
    assert c.get("/health").json() == {"status": "ok"}


# P-13: second connection evicts first (1008), only new stays
def test_P13_dual_connection(setup, ws_url):
    c = setup["client"]
    with ws_connect(c, ws_url) as ws1:
        do_hello(ws1)
        with ws_connect(c, ws_url) as ws2:
            do_hello(ws2)
            with pytest.raises(WebSocketDisconnect):
                ws1.receive_text()  # evicted with 1008
            ws2.send_text(json.dumps(env(payload=good_report()), ensure_ascii=False))
            ack = json.loads(ws2.receive_text())
            assert ack["payload"]["status"] == "accepted"


# P-14: busy -> second query fails DEVICE_BUSY, first still completes
def test_P14_device_busy(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    from .conftest import now_iso
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        r1 = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": "Q1", "timeout_sec": 10}).json()["request_id"]
        q1 = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=r1,
                                    payload={"ack_message_id": q1["message_id"], "status": "accepted"})))
        r2 = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": "Q2", "timeout_sec": 10}).json()["request_id"]
        q2 = json.loads(ws.receive_text())
        ws.send_text(json.dumps(env(type_="ack", request_id=r2,
                                    payload={"ack_message_id": q2["message_id"], "status": "accepted"})))
        ws.send_text(json.dumps(env(type_="query_result", request_id=r2, payload={
            "status": "error", "error_code": "DEVICE_BUSY", "error_message": "busy"})))
        time.sleep(0.3)
        got2 = c.get(f"/api/v1/queries/{r2}", headers=h).json()
        assert got2["status"] == "failed" and got2["error_code"] == "DEVICE_BUSY"
        ws.send_text(json.dumps(env(type_="query_result", request_id=r1, payload={
            "status": "success", "answer": "첫 질의 답변",
            "capture_timestamp": now_iso(), "inference_ms": 50})))
        time.sleep(0.3)
        got1 = c.get(f"/api/v1/queries/{r1}", headers=h).json()
        assert got1["status"] == "completed"


# P-15: restart resets to offline + fails pending; device can reconnect
def test_P15_restart_resets(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    main = setup["main"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        rid = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h,
                     json={"prompt": "Q?", "timeout_sec": 60}).json()["request_id"]
        json.loads(ws.receive_text())
        main.db.reset_for_startup()  # simulate process restart (lifespan handler)
        got = c.get(f"/api/v1/queries/{rid}", headers=h).json()
        assert got["status"] == "failed"
        dev = [d for d in c.get("/api/v1/devices", headers=h).json()["devices"]
               if d["device_id"] == DEVICE_ID][0]
        assert dev["connection_state"] == "offline"
    with ws_connect(c, ws_url) as ws:  # auto reconnect works
        assert do_hello(ws)["type"] == "hello_ack"


# extras (M1 gate): hello timeout, invalid payload, admin auth
def test_hello_timeout_closes(setup, ws_url):
    c = setup["client"]
    with ws_connect(c, ws_url) as ws:
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()  # server closes 1008 after 5s without hello


def test_invalid_payload_gets_error(setup, ws_url):
    c = setup["client"]
    with ws_connect(c, ws_url) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(env(payload={"text": ""}), ensure_ascii=False))  # bad report
        err = json.loads(ws.receive_text())
        assert err["type"] == "error" and err["payload"]["error_code"] == "INVALID_PAYLOAD"


def test_admin_auth_required(setup):
    c = setup["client"]
    assert c.get("/api/v1/devices").status_code == 401
    assert c.get("/api/v1/devices", headers={"Authorization": "Bearer bad"}).status_code == 403
    bad = c.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"})
    assert bad.status_code == 401


def test_unknown_device_query_404(setup):
    c, h = setup["client"], setup["headers"]
    r = c.post("/api/v1/devices/nonexistent/queries", headers=h, json={"prompt": "Q?"})
    assert r.status_code == 404


def test_reports_limit_validation(setup):
    c, h = setup["client"], setup["headers"]
    assert c.get("/api/v1/reports", headers=h, params={"limit": 0}).status_code == 422
    assert c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": ""}).status_code == 422
