"""E-09/E-11: bounded native tool loop with multi-step evidence and partial answers."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
import hashlib
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from openai import (
    APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError,
    PermissionDeniedError, RateLimitError,
)
from pydantic import ValidationError

from . import analysis, auth, config
from .agent_tools import AgentTools, DevicesArgs, HistoryArgs, ToolError, VisualAnalysisArgs
from .db import Database
from .queries import QueryService, VisualAnalysisTool
from .agent_monitor import MONITOR_TOOL_SCHEMAS, MonitorTools, MonitorContext
from .agent_sms import SMS_TOOL_SCHEMAS, SmsTools, immediate_sms_intent, sms_answer
from .sms import SmsService

log = logging.getLogger("edge-vlm.agent")
TOOL_SCHEMAS = {
    "get_devices": (DevicesArgs, "관리자에게 허용된 등록 장치와 연결 상태를 조회합니다."),
    "get_observation_history": (HistoryArgs, "지정 장치의 기간별 관찰 report를 조회합니다. 수신 시각 기준입니다."),
    "get_event_history": (HistoryArgs, "지정 장치의 기간별 event를 조회합니다. 수신 시각 기준입니다."),
    "request_visual_analysis": (VisualAnalysisArgs, "지정 장치에서 새 프레임으로 현재 현장을 분석합니다. 현재 확인을 요청한 경우에만 사용하세요."),
}
TOOL_SCHEMAS.update(MONITOR_TOOL_SCHEMAS)
TOOL_SCHEMAS.update(SMS_TOOL_SCHEMAS)


def tool_definitions() -> list[dict]:
    return [{"type": "function", "function": {"name": name, "description": description,
             "parameters": model.model_json_schema()}}
            for name, (model, description) in TOOL_SCHEMAS.items()]


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _check_auth(authorization: str | None) -> None:
    # Keep the same public-safe internal errors used by Stage 1.
    from fastapi import HTTPException

    try:
        auth.validate_admin(authorization)
    except HTTPException as exc:
        raise ToolError(exc.detail["error_code"], exc.detail["message"]) from None


def _system_prompt(timezone: str) -> str:
    now = analysis.local_now(ZoneInfo(timezone))
    return config.prompt_text("agent_system", now=now.isoformat(), timezone=timezone) + (
        f" 감시 등록 기본값은 연속확인 {config.MONITOR_DEFAULT_CONFIRMATIONS}회, "
        f"재알림 최소 간격 {config.MONITOR_DEFAULT_COOLDOWN_SEC}초입니다. "
        "사용자가 값을 명시하지 않으면 이 기본값을 사용하세요."
    )


_CURRENT_HISTORY = re.compile(r"어제|지난|과거|기록|이력|동안|최근|이전|보고서|통계|추이")
_CURRENT_NEGATIVE = re.compile(r"하지\s*(?:마|말|않)|필요\s*없|말고|아니|금지")
_CURRENT_COMPOUND = re.compile(
    r"차이|비교|각각|모두|전체|여러|둘\s*다|모든|"
    r"(?:현장|장치|기기|스마트폰)\s*(?:과|와)\s*(?:[1-9][0-9]{0,3}번\s*)?(?:현장|장치|기기|스마트폰)")
_CURRENT_VIEW = re.compile(r"현재|지금|실시간")
_CURRENT_OBJECT = re.compile(
    r"(?:현장\s*)?(?:상황|상태|사진|화면|모습|사람)|확인|분석|알려|보여|봐|어때|어떤|있어|있나|있습니까|괜찮|어떻게")
_CURRENT_STATE = re.compile(
    r"(?:상황|상태|사람)\s*(?:은|는|이|가|을|를)?\s*(?:어때|어떤|있어|있나|있습니까|확인|알려|보여|봐)")
_CURRENT_COMMAND = re.compile(
    r"(?:봐|보여|확인)\s*(?:해\s*)?(?:줘|주세요|줄래|주실래|주실\s*수\s*있어)?\s*[.!?]?$")
_CURRENT_CAPABILITY = re.compile(r"(?:할|될)\s*수\s*있(?:어|나|나요|습니까)\s*\??")


def _current_view_intent(prompt: str) -> bool:
    """True only for positive, present-view requests, not history or comparisons."""
    text = prompt.strip()
    if (not text or _CURRENT_HISTORY.search(text) or _CURRENT_NEGATIVE.search(text)
            or _CURRENT_COMPOUND.search(text)):
        return False
    if _CURRENT_CAPABILITY.search(text) and not re.search(r"줘|주세요|줄래|부탁", text):
        return False
    if _CURRENT_VIEW.search(text) and _CURRENT_OBJECT.search(text):
        return True
    return bool(_CURRENT_STATE.search(text) or _CURRENT_COMMAND.search(text))


def required_visual_target(prompt: str, devices: list[dict]) -> str | None:
    """Resolve explicit positive current-view commands against actual inventory.

    Never generate a device ID. History/compound/negative requests retain the
    existing autonomous loop; duplicate registered matches remain ambiguous.
    """
    if not _current_view_intent(prompt):
        return None
    valid = [d for d in devices if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", d["device_id"])]
    compact = re.sub(r"\s+", "", prompt)
    ids = {d["device_id"] for d in valid
           if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(d["device_id"]) + r"(?![A-Za-z0-9_-])", prompt)}
    names = {d["device_id"] for d in valid
             if d.get("name") and re.sub(r"\s+", "", d["name"]) in compact}
    numbers: set[str] = set()
    for number in re.findall(r"(?<!\d)([1-9][0-9]{0,3})번\s*(?:현장|장치|기기|스마트폰)", prompt):
        numbers.update(d["device_id"] for d in valid if re.fullmatch("phone0*" + number, d["device_id"]))
    if ids:
        if (names | numbers) - ids:
            return None
        return next(iter(ids)) if len(ids) == 1 else None
    if names:
        # A registered name is more specific than the phoneNNN numbering convention.
        return next(iter(names)) if len(names) == 1 else None
    if numbers:
        return next(iter(numbers)) if len(numbers) == 1 else None
    return None


def _source(name: str, result: dict) -> dict:
    if name == 'delete_monitor_jobs':
        return {'tool': name, **{key: result[key] for key in ('operation', 'scope', 'count', 'stopped_count')}}
    if name in SMS_TOOL_SCHEMAS:
        return {"tool": name, **result}
    if name in MONITOR_TOOL_SCHEMAS:
        if "job_id" in result:
            return {"tool": name, **{key: result[key] for key in ("job_id", "device_id", "mode", "status", "expires_at")}}
        return {"tool": name, "count": len(result.get("jobs", result.get("alerts", []))),
                "unread_count": result.get("unread_count"), "truncated": result.get("truncated", result.get("has_more", False))}
    if name == "get_devices":
        return {"tool": name, "devices": result["devices"]}
    if name == "request_visual_analysis":
        return {"tool": name, **{key: result[key] for key in
                ("device_id", "request_id", "status", "capture_timestamp", "received_at", "error_code")},
                "same_capture_as": result.get("same_capture_as")}
    return {"tool": name, **{key: result[key] for key in
            ("device_id", "start_at", "end_at", "time_basis", "count", "truncated")},
            "observations": [{key: row[key] for key in
                ("id", "received_at", "device_timestamp", "capture_timestamp")}
                for row in result["records"]]}


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        return parsed.astimezone(timezone.utc) if parsed.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def _track_captures(name: str, result: dict, frames: dict[tuple[str, datetime], str]) -> None:
    if name == "request_visual_analysis" and result["status"] == "completed":
        captured = _timestamp(result["capture_timestamp"])
        if captured is not None:
            key = (result["device_id"], captured)
            if key in frames:
                result.update(same_capture_as=frames[key], independent_confirmation=False,
                              evidence_note="같은 장치의 같은 촬영 시각입니다. 독립적인 확인 증거로 계산하지 마세요.")
            frames.setdefault(key, result["request_id"])
    elif name in ("get_observation_history", "get_event_history"):
        for row in result["records"]:
            captured = _timestamp(row["capture_timestamp"])
            if captured is not None:
                frames.setdefault((row["device_id"], captured), "record:" + str(row["id"]))


def _answer(text: str, sources: list[dict]) -> str:
    sms_sources = [source for source in sources if source["tool"] in SMS_TOOL_SCHEMAS]
    other_sources = [source for source in sources if source["tool"] not in SMS_TOOL_SCHEMAS]
    if sms_sources and not other_sources:
        # Side-effect receipts are derived from the ledger, never the model's success claim.
        return sms_answer(sms_sources)
    if sms_sources:
        return _answer_core(text, other_sources) + "\n\n" + sms_answer(sms_sources)
    return _answer_core(text, sources)


def _answer_core(text: str, sources: list[dict]) -> str:
    monitor_sources = [source for source in sources if source["tool"] in MONITOR_TOOL_SCHEMAS]
    if monitor_sources:
        receipts = [f"Job {source['job_id']} · {source['device_id']} · {source['status']} · 만료 {source['expires_at']}"
                    if "job_id" in source else f"{source['tool']}: {source['count']}건" for source in monitor_sources]
        return text + "\n감시 도구에서 확인한 결과:\n" + "\n".join(receipts)
    histories = [s for s in sources if s["tool"] in ("get_observation_history", "get_event_history")]
    visual = [s for s in sources if s["tool"] == "request_visual_analysis"]
    live_success = any(s["status"] == "completed" for s in visual)
    if not sources:
        return "조회 도구에서 확인한 근거가 없습니다. 장치와 조회 기간을 구체적으로 입력해 주세요."
    if visual and not live_success and not any(s["count"] for s in histories):
        text = "실시간 현장 확인에 실패했습니다. 현재 상황을 판단할 수 없습니다."
    elif histories and not any(s["count"] for s in histories) and not live_success:
        text = "조회한 기간에 해당하는 관찰·이벤트 기록이 없습니다. 기록이 없다는 이유로 현장 상태를 판단할 수 없습니다."
    elif not histories and not visual and not any(s["devices"] for s in sources):
        text = "등록된 장치가 없습니다."
    evidence = []
    latest: dict[str, tuple[datetime, str]] = {}
    for source in sources:
        if source["tool"] == "get_devices":
            devices = source["devices"]
            evidence.append("장치 목록: " + (", ".join(d["device_id"] + " (" + d["connection_state"] + ")" for d in devices) or "등록 장치 없음"))
        elif source["tool"] == "request_visual_analysis":
            evidence.append(f"{source['device_id']} · 실시간 확인 · 촬영 {source['capture_timestamp'] or '미확인'} · "
                            f"수신 {source['received_at'] or '미확인'} · 상태 {source['status']}"
                            + (f" · 오류 {source['error_code']}" if source["error_code"] else ""))
            if source.get("same_capture_as"):
                evidence.append("같은 촬영 시각의 반복 결과입니다. 독립적인 확인 증거로 계산하지 않습니다.")
        else:
            label = "관찰 기록" if source["tool"] == "get_observation_history" else "이벤트 기록"
            evidence.append(f"{source['device_id']} · {label} · {source['start_at']} ~ {source['end_at']} "
                            f"(종료 미포함, 서버 수신 시각 기준) · {source['count']}건"
                            + (" · 일부 자료만 반환됨" if source["truncated"] else ""))
            evidence.extend(f"기록 #{row['id']}: 수신 {row['received_at']}, 촬영 {row['capture_timestamp'] or '미확인'}"
                            for row in source["observations"])
        if source["tool"] != "get_devices":
            captures = ([source.get("capture_timestamp")] if source["tool"] == "request_visual_analysis"
                        else [row["capture_timestamp"] for row in source["observations"]])
            for value in captures:
                captured = _timestamp(value)
                device = source["device_id"]
                if captured is not None and (device not in latest or captured > latest[device][0]):
                    latest[device] = (captured, value)
    evidence.append("최신 관찰 시각: " + (", ".join(f"{device} {value[1]}" for device, value in latest.items()) or "미확인"))
    if any(s["status"] != "completed" for s in visual):
        evidence.append("일부 실시간 확인이 실패했습니다. 확인하지 못한 장치의 현재 상태와 전체 비교는 불확실합니다.")
    return (text + "\n\n조회 출처:\n" + "\n".join(evidence)
            + "\n불확실성: 관찰 공백이 있을 수 있습니다. 보이지 않음은 존재하지 않음을 뜻하지 않습니다. "
              "프레임의 독립성과 모델 확신의 확률은 검증되지 않았으며 현장 안전을 보장하지 않습니다.")


_CONCEPTUAL = re.compile(r"뭐야|무엇|뜻|의미|방법|어떻게|설명|차이|왜|언제|기능|원리")
_FACTUAL = re.compile(r"목록|현황|상태|건수|조회|기록|보고|이벤트|장치|현장|사람|현재|지금")


def _conceptual_answer_allowed(prompt: str) -> bool:
    """Explanatory questions may answer without evidence; factual lookups may not."""
    return bool(_CONCEPTUAL.search(prompt)) and not bool(_FACTUAL.search(prompt))


def _final_answer(text: str, sources: list[dict], monitor: MonitorTools, prompt: str) -> str:
    if any(source["tool"] in SMS_TOOL_SCHEMAS for source in sources):
        return _answer(text, sources)
    if monitor.active and monitor.needs_deterministic_answer:
        return monitor.answer(text)
    if monitor.active and sources:
        return _answer(text, sources)
    if not sources and _conceptual_answer_allowed(prompt):
        return text
    if monitor.active:
        return monitor.answer(text)
    return _answer(text, sources)


def _partial_answer(results: list[tuple[str, dict]], sources: list[dict], message: str) -> str:
    """Deterministic excerpts only: no extra model call after exhausting a limit."""
    lines = ["확보한 관찰 자료만 표시합니다. 종합 해석은 완료하지 못했습니다."]
    records: dict[tuple[str, int], dict] = {}
    for name, result in results:
        if name in ("get_observation_history", "get_event_history"):
            for row in result["records"]:
                records[(row["device_id"], row["id"])] = row
        elif name == "request_visual_analysis" and result["status"] == "completed":
            text = result["answer"] or ""
            lines.append(f"{result['device_id']} · 촬영 {result['capture_timestamp'] or '미확인'} · 관찰 원문: {text[:1000]}"
                         + (" (원문의 일부)" if len(text) > 1000 else ""))
    ordered = sorted(records.values(), key=lambda r: (_timestamp(r["received_at"]) or datetime.min.replace(tzinfo=timezone.utc), r["id"]))
    for row in ordered[:20]:
        text = row["text"]
        lines.append(f"{row['device_id']} · 수신 {row['received_at']} · 관찰 원문: {text[:400]}"
                     + (" (원문의 일부)" if len(text) > 400 else ""))
    if len(ordered) > 20:
        lines.append("부분 답변에는 앞의 20건만 표시했습니다. 전체 자료를 정리한 답변이 아닙니다.")
    return message + "\n확보한 정보까지의 부분 답변입니다. 현재 상태 및 미확인 범위는 불확실합니다.\n" + _answer("\n".join(lines), sources)


class AgentService:
    def __init__(self, lock: asyncio.Lock, query_service: QueryService | None = None,
                 sms_service: SmsService | None = None) -> None:
        # main injects AnalysisService.lock: both use the same single-slot LLM.
        self.lock = lock
        self.query_service = query_service
        self.sms_service = sms_service
        self.monitor_contexts: OrderedDict[tuple[str, str], MonitorContext] = OrderedDict()

    def _monitor_context(self, authorization: str | None, conversation_id: object) -> MonitorContext:
        now = time.monotonic()
        for key in list(self.monitor_contexts):
            if now - self.monitor_contexts[key].touched > 1800:
                del self.monitor_contexts[key]
        if conversation_id is None:
            return MonitorContext(touched=now)
        principal = config.ADMIN_USERNAME if config.REQUIRE_ADMIN_AUTH else "local-dev"
        key = (hashlib.sha256((principal + "\0" + (authorization or "local-dev")).encode()).hexdigest(), str(conversation_id))
        context = self.monitor_contexts.pop(key, MonitorContext())
        context.touched = now
        self.monitor_contexts[key] = context
        while len(self.monitor_contexts) > 128:
            self.monitor_contexts.popitem(last=False)
        return context

    async def events(
        self, store: Database, request: analysis.AnalysisRequest, authorization: str | None,
    ) -> AsyncIterator[str]:
        trace_id = str(getattr(request, "turn_id", None) or uuid.uuid4())
        sources: list[dict] = []
        results: list[tuple[str, dict]] = []
        frames: dict[tuple[str, datetime], str] = {}
        failure: tuple[str, str] | None = None
        started = time.monotonic()
        yield analysis.sse("status", text="Agent 요청을 준비하고 있습니다…", request_id=trace_id)
        try:
            analysis.validate_configuration()
            _check_auth(authorization)
            async with asyncio.timeout(config.AGENT_TIMEOUT_SEC):
                if self.lock.locked():
                    yield analysis.sse("status", text="다른 LLM 분석이 완료되기를 기다리고 있습니다…")
                async with self.lock:
                    async with analysis.new_client() as client:
                        async with asyncio.timeout(config.AGENT_LLM_TIMEOUT_SEC):
                            models = await client.models.list()
                        if not any(m.id == config.LOCAL_LLM_MODEL for m in models.data):
                            raise ToolError("LLM_MODEL_MISSING", "설정한 로컬 모델을 찾을 수 없습니다.")
                        messages = [{"role": "system", "content": _system_prompt(request.timezone)},
                                    {"role": "user", "content": request.prompt}]
                        definitions = tool_definitions()
                        tools = AgentTools(store)
                        sms = SmsTools(store, self.sms_service, authorization, request.prompt, trace_id)
                        sms_requested = immediate_sms_intent(request.prompt)
                        sms_error: str | None = None
                        sms_target: str | None = None
                        sms_attempted = False
                        if sms_requested:
                            sms_target = await sms.resolve_device()
                            messages[0]["content"] += (
                                f" 이번 SMS 발송 장치는 서버가 확인한 device_id={sms_target}입니다. "
                                "send_sms를 실제 실행한 뒤 결과로 답하세요. 접속된 폰이라는 표현도 이 ID로 사용하세요."
                            )
                            for definition in definitions:
                                if definition["function"]["name"] == "send_sms":
                                    definition["function"]["parameters"]["properties"]["device_id"]["enum"] = [sms_target]
                        monitor = MonitorTools(store, authorization, request.prompt,
                            self._monitor_context(authorization, getattr(request, "conversation_id", None)), trace_id)
                        messages[0]["content"] += monitor.context_note()
                        change_tool, change_target = monitor.required_change() or (None, None)
                        change_attempted = False
                        if change_tool == 'delete_monitor_jobs':
                            messages[0]['content'] += (
                                ' 이번 요청은 감시 목록 삭제입니다. 조회만 하고 끝내지 말고 delete_monitor_jobs를 '
                                '빈 인자 {}로 호출하세요. 서버가 현재 대화의 삭제 범위와 확인 여부를 검증합니다. '
                                '미확인 요청은 미리보기만 반환하며 실제 operation과 count로 답하세요.'
                            )
                        elif change_tool is not None:
                            messages[0]["content"] += (
                                f" 이번 변경 대상은 서버가 확인한 단일 Job ID {change_target}입니다. "
                                f"반드시 {change_tool}을 job_id={change_target}로 실행한 뒤 실제 결과로 답하세요. "
                                "이미 취소/만료된 다른 이력은 변경 대상이 아닙니다."
                            )
                            for definition in definitions:
                                if definition["function"]["name"] == change_tool:
                                    definition["function"]["parameters"]["properties"]["job_id"]["enum"] = [change_target]
                        target = (required_visual_target(request.prompt, tools.get_devices(authorization=authorization)["devices"])
                                  if _current_view_intent(request.prompt) else None)
                        required_attempted = False
                        if target is not None:
                            # Only the validated ID enters trusted instructions; names remain data.
                            messages[0]["content"] += (
                                f" 이번 질문의 대상은 서버가 확인한 등록 장치 ID {target}입니다. "
                                "반드시 해당 장치의 request_visual_analysis를 실행한 뒤 실제 결과로 답하세요. "
                                "장치 목록이나 과거 기록을 현재 현장 분석으로 대체하지 마세요."
                            )
                            for definition in definitions:
                                if definition["function"]["name"] == "request_visual_analysis":
                                    definition["function"]["parameters"]["properties"]["device_id"]["enum"] = [target]
                        count = 0
                        visual_calls = 0
                        seen_call_ids: set[str] = set()
                        for iteration in range(config.AGENT_MAX_ITERATIONS):
                            _check_auth(authorization)
                            if len(_json({"messages": messages, "tools": definitions}).encode("utf-8")) > config.LOCAL_LLM_MAX_CONTEXT_BYTES:
                                raise ToolError("TOO_MUCH_DATA", "누적 조회 자료가 너무 큽니다. 장치와 기간을 좁혀 주세요.")
                            yield analysis.sse("status", text="로컬 LLM이 조회 도구와 답변을 선택하고 있습니다…")
                            tick = time.monotonic()
                            async with asyncio.timeout(config.AGENT_LLM_TIMEOUT_SEC):
                                response = await client.chat.completions.create(
                                    model=config.LOCAL_LLM_MODEL, messages=messages, tools=definitions,
                                    tool_choice=({"type": "function", "function": {"name": "request_visual_analysis"}}
                                                 if target is not None and not required_attempted else
                                                 {"type": "function", "function": {"name": change_tool}}
                                                 if change_tool is not None and not change_attempted else
                                                 {"type": "function", "function": {"name": "send_sms"}}
                                                 if sms_target is not None and not sms_attempted else
                                                 ("none" if target is not None else "auto")),
                                    stream=False, temperature=0,
                                    max_tokens=config.LOCAL_LLM_MAX_TOKENS, extra_body=config.LOCAL_LLM_EXTRA_BODY,
                                )
                            log.info("agent_llm request=%s iteration=%d elapsed_ms=%d", trace_id, iteration + 1,
                                     int((time.monotonic() - tick) * 1000))
                            if not response.choices:
                                raise ToolError("LLM_BAD_RESPONSE", "로컬 LLM이 올바른 응답을 반환하지 않았습니다.")
                            choice = response.choices[0]
                            message = choice.message
                            calls = message.tool_calls or []
                            if not calls:
                                if sms_requested and not any(s["tool"] == "send_sms" for s in sources):
                                    raise ToolError("SMS_NOT_EXECUTED", sms_error or "SMS 발송 도구가 실행되지 않았습니다. 수신번호·발송 장치·본문을 명시해 주세요.")
                                if change_tool is not None and not change_attempted:
                                    raise ToolError("MONITOR_CHANGE_NOT_EXECUTED", "감시 변경 도구가 실행되지 않았습니다. 다시 시도하세요.")
                                if target is not None and not required_attempted:
                                    raise ToolError("LIVE_QUERY_NOT_EXECUTED", "장치의 실시간 분석 요청이 실행되지 않았습니다. 다시 시도하세요.")
                                if choice.finish_reason != "stop" or not message.content:
                                    raise ToolError("LLM_INCOMPLETE", "답변이 끝까지 생성되지 않았습니다.")
                                _check_auth(authorization)
                                yield analysis.sse("delta", text=_final_answer(
                                    message.content, sources, monitor, request.prompt))
                                partial = any((s["tool"] == "request_visual_analysis" and s["status"] != "completed")
                                              or s.get("truncated", False) for s in sources) or monitor.incomplete_bulk
                                yield analysis.sse("done", sources=sources, request_id=trace_id, partial=partial)
                                return
                            if choice.finish_reason != "tool_calls":
                                raise ToolError("LLM_INCOMPLETE", "도구 호출 응답이 완성되지 않았습니다.")
                            if target is not None and required_attempted:
                                raise ToolError("LLM_BAD_RESPONSE", "장치 분석 후 답변 생성이 완료되지 않았습니다.")
                            if target is not None and len(calls) != 1:
                                raise ToolError("LLM_BAD_RESPONSE", "단일 장치 분석 요청의 도구 호출 형식을 확인할 수 없습니다.")
                            if count + len(calls) > config.AGENT_MAX_TOOL_CALLS:
                                raise ToolError("AGENT_LIMIT", "도구 호출 실행 한도에 도달했습니다.")
                            # Validate IDs and structure before executing any call in this batch.
                            if any(c.type != "function" for c in calls):
                                raise ToolError("LLM_BAD_RESPONSE", "지원하지 않는 도구 호출 형식입니다.")
                            ids = [c.id for c in calls]
                            if any(not id_ or id_ in seen_call_ids for id_ in ids) or len(set(ids)) != len(ids):
                                raise ToolError("LLM_BAD_RESPONSE", "도구 호출 ID가 올바르지 않습니다.")
                            seen_call_ids.update(ids)
                            messages.append({"role": "assistant", "content": message.content,
                                             "tool_calls": [c.model_dump(exclude_none=True) for c in calls]})
                            for call in calls:
                                count += 1
                                name = call.function.name
                                if name == "send_sms":
                                    # Force at most one attempt; after a deterministic failure the
                                    # model must be able to explain or ask for the missing number.
                                    sms_attempted = True
                                safe_name = name if name in TOOL_SCHEMAS else "unapproved"
                                tick = time.monotonic()
                                code = "ok"
                                yield analysis.sse("status", text="기록과 장치 정보를 조회하고 있습니다…")
                                try:
                                    _check_auth(authorization)
                                    if name not in TOOL_SCHEMAS:
                                        raise ToolError("TOOL_NOT_ALLOWED", "허용되지 않은 도구입니다.")
                                    if target is not None and name != "request_visual_analysis":
                                        raise ToolError("LIVE_QUERY_NOT_EXECUTED", "현재 현장 확인에는 실시간 분석 도구가 필요합니다.")
                                    if len(call.function.arguments.encode("utf-8")) > 8192:
                                        raise ToolError("INVALID_ARGUMENT", "도구 인자가 너무 큽니다.")
                                    model = TOOL_SCHEMAS[name][0]
                                    try:
                                        # Validate without converting ISO strings to datetime kwargs.
                                        args = json.loads(call.function.arguments)
                                        model.model_validate(args)
                                    except (ValueError, TypeError, ValidationError, RecursionError):
                                        raise ToolError("INVALID_ARGUMENT", "도구 인자 스키마를 확인하세요.") from None
                                    if name == "request_visual_analysis":
                                        if target is not None and args["device_id"] != target:
                                            raise ToolError("INVALID_ARGUMENT", "질문에서 지정한 장치 ID와 일치해야 합니다.")
                                        if visual_calls >= config.AGENT_MAX_VISUAL_CALLS:
                                            raise ToolError("AGENT_LIMIT", "실시간 VLM 호출 한도에 도달했습니다.")
                                        if self.query_service is None:
                                            raise ToolError("TOOL_UNAVAILABLE", "실시간 질의 서비스를 사용할 수 없습니다.")
                                        visual_calls += 1
                                        yield analysis.sse("status", text="스마트폰에 현재 현장 분석을 요청하고 있습니다…")
                                        result = await VisualAnalysisTool(store, self.query_service).request_visual_analysis(**args, authorization=authorization)
                                        required_attempted = True
                                        code = result["error_code"] or "ok"
                                    elif name in MONITOR_TOOL_SCHEMAS:
                                        if name == change_tool:
                                            change_attempted = True
                                        # DB writes run atomically on this task, never in a timed-out thread.
                                        async with asyncio.timeout(config.AGENT_TOOL_TIMEOUT_SEC):
                                            result = monitor.execute(name, args)
                                    elif name in SMS_TOOL_SCHEMAS:
                                        if name == "send_sms":
                                            if args.get("device_id") is None:
                                                if sms_target is None:
                                                    raise ToolError("SMS_CLARIFY", "발송할 스마트폰을 명시해 주세요.")
                                                args["device_id"] = sms_target
                                            yield analysis.sse("status", text="스마트폰에 SMS 발송을 요청하고 있습니다…")
                                            result = await sms.send_sms(**args)
                                        else:
                                            result = sms.get_sms_status(**args)
                                    else:
                                        async with asyncio.timeout(config.AGENT_TOOL_TIMEOUT_SEC):
                                            result = await asyncio.to_thread(getattr(tools, name), **args, authorization=authorization)
                                    _check_auth(authorization)
                                    _track_captures(name, result, frames)
                                    results.append((name, result))
                                    sources.append(_source(name, result))
                                except ToolError as exc:
                                    if name == "send_sms":
                                        sms_error = exc.message
                                    if exc.code in ("UNAUTHORIZED", "FORBIDDEN", "AGENT_LIMIT"):
                                        raise
                                    code = exc.code
                                    result = {"error": {"code": exc.code, "message": exc.message}}
                                except TimeoutError:
                                    code = "TOOL_TIMEOUT"
                                    result = {"error": {"code": code, "message": "조회 도구의 제한 시간이 초과되었습니다."}}
                                log.info("agent_tool request=%s iteration=%d tool=%s status=%s elapsed_ms=%d",
                                         trace_id, iteration + 1, safe_name, code, int((time.monotonic() - tick) * 1000))
                                messages.append({"role": "tool", "tool_call_id": call.id, "content": _json(result)})
                                yield analysis.sse("meta", sources=sources)
                                if (name == "delete_monitor_jobs" and monitor.kind == "delete"
                                        and target is None):
                                    # Deletion is a deterministic preview/confirmation turn. Do not
                                    # let the model call the same tool again until the user confirms.
                                    _check_auth(authorization)
                                    yield analysis.sse("delta", text=monitor.answer(""))
                                    partial = any((s["tool"] == "request_visual_analysis" and s["status"] != "completed")
                                                  or s.get("truncated", False) for s in sources) or monitor.incomplete_bulk
                                    yield analysis.sse("done", sources=sources, request_id=trace_id, partial=partial)
                                    return
                        raise ToolError("AGENT_LIMIT", "Agent 반복 실행 한도에 도달했습니다.")
        except asyncio.CancelledError:
            log.info("agent_cancelled request=%s", trace_id)
            raise
        except (ToolError, analysis.AnalysisError) as exc:
            failure = (exc.code, exc.message)
        except (AuthenticationError, PermissionDeniedError):
            failure = ("LLM_AUTH_FAILED", "로컬 LLM 인증에 실패했습니다.")
        except RateLimitError:
            failure = ("LLM_BUSY", "로컬 LLM 서버가 혼잡합니다.")
        except (APITimeoutError, TimeoutError):
            failure = ("AGENT_TIMEOUT", "Agent 실행 제한 시간이 초과되었습니다.")
        except (APIConnectionError, APIStatusError):
            failure = ("LLM_UNAVAILABLE", "로컬 LLM 서버에 연결할 수 없거나 요청을 지원하지 않습니다.")
        except Exception as exc:
            log.warning("agent_failed request=%s kind=%s", trace_id, type(exc).__name__)
            failure = ("LLM_BAD_RESPONSE", "Agent 응답을 처리할 수 없습니다.")
        finally:
            log.info("agent_end request=%s elapsed_ms=%d", trace_id, int((time.monotonic() - started) * 1000))
        if failure is not None:
            try:
                _check_auth(authorization)
            except ToolError as exc:
                failure = (exc.code, exc.message)
            code, message = failure
            partial = bool(results) and code not in ("UNAUTHORIZED", "FORBIDDEN")
            log.info("agent_stopped request=%s code=%s partial=%s", trace_id, code, partial)
            if partial:
                yield analysis.sse("delta", text=_partial_answer(results, sources, message))
            yield analysis.sse("error", code=code, message=message, sources=sources if code not in ("UNAUTHORIZED", "FORBIDDEN") else [], partial=partial)
