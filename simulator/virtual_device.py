"""Python virtual Android device (M1). Replays hello/report/event/status/query flows.

Query behavior modes (P-06~P-10, P-14):
  normal      ack <=5s then success result
  camera-fail ack then error CAMERA_UNAVAILABLE (P-08)
  vlm-fail    ack then error VLM_FAILURE
  busy        first query processed slowly; overlapping queries get DEVICE_BUSY (P-14)
  always-busy every query gets DEVICE_BUSY immediately (after ack)
  slow        ack then result after <delay>s (use with short timeout_sec for P-10)
  no-ack      receive query but never ack (stays pending -> timed_out)
  no-result   ack but never send result (-> timed_out)
  no-hello    connect but never send hello (tests server 5s hello timeout)

Persistence: unacked report/event kept in a local queue file (JSONL) and
resent with the SAME message_id after reconnect (SS7.2, P-11).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import uuid
from datetime import datetime, timezone

import websockets

PROTOCOL_VERSION = "1.0"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def envelope(device_id: str, type_: str, payload: dict, request_id: str | None = None,
             message_id: str | None = None) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": type_,
        "message_id": message_id or str(uuid.uuid4()),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": request_id,
        "payload": payload,
    }


def backoff(attempt: int, cap: float = 30.0) -> float:
    base = min(cap, 2.0 ** attempt)
    return base / 2 + random.uniform(0, base / 2)


class PendingQueue:
    """Durable unacked report/event queue (JSONL file). P-11."""

    def __init__(self, path: str):
        self.path = path
        self.items: list[dict] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self.items.append(json.loads(line))

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for m in self.items:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def add(self, msg: dict) -> None:
        self.items.append(msg)
        self._save()

    def drop(self, message_id: str) -> None:
        self.items = [m for m in self.items if m["message_id"] != message_id]
        self._save()


class VirtualDevice:
    def __init__(self, url: str, device_id: str, token: str, mode: str = "normal",
                 delay: float = 0.5, queue_path: str = "pending.jsonl",
                 report_text: str = "작업자 2명이 관찰되며 특이사항은 없습니다.",
                 auto_status: bool = False):
        self.url = url
        self.device_id = device_id
        self.token = token
        self.mode = mode
        self.delay = delay
        self.queue = PendingQueue(queue_path)
        self.report_text = report_text
        self.auto_status = auto_status
        self.heartbeat_interval_sec = 30
        self._busy = False
        self.received_queries: list[dict] = []

    async def run(self, n_reports: int = 1, send_event: bool = False) -> None:
        attempt = 0
        while True:
            try:
                await self._session(n_reports, send_event)
                return
            except (ConnectionRefusedError, OSError, websockets.ConnectionClosed):
                d = backoff(attempt)
                print(f"[sim] reconnect in {d:.1f}s (attempt {attempt})")
                await asyncio.sleep(d)
                attempt += 1

    async def _session(self, n_reports: int, send_event: bool) -> None:
        import inspect
        params = inspect.signature(websockets.connect).parameters
        hdrs = {"Authorization": f"Bearer {self.token}"}
        kw = {"additional_headers": hdrs} if "additional_headers" in params else {"extra_headers": [("Authorization", f"Bearer {self.token}")]}
        async with websockets.connect(self.url, **kw) as ws:
            print(f"[sim] connected {self.device_id}")
            if self.mode != "no-hello":
                await ws.send(json.dumps(envelope(self.device_id, "hello", {
                    "app_version": "0.1.0-sim",
                    "capabilities": ["report", "event", "query"],
                    "vlm_model": "mock",
                }), ensure_ascii=False))
                raw = await asyncio.wait_for(ws.recv(), timeout=10)
                print(f"[sim] hello_ack: {raw[:160]}")
                hello_ack = json.loads(raw)
                payload = hello_ack.get("payload", {})
                interval = payload.get("heartbeat_interval_sec", 30)
                self.heartbeat_interval_sec = (
                    interval if isinstance(interval, int) and not isinstance(interval, bool) and interval > 0 else 30
                )
            # resend unacked with SAME message_id (P-11)
            for m in list(self.queue.items):
                await ws.send(json.dumps(m, ensure_ascii=False))
            if self.auto_status:
                asyncio.create_task(self._status_loop(ws))
            listener = asyncio.create_task(self._listen(ws))
            for _ in range(n_reports):
                mid = str(uuid.uuid4())
                msg = envelope(self.device_id, "report", {
                    "text": self.report_text,
                    "analysis_kind": "periodic",
                    "capture_timestamp": now_iso(),
                    "inference_ms": 12,
                }, message_id=mid)
                self.queue.add(msg)
                await ws.send(json.dumps(msg, ensure_ascii=False))
            if send_event:
                mid = str(uuid.uuid4())
                msg = envelope(self.device_id, "event", {
                    "event_code": "smoke_suspected",
                    "severity": "warning",
                    "text": "우측 설비 부근에서 연기로 의심되는 현상이 관찰됩니다.",
                    "capture_timestamp": now_iso(),
                }, message_id=mid)
                self.queue.add(msg)
                await ws.send(json.dumps(msg, ensure_ascii=False))
            await listener

    async def _status_loop(self, ws) -> None:
        while True:
            await asyncio.sleep(self.heartbeat_interval_sec)
            try:
                await ws.send(json.dumps(envelope(self.device_id, "status", {
                    "battery_percent": 85, "charging": True,
                    "camera_state": "ready", "vlm_state": "idle",
                }), ensure_ascii=False))
            except websockets.ConnectionClosed:
                return

    def _expired(self, q: dict) -> bool:
        try:
            exp = datetime.fromisoformat(q["payload"]["expires_at"].replace("Z", "+00:00"))
            return datetime.now(timezone.utc) > exp
        except (KeyError, ValueError):
            return False

    async def _listen(self, ws) -> None:
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            t = msg.get("type")
            if t == "ack":
                self.queue.drop(msg["payload"].get("ack_message_id", ""))
                print(f"[sim] ack {msg['payload'].get('status')}")
            elif t == "query":
                await self._handle_query(ws, msg)
            elif t == "error":
                print(f"[sim] error {msg['payload']}")

    async def _handle_query(self, ws, q: dict) -> None:
        self.received_queries.append(q)
        rid = q["request_id"]
        if self.mode == "no-ack":
            return
        # ack within 5s (acceptance only)
        await ws.send(json.dumps(envelope(self.device_id, "ack", {
            "ack_message_id": q["message_id"], "status": "accepted",
        }, request_id=rid), ensure_ascii=False))
        if self.mode == "no-result":
            return
        if self._expired(q):
            await ws.send(json.dumps(envelope(self.device_id, "query_result", {
                "status": "error", "error_code": "QUERY_EXPIRED",
                "error_message": "질의 유효기간이 경과했습니다.",
            }, request_id=rid), ensure_ascii=False))
            return
        if self.mode == "always-busy" or (self.mode == "busy" and self._busy):
            await ws.send(json.dumps(envelope(self.device_id, "query_result", {
                "status": "error", "error_code": "DEVICE_BUSY",
                "error_message": "추론 작업이 진행 중입니다.",
            }, request_id=rid), ensure_ascii=False))
            return
        self._busy = True
        try:
            if self.mode == "busy":
                await asyncio.sleep(self.delay + 2.0)  # hold the worker so overlap happens
            elif self.mode == "slow":
                await asyncio.sleep(self.delay)
            else:
                await asyncio.sleep(min(self.delay, 1.0))
            if self._expired(q):
                payload = {"status": "error", "error_code": "QUERY_EXPIRED",
                           "error_message": "처리 중 유효기간이 경과했습니다."}
            elif self.mode == "camera-fail":
                payload = {"status": "error", "error_code": "CAMERA_UNAVAILABLE",
                           "error_message": "카메라 프레임을 취득할 수 없습니다."}
            elif self.mode == "vlm-fail":
                payload = {"status": "error", "error_code": "VLM_FAILURE",
                           "error_message": "모델 추론에 실패했습니다."}
            else:
                payload = {"status": "success",
                           "answer": f"모의 답변: {q['payload'].get('prompt', '')[:80]}",
                           "capture_timestamp": now_iso(), "inference_ms": 120}
            await ws.send(json.dumps(envelope(self.device_id, "query_result", payload,
                                              request_id=rid), ensure_ascii=False))
        finally:
            self._busy = False


def main() -> None:
    ap = argparse.ArgumentParser(description="Edge VLM virtual device (M1)")
    ap.add_argument("--server", default="ws://127.0.0.1:8000")
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--mode", default="normal",
                    choices=["normal", "camera-fail", "vlm-fail", "busy", "always-busy",
                             "slow", "no-ack", "no-result", "no-hello"])
    ap.add_argument("--delay", type=float, default=0.5)
    ap.add_argument("--reports", type=int, default=1)
    ap.add_argument("--event", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--queue", default="pending.jsonl")
    args = ap.parse_args()
    dev = VirtualDevice(f"{args.server}/ws/v1/devices/{args.device_id}",
                        args.device_id, args.token, args.mode, args.delay, args.queue,
                        auto_status=args.status)
    asyncio.run(dev.run(n_reports=args.reports, send_event=args.event))


if __name__ == "__main__":
    main()
