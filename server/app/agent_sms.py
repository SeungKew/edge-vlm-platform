"""Trusted-user guards for immediate SMS tools; observation data cannot authorize sending."""
from __future__ import annotations

import re

from pydantic import Field, field_validator

from .device_aliases import has_device_reference
from . import config, protocol
from .agent_monitor import devices_in_prompt
from .agent_tools import ToolError, ToolModel, _authorize
from .db import Database
from .sms import SmsService, normalize_number
from .agent_language import RequestMeaning, instruction_text, recipient_numbers, sms_quotes


class SendSmsArgs(ToolModel):
    # Optional so the model can follow the description: the server resolves the
    # connected SMS phone when the user did not name one.
    device_id: str | None = Field(default=None, strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    to: str = Field(strict=True, min_length=3, max_length=32)
    text: str = Field(strict=True, min_length=1, max_length=500)

    @field_validator("text")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Blank SMS")
        return value


class SmsStatusArgs(ToolModel):
    request_id: str = Field(strict=True)

    @field_validator("request_id")
    @classmethod
    def uuid4(cls, value: str) -> str:
        if not protocol.sms_uuid(value):
            raise ValueError("Expected UUIDv4")
        return value


SMS_TOOL_SCHEMAS = {
    "send_sms": (SendSmsArgs, "사용자가 지금 발송하라고 명시한 SMS 한 건을 스마트폰에서 보냅니다. 현재 사용자 지시의 단일 수신번호만 허용합니다. 발송 장치 생략 시 서버가 접속된 SMS 지원 폰 중 이름순 첫 장치를 선택합니다. 특정 장치를 명시하면 그 장치만 사용하세요. 본문은 1~500자이며 인용 본문은 그대로 사용하세요. 조건부 감시 SMS는 create_monitor_job의 sms_action으로 등록하세요. 이 도구로 예약 발송하지 마세요. pending/accepted/unknown은 발송 성공이 아니며 절대 자동 재시도하지 마세요."),
    "get_sms_status": (SmsStatusArgs, "현재 관리자의 SMS request_id로 실제 발송 상태를 조회합니다. sent도 수신자 도착/열람 보장이 아닙니다. unknown이면 재발송하지 말고 결과 미확인으로 안내하세요."),
}


def immediate_sms_intent(prompt: str) -> bool:
    instruction = re.sub(r'["“][^"”]*["”]|[\'‘][^\'’]*[\'’]', "", prompt)
    has_number = bool(recipient_numbers(prompt))
    return ((bool(re.search(r"SMS|문자", instruction, re.I)) or has_number)
            and bool(re.search(r"(?:보내|전송|발송|전달)\s*(?:해\s*)?(?:줘|주세요|라|해|부탁)|보내[.!]?\s*$", instruction))
            and not bool(re.search(r"하지\s*(?:마|말|않)|보내지|말고|방법|예시|설명|가정|인용|가능한지|가능해|가능하|수\s*있|"
                                   r"발생\s*시|면|때|예약|나중|내일|마다|경우|취소|중지|금지|안\s*(?:보내|전송|발송)", instruction)))


class SmsTools:
    def __init__(self, store: Database, service: SmsService | None, authorization: str | None,
                 prompt: str, key: str) -> None:
        self.store = store
        self.service = service
        self.authorization = authorization
        self.prompt = prompt
        self.key = key
        self.meaning: RequestMeaning | None = None

    def _owner(self) -> str:
        _authorize(self.authorization)
        return config.ADMIN_USERNAME if config.REQUIRE_ADMIN_AUTH else "local-dev"

    async def resolve_device(self) -> str:
        """Resolve from trusted user text and live sockets; never substitute an explicit ID."""
        self._owner()
        devices = self.store.list_devices()
        explicit = ({self.meaning.sms_device_id} if self.meaning and self.meaning.sms_device_id else
                    devices_in_prompt(self.prompt, devices))
        if explicit:
            if len(explicit) == 1:
                return next(iter(explicit))
            raise ToolError("SMS_CLARIFY", "발송할 스마트폰을 하나로 지정해 주세요.")
        if has_device_reference(instruction_text(self.prompt)):
            raise ToolError("SMS_CLARIFY", "지정한 발송 장치를 등록 목록에서 확인할 수 없습니다.")
        if self.service is None:
            raise ToolError("TOOL_UNAVAILABLE", "SMS 서비스를 사용할 수 없습니다.")
        candidates = []
        connected = False
        for row in devices:
            socket = await self.service.manager.get(row["device_id"])
            if socket is not None:
                connected = True
                if await self.service.manager.supports(row["device_id"], socket, "sms_v1"):
                    candidates.append(row)
        if candidates:
            # Named devices first, Unicode name order (case-insensitive), then stable ID order.
            if config.SMS_DEVICE_SELECTION == "device_id":
                candidates.sort(key=lambda row: row["device_id"])
            else:
                candidates.sort(key=lambda row: (not bool((row.get("name") or "").strip()),
                                (row.get("name") or "").strip().casefold(), row["device_id"]))
            return candidates[0]["device_id"]
        if connected:
            raise ToolError("SMS_UNSUPPORTED", "현재 접속된 폰 중 SMS를 지원하는 장치가 없습니다.")
        raise ToolError("DEVICE_OFFLINE", "현재 접속된 발송 장치가 없습니다.")

    async def send_sms(self, device_id: str, to: str, text: str) -> dict:
        owner = self._owner()
        if self.service is None:
            raise ToolError("TOOL_UNAVAILABLE", "SMS 서비스를 사용할 수 없습니다.")
        if not (self.meaning.sms_mode == 'immediate' if self.meaning else immediate_sms_intent(self.prompt)):
            raise ToolError("SMS_CLARIFY", "지금 보낼 문자·수신번호·발송 장치를 명시해 주세요. 조건부 문자는 감시 작업의 sms_action으로 등록해 주세요.")
        number = normalize_number(to)
        numbers = recipient_numbers(self.prompt)
        if numbers != {number}:
            raise ToolError("SMS_CLARIFY", "현재 사용자 지시에 수신번호를 하나만 명시해 주세요.")
        if await self.resolve_device() != device_id:
            raise ToolError("SMS_CLARIFY", "발송할 스마트폰을 하나로 지정해 주세요.")
        bodies = sms_quotes(self.prompt)
        if bodies and (len(bodies) != 1 or text != bodies[0]):
            raise ToolError("SMS_CLARIFY", "사용자가 인용한 문자 본문을 그대로 사용하세요.")
        duplicate_consent = bool(re.search(r"중복\s*(?:발송\s*)?가능성(?:을|에)?\s*(?:감수|동의|확인)", self.prompt))
        return await self.service.submit(self.store, device_id, number, text, owner=owner, key=self.key,
                                         allow_duplicate=duplicate_consent)

    def get_sms_status(self, request_id: str) -> dict:
        owner = self._owner()
        if self.service is None:
            raise ToolError("TOOL_UNAVAILABLE", "SMS 서비스를 사용할 수 없습니다.")
        if not protocol.sms_uuid(request_id):
            raise ToolError("INVALID_ARGUMENT", "SMS 요청 UUIDv4가 필요합니다.")
        return self.service.get_status(self.store, request_id, owner=owner)


def sms_answer(sources: list[dict]) -> str:
    labels = {"pending": "요청 전송 · 발송 결과 대기", "accepted": "장치 수락 · 발송 결과 대기",
              "sent": "단말 발송 성공 확인 (수신자 도착·열람 미확인)", "failed": "발송 실패",
              "expired": "기한 만료 · 미발송", "unknown": "발송 결과 미확인 · 자동 재발송하지 않음"}
    latest = {source["request_id"]: source for source in sources if source["tool"] in SMS_TOOL_SCHEMAS}
    return "SMS 처리 결과:\n" + "\n".join(
        f"{row['device_id']} · {labels[row['status']]} · 요청 {row['request_id']}"
        + (f" · {row['error_code']}" if row["error_code"] else "") for row in latest.values())
