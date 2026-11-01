"""M2 admin history extension tests: E-01 cursor paging, E-02 history wipe."""
from __future__ import annotations

from .conftest import DEVICE_ID, DEVICE_TOKEN, do_hello, env, good_report


def seed(db, n: int, type_: str = "report") -> dict[int, str]:
    ids = {}
    for i in range(n):
        payload = good_report(f"report {i}") if type_ == "report" else {
            "event_code": "smoke_suspected", "severity": "warning",
            "text": f"event {i}", "capture_timestamp": env()["timestamp"],
        }
        m = env(type_=type_, payload=payload)
        assert db.insert_message(DEVICE_ID, m["message_id"], type_, payload, m["timestamp"])
        ids[i] = m["message_id"]
    return ids


# E-01: keyset paging 120 rows -> 50+50+20, no dup/missing, newest first
def test_cursor_pagination(setup):
    c, h, db = setup["client"], setup["headers"], setup["main"].db
    seed(db, 120)
    r1 = c.get("/api/v1/reports", headers=h, params={"device_id": DEVICE_ID, "limit": 50}).json()["reports"]
    assert len(r1) == 50 and r1[0]["id"] > r1[1]["id"]
    r2 = c.get("/api/v1/reports", headers=h,
               params={"device_id": DEVICE_ID, "limit": 50, "before_id": r1[-1]["id"]}).json()["reports"]
    r3 = c.get("/api/v1/reports", headers=h,
               params={"device_id": DEVICE_ID, "limit": 50, "before_id": r2[-1]["id"]}).json()["reports"]
    ids = [x["id"] for x in r1 + r2 + r3]
    assert len(ids) == len(set(ids)) == 120 and ids == sorted(ids, reverse=True)
    # cursor lower than all -> empty page
    r4 = c.get("/api/v1/reports", headers=h,
               params={"device_id": DEVICE_ID, "limit": 50, "before_id": 1}).json()["reports"]
    assert r4 == []


def test_before_id_validation(setup):
    c, h = setup["client"], setup["headers"]
    for bad in ("abc", "0", "-5"):
        r = c.get("/api/v1/reports", headers=h,
                  params={"device_id": DEVICE_ID, "limit": 50, "before_id": bad})
        assert r.status_code == 422 and r.json()["error_code"] == "INVALID_PAYLOAD"
    r = c.get("/api/v1/reports", headers=h,
              params={"device_id": DEVICE_ID, "limit": 50, "before_id": "999999"})
    assert r.status_code == 200  # cursor below all existing rows -> empty list


def test_reports_without_before_id_unchanged(setup):
    """Backward contract: existing GET without cursor behaves as before."""
    c, h, db = setup["client"], setup["headers"], setup["main"].db
    seed(db, 3)
    r = c.get("/api/v1/reports", headers=h, params={"device_id": DEVICE_ID, "limit": 50})
    assert r.status_code == 200 and len(r.json()["reports"]) == 3


# E-02: wipe requires admin, clears messages+queries, keeps devices/tokens
def test_wipe_requires_admin(setup):
    c = setup["client"]
    assert c.delete("/api/v1/messages").status_code == 401  # no auth header
    r = c.delete("/api/v1/messages", headers={"Authorization": "Bearer wrong-token"})
    assert r.status_code == 403


def test_wipe_deletes_history_keeps_devices(setup):
    c, h = setup["client"], setup["headers"]
    db = setup["main"].db
    seed(db, 5)
    seed(db, 2, type_="event")
    m = env(type_="event", payload={"event_code": "person_present", "severity": "info",
                                    "text": "x", "capture_timestamp": env()["timestamp"]})
    assert db.insert_message(DEVICE_ID, m["message_id"], "event", m["payload"], m["timestamp"])
    rid = "rid-wipe-test"  # offline device -> POST returns 409, so seed a query row directly
    r409 = c.post(f"/api/v1/devices/{DEVICE_ID}/queries", headers=h, json={"prompt": "Q?"})
    assert r409.status_code == 409
    db.create_query(rid, DEVICE_ID, "Q?", "2026-10-19T00:00:00+00:00")

    r = c.delete("/api/v1/messages", headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["deleted_messages"] == 8 and body["deleted_queries"] == 1
    assert db.list_reports(None, 200) == []
    assert db.get_query("rid-wipe-test") is None
    dev = db.get_device(DEVICE_ID)
    assert dev is not None and dev["token_hash"]  # devices/tokens preserved


def test_device_reconnects_after_wipe(setup, ws_url):
    """Fresh UUID after wipe, same token still valid (no re-provisioning)."""
    c, h = setup["client"], setup["headers"]
    db = setup["main"].db
    seed(db, 2)
    assert c.delete("/api/v1/messages", headers=h).status_code == 200
    with c.websocket_connect(ws_url, headers={"authorization": f"Bearer {DEVICE_TOKEN}"}) as ws:
        assert do_hello(ws)["type"] == "hello_ack"


def test_wipe_survives_restart(setup):
    c, h = setup["client"], setup["headers"]
    db = setup["main"].db
    seed(db, 3)
    assert c.delete("/api/v1/messages", headers=h).status_code == 200
    db.reset_for_startup()  # simulate restart handler (P-15 path)
    assert db.list_reports(None, 200) == []  # wipe persists in DB, not in-memory


def test_wipe_ui_source_pins():
    import os
    web_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "web")
    js = open(os.path.join(web_dir, "app.js"), encoding="utf-8").read()
    html = open(os.path.join(web_dir, "index.html"), encoding="utf-8").read()
    assert 'before_id=' in js and 'function loadOlder' in js
    assert 'e.target.value !== "삭제"' in js  # typed confirmation
    assert 'DELETE", { method: "DELETE"' in js or 'method: "DELETE"' in js
    assert 'function openDeleteDialog' in js  # both delete entry points share one dialog
    for el in ("more-btn", "timeline-delete-btn", "delete-btn", "delete-dialog", "detail-dialog",
               "delete-confirm-input", "delete-confirm-btn"):
        assert f'id="{el}"' in html, el
