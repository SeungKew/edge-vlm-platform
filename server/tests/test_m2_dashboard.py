"""v0.2 control-room tests: E-03 status snapshot + dashboard UI pins."""
from __future__ import annotations

import json
import os

from .conftest import DEVICE_ID, DEVICE_TOKEN, do_hello, env

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "web")


def status_payload(battery=85) -> dict:
    return {"battery_percent": battery, "charging": True,
            "camera_state": "ready", "vlm_state": "idle"}


# E-03: status stored as latest snapshot and returned by GET /api/v1/devices
def test_status_snapshot_stored(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        assert do_hello(ws)["type"] == "hello_ack"
        ws.send_text(json.dumps(env(type_="status", payload=status_payload()), ensure_ascii=False))
        # no ACK expected for status; verify REST shows it
        devs = c.get("/api/v1/devices", headers=h).json()["devices"]
        st = [d for d in devs if d["device_id"] == DEVICE_ID][0]["status"]
        assert st is not None
        assert st["battery_percent"] == 85 and st["camera_state"] == "ready" and st["vlm_state"] == "idle"
        assert st["received_at"]
        # latest-wins: single row replaced
        ws.send_text(json.dumps(env(type_="status", payload=status_payload(battery=64)), ensure_ascii=False))
        devs = c.get("/api/v1/devices", headers=h).json()["devices"]
        st2 = [d for d in devs if d["device_id"] == DEVICE_ID][0]["status"]
        assert st2["battery_percent"] == 64


def test_invalid_status_not_stored(setup, ws_url):
    c, h = setup["client"], setup["headers"]
    db = setup["main"].db
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        do_hello(ws)
        bad = status_payload()
        bad["battery_percent"] = 300  # out of range
        ws.send_text(json.dumps(env(type_="status", payload=bad), ensure_ascii=False))
        err = json.loads(ws.receive_text())  # validation error emitted
        assert err["type"] == "error" and err["payload"]["error_code"] == "INVALID_PAYLOAD"
        devs = c.get("/api/v1/devices", headers=h).json()["devices"]
        assert [d for d in devs if d["device_id"] == DEVICE_ID][0]["status"] is None


def test_devices_backward_fields(setup, ws_url):
    """Legacy consumers: same fields as before + additive status=None when never sent."""
    c, h = setup["client"], setup["headers"]
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        do_hello(ws)
        devs = c.get("/api/v1/devices", headers=h).json()["devices"]
        d = [x for x in devs if x["device_id"] == DEVICE_ID][0]
        for f in ("device_id", "name", "connection_state", "last_seen_at", "app_version", "status"):
            assert f in d
        assert d["status"] is None and d["connection_state"] == "online"


def test_snapshot_survives_restart(setup, ws_url):
    """E-03: reconnect/BZ (P-15) resets connection, not the snapshot."""
    c, h = setup["client"], setup["headers"]
    db = setup["main"].db
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        do_hello(ws)
        ws.send_text(json.dumps(env(type_="status", payload=status_payload()), ensure_ascii=False))
    db.reset_for_startup()
    devs = c.get("/api/v1/devices", headers=h).json()["devices"]
    d = [x for x in devs if x["device_id"] == DEVICE_ID][0]
    assert d["connection_state"] == "offline" and d["status"] is not None  # snapshot persists


# dashboard UI source pins
def test_ui_dashboard_elements(setup):
    c = setup["client"]
    html = c.get("/").text
    for el in ("device-grid", "online-count", "alarm-btn", "alarm-banner", "alarm-text",
               "alarm-dismiss", "sound-toggle", "fullscreen-btn", "poll-info", "live-clock",
               "device-status", "query-form", "prompt", "ask-btn", "query-status",
               "query-answer", "report-rows", "report-empty", "more-btn", "timeline-delete-btn", "delete-btn",
               "delete-dialog", "detail-dialog", "detail-body", "delete-confirm-input",
               "delete-confirm-btn", "login-form"):
        assert f'id="{el}"' in html, el
    assert "token" not in html.lower()  # no secrets in markup


def test_ui_dashboard_js_contract():
    js = open(os.path.join(WEB_DIR, "app.js"), encoding="utf-8").read()
    assert "}, 5000)" in js  # 5s dashboard poll
    assert "setInterval(step, 1000)" in js  # 1s query poll (protocol unchanged)
    assert "document.hidden" in js  # background-tab relief
    assert "visibilitychange" in js  # immediate refresh on return
    assert "before_id=" in js  # older history preserved
    assert "AudioContext" in js and "soundOn" in js  # alarm sound
    assert 'e.target.value !== "삭제"' in js  # wipe confirmation kept
    assert "raiseAlarm" in js and 'severity === "critical"' in js  # critical banner trigger
    # v0.2.1: absolute time + persistent alert panel
    assert "function fmtDT" in js  # MM-DD HH:mm:ss absolute clock
    assert 'localStorage.getItem("edge_alerts")' in js  # alert persistence store
    assert 'loadKeySet("edge_alert_dismissed")' in js  # dismissed rows stay dismissed
    assert 'loadKeySet("edge_alarm_banner_dismissed")' in js  # banner acknowledgement survives refresh
    assert "dismissedAlerts.has(key)" in js and "dismissedBanners.has(key)" in js
    assert 'rep.payload.severity === "warning"' in js  # warnings enter the panel
    assert "isNew" in js and "firstLoad" in js  # restored alerts must not beep
    assert "function dismissAlert" in js and '"alert-clear"' in js  # per-row + clear all
    assert "function updateClock" in js and ".slice(0, -3)" in js  # topbar clock (minute precision)


def test_M2_query_layout_pins(setup):
    """v0.2.2: side-by-side query/answer, fixed-height scrollable answer box, no '완료' text."""
    c = setup["client"]
    html = c.get("/").text
    css = c.get("/static/styles.css").text
    js = c.get("/static/app.js").text
    assert f'class="query-row"' in html and 'id="query-input-pane"' in html
    assert 'id="query-answer"' in html
    assert ".query-row" in css and "grid-template-columns" in css  # side-by-side grid
    assert "grid-row: 1 / span 2" in css  # answer box raised to h2 level (no dead gap above)
    assert "height: 180px" in css and "overflow-y: auto" in css  # fixed box, inner scroll
    assert ".query-wide" in css or 'class="query-wide"' in html  # full-width row (timeline width)
    assert "scrollTop = 0" in js  # new answer starts at top
    # '완료' wording removed; failure statuses keep their own messages
    completed_line = [l for l in js.splitlines() if 'q.status === "completed"' in l]
    assert completed_line, "completion branch"
    assert '"완료"' not in js


def test_ui_dashboard_alert_elements(setup):
    c = setup["client"]
    html = c.get("/").text
    for el in ("alert-panel", "alert-list", "alert-empty", "alert-clear"):
        assert f'id="{el}"' in html, el
