"""E-26 durable, at-most-once SMS actions attached to committed monitor alerts."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .agent_tools import ToolError
from .db import Database, _lock
from .sms import SmsService, normalize_number
from .agent_language import NOTIFY_RECIPIENT, RequestMeaning, instruction_text, recipient_numbers, sms_quotes

log = logging.getLogger("edge-vlm.monitor-sms")

if TYPE_CHECKING:
    from .connections import ConnectionManager


class SmsAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    to: str = Field(strict=True, min_length=3, max_length=32)
    text: str = Field(strict=True, min_length=1, max_length=500)

    @field_validator("to")
    @classmethod
    def number(cls, value: str) -> str:
        try:
            return normalize_number(value)
        except ToolError as exc:
            raise ValueError("유효한 단일 수신번호가 필요합니다.") from exc

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("문자 본문이 필요합니다.")
        return value


def public_action(raw: str | None) -> dict | None:
    if raw is None:
        return None
    action = json.loads(raw)
    return {"device_id": action["device_id"], "recipient_masked": "***" + action["to"][-4:]}


def conditional_sms(prompt: str) -> bool:
    instruction = re.sub(r'''["“][^"”]*["”]|['‘][^'’]*['’]''', "", prompt)
    legacy = (bool(re.search(r"문자|SMS", instruction, re.I))
            and bool(re.search(r"보내|발송|전송|전달", instruction))
            and bool(re.search(r"면|때|발생\s*시|경우", instruction)))
    notify_number = (bool(recipient_numbers(instruction))
        and bool(re.search(NOTIFY_RECIPIENT + r"\s*알려\s*(?:줘|주세요)", instruction, re.I))
        and bool(re.search(r"면|때|발생\s*시|경우", instruction))
        and not re.search(r"하지|말고|알려주지|않|방법|예시|설명|가정|가능|수\s*있", instruction))
    return legacy or bool(notify_number)


def validate_instruction(prompt: str, action: SmsAction | None, device_id: str,
                         devices: list[dict], *, meaning: RequestMeaning | None = None) -> None:
    """Only a current, explicit user instruction grants a future side effect."""
    requested = meaning.sms_mode == 'conditional' if meaning else conditional_sms(prompt)
    if not requested and action is None:
        return
    if not requested or action is None:
        raise ToolError("MONITOR_CLARIFY", "조건부 SMS 설정을 포함해 등록해야 합니다. 발송 장치·단일 번호·문자 내용을 확인해 주세요.")
    negative = (r"보내지|(?:발송|전송)하지|안\s*(?:보내|발송|전송)|(?:문자|SMS)(?:는|를)?\s*(?:말고|하지\s*(?:마|말|않))"
                if meaning else r"보내지|하지\s*(?:마|말|않)|말고|안\s*(?:보내|발송|전송)")
    if re.search(negative, instruction_text(prompt), re.I):
        raise ToolError("MONITOR_CLARIFY", "부정된 SMS 지시로는 자동 발송을 등록할 수 없습니다.")
    bodies = sms_quotes(prompt)
    unquoted = instruction_text(prompt)
    numbers = recipient_numbers(prompt)
    if numbers != {action.to}:
        raise ToolError("MONITOR_CLARIFY", "사용자가 명시한 단일 수신번호를 그대로 사용해야 합니다.")
    # Without an exact quotation the user delegates wording to the existing LLM:
    # paraphrase their instruction, or describe the requested monitor condition.
    # SmsAction still validates nonblank text and length before this guard runs.
    if bodies and (len(bodies) != 1 or bodies[0] != action.text):
        raise ToolError("MONITOR_CLARIFY", "사용자가 인용한 문자 본문을 그대로 사용해야 합니다.")
    # A separate sender must be named explicitly as a sender, never inferred by the model.
    sender = re.search(r"(?:발송|발신)\s*장치(?:는|로|를)?\s*[:=]?\s*([A-Za-z0-9_-]{1,64})", unquoted)
    expected = (meaning.sms_device_id if meaning and meaning.sms_device_id else sender[1] if sender else device_id)
    if action.device_id != expected or expected not in {row["device_id"] for row in devices}:
        raise ToolError("MONITOR_CLARIFY", "SMS 발송 장치는 감시 장치 또는 명시한 발송 장치여야 합니다.")


async def validate_sender(store: Database, manager: ConnectionManager | None, action: SmsAction | None) -> None:
    if action is None:
        return
    if manager is None:
        raise ToolError("TOOL_UNAVAILABLE", "SMS 서비스를 사용할 수 없습니다.")
    if store.get_device(action.device_id) is None:
        raise ToolError("DEVICE_NOT_FOUND", "등록된 SMS 발송 장치가 필요합니다.")
    ws = await manager.get(action.device_id)
    if ws is None:
        raise ToolError("DEVICE_OFFLINE", "SMS 발송 장치가 오프라인입니다.")
    if not await manager.supports(action.device_id, ws, "sms_v1"):
        raise ToolError("SMS_UNSUPPORTED", "발송 장치가 SMS 확장을 승인하지 않았습니다.")


def enqueue(store: Database, row: dict, run_id: str, now: datetime) -> None:
    """Caller owns the alert transaction. No network I/O or independent commit."""
    if row["sms_action_json"] is None:
        return
    deadline = min(now + timedelta(seconds=60), datetime.fromisoformat(row["expires_at"]))
    store.conn.execute(
        "INSERT INTO monitor_sms_actions(alert_id,job_id,owner_id,generation,expires_at,status,updated_at)"
        " SELECT alert_id,job_id,?,?,?,'queued',? FROM monitor_alerts WHERE job_id=?"
        " AND run_id=?"
        " ON CONFLICT(alert_id) DO NOTHING",
        (row["owner_id"], row["evaluation_generation"], deadline.isoformat(), now.isoformat(), row["job_id"], run_id))


class MonitorSms:
    def __init__(self, store: Database, sms: SmsService) -> None:
        self.store, self.sms = store, sms
        self.lock = asyncio.Lock()
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        if self.task is None or self.task.done():
            self.recover()
            self.task = asyncio.create_task(self._run(), name="monitor-sms")

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    async def _run(self) -> None:
        while True:
            try:
                await self.process_batch()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("monitor_sms_batch_failed kind=%s", type(exc).__name__)
            await asyncio.sleep(0.5)

    def recover(self) -> None:
        from .monitor_jobs import utcnow
        with _lock, self.store.conn:
            self.store.conn.execute("UPDATE monitor_sms_actions SET status='unknown',error_code='SMS_STATUS_UNKNOWN',"
                                    "updated_at=? WHERE status='dispatching'", (utcnow().isoformat(),))

    def _eligible(self, entry: dict) -> bool:
        from .monitor_jobs import utcnow
        row = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=?", (entry["job_id"],)).fetchone()
        now = utcnow()
        return (row is not None and row["owner_id"] == entry["owner_id"] and row["status"] == "active"
                and row["deleted_at"] is None and row["evaluation_generation"] == entry["generation"]
                and datetime.fromisoformat(row["starts_at"]) <= now < datetime.fromisoformat(row["expires_at"])
                and now < datetime.fromisoformat(entry["expires_at"]))

    def _guard(self, entry: dict) -> None:
        if not self._eligible(entry):
            raise ToolError("MONITOR_ACTION_EXPIRED", "감시가 중단되었거나 발송 기한이 지났습니다.")

    def _sync(self) -> None:
        """Caller holds the DB lock/transaction; late SMS results remain authoritative."""
        from .monitor_jobs import utcnow
        self.store.conn.execute(
            "UPDATE monitor_sms_actions SET status=(SELECT status FROM sms_requests s WHERE s.request_id=monitor_sms_actions.request_id),"
            "error_code=(SELECT error_code FROM sms_requests s WHERE s.request_id=monitor_sms_actions.request_id),"
            "updated_at=? WHERE request_id IN (SELECT request_id FROM sms_requests) AND"
            " (status IS NOT (SELECT status FROM sms_requests s WHERE s.request_id=monitor_sms_actions.request_id)"
            " OR error_code IS NOT (SELECT error_code FROM sms_requests s WHERE s.request_id=monitor_sms_actions.request_id))",
            (utcnow().isoformat(),))

    async def process_batch(self) -> int:
        from .monitor_jobs import utcnow
        async with self.lock:
            with _lock, self.store.conn:
                self._sync()
                entries = [dict(r) for r in self.store.conn.execute(
                    "SELECT a.*,j.sms_action_json FROM monitor_sms_actions a JOIN monitor_jobs j ON j.job_id=a.job_id"
                    " WHERE a.status='queued' ORDER BY a.rowid LIMIT 16")]
            for entry in entries:
                with _lock, self.store.conn:
                    if not self._eligible(entry):
                        self.store.conn.execute("UPDATE monitor_sms_actions SET status='skipped',error_code='MONITOR_ACTION_EXPIRED',updated_at=?"
                                                " WHERE alert_id=? AND status='queued'", (utcnow().isoformat(), entry["alert_id"]))
                        continue
                    rid = str(uuid4())
                    claimed = self.store.conn.execute(
                        "UPDATE monitor_sms_actions SET status='dispatching',request_id=?,updated_at=?"
                        " WHERE alert_id=? AND status='queued'", (rid, utcnow().isoformat(), entry["alert_id"])).rowcount
                if not claimed:
                    continue
                try:
                    action = SmsAction.model_validate_json(entry["sms_action_json"])
                    await self.sms.submit(self.store, action.device_id, action.to, action.text,
                        owner=entry["owner_id"], key="monitor_" + entry["alert_id"],
                        request_id=rid, deadline=datetime.fromisoformat(entry["expires_at"]),
                        before_insert=lambda: self._guard(entry))
                except ToolError as exc:
                    with _lock, self.store.conn:
                        self.store.conn.execute("UPDATE monitor_sms_actions SET status='skipped',error_code=?,updated_at=? WHERE alert_id=?",
                                                (exc.code, utcnow().isoformat(), entry["alert_id"]))
                except BaseException:
                    with _lock, self.store.conn:
                        self.store.conn.execute("UPDATE monitor_sms_actions SET status='unknown',error_code='SMS_STATUS_UNKNOWN',updated_at=? WHERE alert_id=?",
                                                (utcnow().isoformat(), entry["alert_id"]))
                    raise
            with _lock, self.store.conn:
                self._sync()
            return len(entries)
