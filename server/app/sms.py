"""E-20 sms_v1: durable command ledger, commit ACKs and no automatic re-dispatch."""
from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from collections.abc import Callable

from . import config, protocol
from .agent_tools import ToolError
from .connections import ConnectionManager
from .db import Database, _lock, utcnow_iso

FINAL = {"sent", "failed", "expired"}
SMS_TAG = "[AI 현장눈 알림]"


def normalize_number(value: str) -> str:
    """Explicit Korean mobile input or already normalized international number."""
    if not isinstance(value, str):
        raise ToolError("INVALID_ARGUMENT", "수신번호 형식을 확인하세요.")
    if re.fullmatch(r"010-?\d{4}-?\d{4}", value, flags=re.ASCII):
        value = "+82" + value.replace("-", "")[1:]
    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", value):
        raise ToolError("INVALID_ARGUMENT", "국내 010 휴대전화 또는 +국가코드 번호가 필요합니다.")
    return value


def receipt(row: dict) -> dict:
    """Never return the private message body or full recipient as tool evidence."""
    return {key: row[key] for key in
            ("request_id", "device_id", "status", "created_at", "processed_at", "error_code")}


class SmsService:
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self._dispatch_lock = asyncio.Lock()

    def get_status(self, store: Database, request_id: str, *, owner: str) -> dict:
        self.sweep(store)
        with _lock:
            row = store.conn.execute("SELECT * FROM sms_requests WHERE request_id=? AND owner_id=?",
                                     (request_id, owner)).fetchone()
        if row is None:
            raise ToolError("SMS_NOT_FOUND", "해당 관리자의 SMS 요청을 찾을 수 없습니다.")
        return receipt(dict(row))

    def sweep(self, store: Database) -> None:
        now = datetime.now(timezone.utc)
        with _lock, store.conn:
            store.conn.execute(
                "UPDATE sms_requests SET status='unknown',error_code='SMS_STATUS_UNKNOWN'"
                " WHERE (status='pending' AND created_at<=?) OR (status='accepted' AND created_at<=?)",
                ((now - timedelta(seconds=5)).isoformat(), (now - timedelta(seconds=120)).isoformat()),
            )

    def disconnect(self, store: Database, device_id: str) -> None:
        with _lock, store.conn:
            store.conn.execute("UPDATE sms_requests SET status='unknown',error_code='SMS_STATUS_UNKNOWN'"
                               " WHERE device_id=? AND status IN ('pending','accepted')", (device_id,))

    async def submit(self, store: Database, device_id: str, to: str, text: str, *, owner: str, key: str,
                     allow_duplicate: bool = False, request_id: str | None = None,
                     deadline: datetime | None = None, before_insert: Callable[[], None] | None = None) -> dict:
        to = normalize_number(to)
        if (not isinstance(device_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", device_id)
                or not isinstance(text, str) or not 1 <= len(text) <= 500 or not text.strip()):
            raise ToolError("INVALID_ARGUMENT", "발송 장치와 본문(1~500자)을 확인하세요.")
        async with self._dispatch_lock:
            self.sweep(store)
            with _lock:
                previous = store.conn.execute("SELECT * FROM sms_requests WHERE owner_id=? AND request_key=?",
                                              (owner, key)).fetchone()
            if previous is not None:
                if (previous["device_id"], previous["recipient"], previous["body"]) != (device_id, to, text):
                    raise ToolError("SMS_CONFLICT", "같은 요청의 발송 장치·번호·본문을 변경할 수 없습니다.")
                return receipt(dict(previous))
            outgoing_text = text if text.startswith(SMS_TAG) else f"{SMS_TAG} {text}"
            if len(outgoing_text) > 500:
                raise ToolError("INVALID_ARGUMENT", "문자 본문은 알림 태그 포함 500자 이내여야 합니다.")
            if store.get_device(device_id) is None:
                raise ToolError("DEVICE_NOT_FOUND", "등록된 발송 장치를 찾을 수 없습니다.")
            ws = await self.manager.get(device_id)
            if ws is None:
                raise ToolError("DEVICE_OFFLINE", "발송 장치가 오프라인입니다.")
            if not await self.manager.supports(device_id, ws, "sms_v1"):
                raise ToolError("SMS_UNSUPPORTED", "이 연결은 SMS 확장을 지원하지 않습니다.")
            now = datetime.now(timezone.utc)
            expires = min(now + timedelta(seconds=60), deadline) if deadline is not None else now + timedelta(seconds=60)
            if expires <= now:
                raise ToolError("SMS_EXPIRED", "SMS 발송 기한이 지났습니다.")
            command = {"protocol_version": "1.0", "type": "sms_send", "message_id": str(uuid.uuid4()),
                       "device_id": device_id, "timestamp": now.isoformat(), "request_id": request_id or str(uuid.uuid4()),
                       "payload": {"to": to, "text": outgoing_text, "expires_at": expires.isoformat()}}
            # Shared DB lock covers policy checks and insertion atomically, including other service instances.
            with _lock, store.conn:
                if before_insert is not None:
                    before_insert()
                previous = store.conn.execute("SELECT * FROM sms_requests WHERE owner_id=? AND request_key=?",
                                              (owner, key)).fetchone()
                if previous is not None:
                    if (previous["device_id"], previous["recipient"], previous["body"]) != (device_id, to, text):
                        raise ToolError("SMS_CONFLICT", "같은 요청의 발송 내용을 변경할 수 없습니다.")
                    return receipt(dict(previous))
                unresolved = store.conn.execute("SELECT 1 FROM sms_requests WHERE device_id=? AND recipient=?"
                                                " AND body=? AND status='unknown'", (device_id, to, text)).fetchone()
                if unresolved and not allow_duplicate:
                    raise ToolError("SMS_UNRESOLVED", "같은 번호·본문의 발송 결과가 미확인입니다. 상태를 조회하거나 중복 가능성을 감수한 재발송임을 명시해 주세요.")
                active = store.conn.execute("SELECT 1 FROM sms_requests WHERE device_id=?"
                                            " AND status IN ('pending','accepted')", (device_id,)).fetchone()
                if active:
                    raise ToolError("SMS_BUSY", "이 장치는 SMS를 처리 중입니다.")
                counts = [store.conn.execute("SELECT COUNT(*) FROM sms_requests WHERE device_id=? AND created_at>=?",
                          (device_id, (now - span).isoformat())).fetchone()[0]
                          for span in (timedelta(hours=1), timedelta(days=1))]
                if counts[0] >= config.SMS_MAX_PER_HOUR or counts[1] >= config.SMS_MAX_PER_DAY:
                    raise ToolError("SMS_RATE_LIMIT", f"장치 SMS 발송 한도(시간당{config.SMS_MAX_PER_HOUR}건/하루{config.SMS_MAX_PER_DAY}건)에 도달했습니다.")
                store.conn.execute("INSERT INTO sms_requests (request_id,owner_id,request_key,device_id,"
                                   "command_message_id,recipient,body,created_at,expires_at,status)"
                                   " VALUES (?,?,?,?,?,?,?,?,?,'pending')",
                                   (command["request_id"], owner, key, device_id, command["message_id"], to,
                                    text, command["timestamp"], command["payload"]["expires_at"]))
        # Once committed, never send this logical command again, including cancellation or restart.
        try:
            async with asyncio.timeout(5):
                if not await self.manager.supports(device_id, ws, "sms_v1"):
                    raise OSError("connection replaced")
                await ws.send_text(json.dumps(command, ensure_ascii=False))
        except asyncio.CancelledError:
            self._unknown(store, command["request_id"])
            raise
        except Exception:
            self._unknown(store, command["request_id"])
        return self.get_status(store, command["request_id"], owner=owner)

    def _unknown(self, store: Database, request_id: str) -> None:
        with _lock, store.conn:
            store.conn.execute("UPDATE sms_requests SET status='unknown',error_code='SMS_STATUS_UNKNOWN'"
                               " WHERE request_id=? AND status IN ('pending','accepted')", (request_id,))

    def record_ack(self, store: Database, device_id: str, request_id: str, command_id: str) -> None:
        self.sweep(store)
        with _lock, store.conn:
            store.conn.execute("UPDATE sms_requests SET status='accepted' WHERE request_id=? AND device_id=?"
                               " AND command_message_id=? AND status='pending'", (request_id, device_id, command_id))

    def record_error(self, store: Database, device_id: str, msg: dict) -> bool:
        """A matching error is not proof that an external SMS was never sent."""
        if not protocol.sms_uuid(msg["payload"].get("related_message_id")):
            return False
        with _lock, store.conn:
            row = store.conn.execute("SELECT request_id FROM sms_requests WHERE request_id=? AND device_id=?"
                                     " AND command_message_id=?", (msg["request_id"], device_id,
                                     msg["payload"].get("related_message_id"))).fetchone()
            if row is None:
                return False
            store.conn.execute("UPDATE sms_requests SET status='unknown',error_code='SMS_STATUS_UNKNOWN'"
                               " WHERE request_id=? AND status IN ('pending','accepted')", (row["request_id"],))
        return True

    def record_result(self, store: Database, device_id: str, msg: dict) -> bool:
        """Returns duplicate; raises on conflict. The caller ACKs only after this commit."""
        payload = msg["payload"]
        if protocol.validate_envelope(msg, device_id) or protocol.validate_payload("sms_result", payload):
            raise ToolError("INVALID_PAYLOAD", "SMS 결과 형식이 올바르지 않습니다.")
        payload = {key: payload[key] for key in ("command_message_id", "status", "processed_at",
                   "error_code", "error_message") if key in payload}
        if payload["status"] == "sent":
            payload.pop("error_code", None)
            payload.pop("error_message", None)
        # Ignore arbitrary extra fields; device error text stays in the private result ledger only.
        canonical = json.dumps({key: payload[key] for key in
                               ("command_message_id", "status", "processed_at", "error_code", "error_message")
                               if key in payload}, ensure_ascii=False, sort_keys=True)
        with _lock, store.conn:
            row = store.conn.execute("SELECT * FROM sms_requests WHERE request_id=? AND device_id=?"
                                     " AND command_message_id=?", (msg["request_id"], device_id,
                                                                   payload["command_message_id"])).fetchone()
            if row is None:
                raise ToolError("INVALID_PAYLOAD", "SMS 결과에 대응하는 요청이 없습니다.")
            old = store.conn.execute("SELECT request_id,payload_json FROM sms_results WHERE device_id=? AND message_id=?",
                                     (device_id, msg["message_id"])).fetchone()
            if old is not None:
                if old["request_id"] != msg["request_id"] or old["payload_json"] != canonical:
                    raise ToolError("INVALID_PAYLOAD", "같은 결과 ID의 내용이 변경되었습니다.")
                return True
            if row["status"] in FINAL and payload["status"] not in (row["status"], "unknown"):
                raise ToolError("INVALID_PAYLOAD", "확정된 SMS 결과와 충돌합니다.")
            store.conn.execute("INSERT INTO sms_results VALUES (?,?,?,?,?)",
                               (device_id, msg["message_id"], msg["request_id"], canonical, utcnow_iso()))
            if row["status"] not in FINAL:
                store.conn.execute("UPDATE sms_requests SET status=?,processed_at=?,error_code=? WHERE request_id=?",
                                   (payload["status"], payload["processed_at"], payload.get("error_code"), msg["request_id"]))
        return False
