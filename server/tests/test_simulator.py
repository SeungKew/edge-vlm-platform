"""Simulator unit tests (no network): queue durability, backoff, expiry, envelope."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.abspath(ROOT))

from simulator.virtual_device import (  # noqa: E402
    PendingQueue,
    VirtualDevice,
    backoff,
    envelope,
)


def test_envelope_shape():
    m = envelope("phone001", "report", {"a": 1})
    assert m["protocol_version"] == "1.0"
    assert m["request_id"] is None and isinstance(m["payload"], dict)


def test_backoff_capped():
    for a in range(10):
        assert backoff(a) <= 30.0
    assert backoff(0) <= 1.0


def test_pending_queue_roundtrip(tmp_path):
    p = str(tmp_path / "q.jsonl")
    q = PendingQueue(p)
    m = envelope("phone001", "report", {"text": "hi"})
    q.add(m)
    q2 = PendingQueue(p)  # reload from disk
    assert len(q2.items) == 1 and q2.items[0]["message_id"] == m["message_id"]
    q2.drop(m["message_id"])
    assert PendingQueue(p).items == []


def test_query_expiry_check():
    d = VirtualDevice("ws://x/ws/v1/devices/a", "a", "t")
    from datetime import datetime, timedelta, timezone
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    assert d._expired({"payload": {"expires_at": past}}) is True
    future = (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat()
    assert d._expired({"payload": {"expires_at": future}}) is False
