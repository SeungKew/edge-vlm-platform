"""J6 adapters for existing monitor services; no SQL, scheduler or device dispatch."""
from __future__ import annotations

import re
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, ValidationError

from .analysis import AnalysisRequest
from . import config
from .agent_tools import AgentTools, ToolError, ToolModel
from .db import Database
from .monitor_jobs import MonitorCreate, MonitorService, relative_seconds, utcnow
from .monitor_alerts import MonitorAlerts


class AgentRequest(AnalysisRequest):
    conversation_id: UUID | None = None
    turn_id: UUID | None = None


class CreateJobArgs(MonitorCreate):
    mode: Literal["event_driven", "periodic_query"] = "event_driven"


class JobTargetArgs(ToolModel):
    job_id: UUID | None = None


class DeleteJobsArgs(ToolModel):
    """The server derives and confirms the scope; the model cannot supply a larger set."""


class ListJobsArgs(ToolModel):
    device_id: str | None = Field(default=None, strict=True, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    status: Literal["active", "paused", "expired", "cancelled"] | None = None
    limit: int = Field(default=10, strict=True, ge=1, le=20)
    offset: int = Field(default=0, strict=True, ge=0, le=2147483647)


class ListAlertsArgs(ToolModel):
    unread_only: bool = Field(default=True, strict=True)
    limit: int = Field(default=10, strict=True, ge=1, le=20)
    before_id: UUID | None = None


MONITOR_TOOL_SCHEMAS = {
    "create_monitor_job": (CreateJobArgs, "감시를 실제 등록합니다. 사용자가 명시한 등록 장치와 감시 종료 기간이 필수입니다. 모호하면 먼저 질문하세요. 기본 event_driven, 'N초/분마다'가 명시된 경우만 periodic_query입니다. owner_id/중복 키는 서버가 정합니다."),
    "list_monitor_jobs": (ListJobsArgs, "현재 관리자의 실제 감시 목록을 조회합니다. 여러 대상이면 임의 변경하지 말고 질문하세요. 실행 중은 status=active입니다."),
    "get_monitor_job": (JobTargetArgs, "현재 관리자의 감시 상세입니다. job_id가 없으면 이 대화의 확인된 최근 감시만 참조합니다."),
    "pause_monitor_job": (JobTargetArgs, "사용자가 지시한 단일 감시를 일시정지합니다. 모호한 대상은 질문하고 다수 변경은 확인을 받으세요."),
    "resume_monitor_job": (JobTargetArgs, "사용자가 지시한 감시를 재개합니다. 취소/만료된 감시는 재개하지 않습니다."),
    "cancel_monitor_job": (JobTargetArgs, "사용자가 지정한 감시를 취소합니다. 여러 감시는 먼저 확인 질문을 해야 하며 취소는 종결 상태입니다."),
    "delete_monitor_jobs": (DeleteJobsArgs, "사용자의 모든/만료된 감시 목록 삭제 요청을 처리합니다. 인자는 없습니다. 최초 호출은 대상 건수 확인만 하고, 같은 대화의 명시 확인 뒤 호출해야 목록에서 제거합니다. 취소와 다르며 서버가 범위와 권한을 검증합니다."),
    "list_monitor_alerts": (ListAlertsArgs, "현재 관리자의 실제 감시 알림/미확인 수를 조회합니다. 감시 알림은 서버 이력이며 웹을 열면 표시됩니다."),
}


@dataclass
class MonitorContext:
    last_job: str | None = None
    last_created: str | None = None
    pending_action: str | None = None
    pending_ids: tuple[str, ...] = ()
    pending_delete: dict | None = None
    touched: float = 0


def intent(prompt: str) -> str | None:
    if re.search(r"하지\s*(?:마|말|않)|(?:지우|지워주)지\s*(?:마|말|않)|말고|(?:취소|등록|삭제|지우기)\s*안|방법|예시|설명|가정|요약|인용", prompt):
        return None
    if (re.search(r"(?:할|될)\s*수\s*있(?:어|나|나요|습니까)\s*\??", prompt)
            and not re.search(r"줘|주세요|줄래|부탁", prompt)):
        return None
    marker = re.search(r"감시|\bjob\b|방금\s*(?:만든|등록)", prompt, re.I)
    if marker:
        for action, pattern in (("delete", r"삭제|지워|지우"), ("cancel", r"취소|해제"),
                                ("pause", r"일시\s*정지|중지|멈춰|그만|잠시\s*멈|정지"),
                                ("resume", r"다시\s*시작|재개|재시작|다시\s*켜")):
            if re.search(pattern, prompt):
                return action
        if (re.search(r"등록|생성|만들|예약|시작\s*(?:해|하|할)|걸어\s*(?:줘|주세요|줄래|볼까)|"
                      r"설정\s*(?:해|하|할)|세팅\s*(?:해|하|할)|감시\s*(?:좀\s*)?해\s*(?:줘|주세요|달라|줄래)", prompt)
                and not re.search(r"등록한|등록된|만든|시작한|시작된|설정한|설정된|걸어둔", prompt)):
            return "create"
    if not marker and re.search(r"현재|지금|지난|어제|기록", prompt):
        return None
    if (re.search(r"(?<![-\d.])[1-9][0-9]*\s*(?:시간|분|초)\s*(?:마다|간격)", prompt)
            and re.search(r"(?:확인|관찰|감시|분석).*?(?:알려\s*줘|알려\s*주세요|해\s*줘|해\s*주세요)", prompt)):
        return "create"
    if re.search(r"(?:면|때).*(?:알려\s*줘|알려\s*주세요|감시해)", prompt):
        return "create"
    return "read" if marker else None


def devices_in_prompt(prompt: str, devices: list[dict]) -> set[str]:
    found: set[str] = set()
    compact = re.sub(r"\s+", "", prompt)
    for device in devices:
        did = device["device_id"]
        if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(did) + r"(?![A-Za-z0-9_-])", prompt):
            found.add(did)
        name = re.sub(r"\s+", "", device.get("name") or "")
        if name and name in compact:
            found.add(did)
    for number in re.findall(r"(?<!\d)([1-9][0-9]{0,3})번\s*(?:현장|장치|기기|스마트폰)", prompt):
        candidates = [d["device_id"] for d in devices if re.fullmatch("phone0*" + number, d["device_id"])]
        found.update(candidates)
    return found


def explicit_period(prompt: str) -> int | None:
    values = []
    pattern = r"앞으로\s*([1-9][0-9]*)\s*(시간|분|초)(?!\s*(?:마다|간격))|(?<![-\d.])([1-9][0-9]*)\s*(시간|분|초)\s*동안"
    for match in re.finditer(pattern, prompt):
        amount, unit = (match[1], match[2]) if match[1] else (match[3], match[4])
        values.append(int(amount) * {"시간": 3600, "분": 60, "초": 1}[unit])
    return values[0] if values and len(set(values)) == 1 else None


class MonitorTools:
    def __init__(self, store: Database, authorization: str | None, prompt: str,
                 context: MonitorContext, turn_id: str) -> None:
        self.authorization = authorization
        self.jobs, self.alerts = MonitorService(store), MonitorAlerts(store)
        self.inventory = AgentTools(store)
        self.prompt, self.context, self.turn_id = prompt, context, turn_id
        self.kind = intent(prompt)
        self.bulk_ids: tuple[str, ...] = ()
        self.delete_plan: dict | None = None
        self.delete_result: dict | None = None
        delete_confirmation = re.fullmatch(r"\s*(?:네|예|응|그래(?:요)?|확인|동의|좋아(?:요)?)(?:[,，.\s]+(?:(?:모두|전부|전체)\s*)?"
                                          r"(?:삭제(?:해\s*줘|해\s*주세요|해)?|지워(?:\s*줘|\s*주세요)?))?[.!]?\s*", prompt)
        if delete_confirmation and re.search(r'삭제|지워', prompt) and self.kind is None:
            self.kind = 'delete'  # No remembered plan still requires scope/confirmation, never a success claim.
        if context.pending_action == 'delete':
            if delete_confirmation:
                self.kind, self.delete_plan = 'delete', context.pending_delete
            context.pending_action, context.pending_ids, context.pending_delete = None, (), None
        elif context.pending_action:
            explicit_action = next((action for action, pattern in (
                ("delete", r"삭제|지워|지우"), ("cancel", r"취소"), ("pause", r"정지|중지"), ("resume", r"재개|다시\s*시작"))
                if re.search(pattern, prompt)), None)
            if (re.fullmatch(r"\s*(?:네|예|확인|동의|좋아)(?:[,，.\s]+(?:(?:모두|전부|전체)\s*)?"
                             r"(?:취소|일시\s*정지|중지|재개|다시\s*시작)(?:해\s*줘|해\s*주세요|해|하자)?)?[.!]?\s*", prompt)
                    and explicit_action in (None, context.pending_action)
                    and not re.search(r"하지|말고|않|아니|거절", prompt)):
                self.kind, self.bulk_ids = context.pending_action, context.pending_ids
            context.pending_action, context.pending_ids = None, ()
        self.results: list[tuple[str, dict]] = []
        self.last_error: str | None = None

    @property
    def active(self) -> bool:
        return self.kind is not None

    @property
    def needs_deterministic_answer(self) -> bool:
        """Writes and actual monitor reads use server receipts, not model claims."""
        return bool(self.results) or self.kind in ("create", "pause", "resume", "cancel", "delete")

    def context_note(self) -> str:
        return (" 이번 대화의 서버 확인 감시 참조(권한은 Tool에서 재검증): "
                + "방금 만든/등록한=" + (self.context.last_created or "없음")
                + "; 그 감시=" + (self.context.last_job or "없음")
                + "; 확인을 요청한 대상: " + ",".join(self.context.pending_ids or self.bulk_ids)) if self.active else ""

    def required_change(self) -> tuple[str, str | None] | None:
        """Select a native tool only for an explicit, server-resolved single change."""
        if self.kind == 'delete':
            return 'delete_monitor_jobs', None
        if self.kind not in ("pause", "resume", "cancel"):
            return None
        if re.search(r"모두|모든|전부|전체|여러", self.prompt):
            return None
        if len(re.findall(r"(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", self.prompt)) > 1:
            return None
        try:
            target = self._target(self.kind, None)
        except (ToolError, HTTPException):
            return None
        return {"pause": "pause_monitor_job", "resume": "resume_monitor_job", "cancel": "cancel_monitor_job"}[self.kind], target

    def _delete(self) -> dict:
        if self.kind != 'delete':
            raise ToolError('TOOL_NOT_ALLOWED', '현재 사용자 요청에 감시 목록 삭제 지시가 없습니다.')
        if self.delete_result is not None:
            return self.delete_result
        if self.delete_plan is not None:
            plan = self.delete_plan
            if datetime.fromisoformat(plan['expires_at']) <= utcnow():
                raise ToolError('CONFIRMATION_EXPIRED', '삭제 확인 시간이 지났습니다. 삭제 범위를 다시 요청해 주세요.')
            result = self.jobs.delete_many(plan['job_ids'], self.authorization,
                scope=plan['scope'], device_id=plan['device_id'])
            if self.context.last_job in plan['job_ids']:
                self.context.last_job = None
            if self.context.last_created in plan['job_ids']:
                self.context.last_created = None
            self.delete_result = result
            return result
        if re.search(r'제외|빼고|아닌|않|실행\s*중|일시\s*정지|취소된', self.prompt):
            raise ToolError('MONITOR_CLARIFY', '삭제 범위를 모든 감시 또는 만료된 감시로 지정해 주세요.')
        devices = self._devices()
        if len(devices) > 1:
            raise ToolError('MONITOR_CLARIFY', '삭제할 장치를 하나로 지정해 주세요.')
        scope = 'expired' if re.search(r'만료', self.prompt) else 'all' if re.search(r'모든|모두|전체|전부', self.prompt) else None
        if scope is None and devices:
            # "phone001 감시목록을 삭제해줘" is a device-scoped list removal, not
            # a request to delete every owner's job. Confirmation still follows.
            scope = 'all'
        if scope is None:
            raise ToolError('MONITOR_CLARIFY', '모든 감시 또는 만료된 감시 중 삭제할 범위를 알려 주세요.')
        plan = self.jobs.prepare_delete(self.authorization, scope=scope, device_id=next(iter(devices), None))
        if plan['count']:
            self.context.pending_action, self.context.pending_delete = 'delete', plan
        return {'operation': 'preview' if plan['count'] else 'empty', 'device_id': plan['device_id'],
                **{key: plan[key] for key in ('scope', 'count', 'stopped_count', 'expires_at', 'samples')}}

    def _devices(self) -> set[str]:
        found = devices_in_prompt(self.prompt, self.inventory.get_devices(authorization=self.authorization)["devices"])
        if not found and re.search(r"현장|장치|\bphone[0-9]+\b", self.prompt) and not re.search(r"(?:모든|전체|전부|모두)\s*(?:현장|장치)", self.prompt):
            raise ToolError("MONITOR_CLARIFY", "등록된 대상 장치를 확인할 수 없습니다. 장치 ID와 기간을 구체적으로 알려 주세요.")
        return found

    def _create(self, request: CreateJobArgs) -> dict:
        if self.kind != "create":
            raise ToolError("TOOL_NOT_ALLOWED", "현재 사용자 요청에 감시 등록 지시가 없습니다.")
        devices = self._devices()
        if len(devices) != 1 or request.device_id not in devices:
            raise ToolError("MONITOR_CLARIFY", "대상 장치와 감시 기간을 구체적으로 알려 주세요. 여러 장치는 하나씩 지정해 주세요.")
        expected = explicit_period(self.prompt)
        actual = request.duration_seconds
        if request.duration_text is not None:
            actual = relative_seconds(request.duration_text)
        dates = re.findall(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})", self.prompt)
        if request.expires_at is not None:
            if len(dates) != 1 or datetime.fromisoformat(dates[0]) != request.expires_at:
                raise ToolError("MONITOR_CLARIFY", "감시 종료 시각을 시간대 포함 시각 또는 명확한 기간으로 알려 주세요.")
        elif expected is None or actual != expected:
            raise ToolError("MONITOR_CLARIFY", "대상 장치와 감시 기간이 필요합니다. 예: 1번 현장에서 앞으로 3시간 동안.")
        if request.starts_at is not None:
            raise ToolError("MONITOR_CLARIFY", "Agent 등록은 지금부터 감시합니다. 미래 시작은 관리 API에서 명시해 주세요.")
        intervals = [int(amount) * {"시간": 3600, "분": 60, "초": 1}[unit]
                     for amount, unit in re.findall(r"(?<![-\d.])([1-9][0-9]*)\s*(시간|분|초)\s*(?:마다|간격)", self.prompt)]
        interval = intervals[0] if intervals and len(set(intervals)) == 1 else None
        if intervals and interval is None:
            raise ToolError("MONITOR_CLARIFY", "재관찰 간격을 하나로 지정해 주세요.")
        if request.mode != ("periodic_query" if interval is not None else "event_driven") or request.interval_seconds != interval:
            raise ToolError("INVALID_ARGUMENT", "주기 재관찰은 사용자가 명시한 간격과 일치해야 합니다.")
        row, _ = self.jobs.create(request, "agent_" + self.turn_id, self.authorization)
        self.context.last_job = self.context.last_created = row["job_id"]
        return self._receipt(row)

    @staticmethod
    def _receipt(row: dict) -> dict:
        return {**row, "device": row["device_id"], "condition": row["condition_text"]}

    def _target(self, action: str, requested: UUID | None) -> str:
        if action != "get" and self.kind != action:
            raise ToolError("TOOL_NOT_ALLOWED", "현재 사용자 요청에 해당 감시 변경 지시가 없습니다.")
        if self.bulk_ids:
            if requested is None or str(requested) not in self.bulk_ids:
                raise ToolError("MONITOR_CLARIFY", "확인한 목록의 Job ID를 하나씩 지정해 주세요.")
            return str(requested)
        ids = list(dict.fromkeys(value.lower() for value in re.findall(
            r"(?i)(?<![A-Za-z0-9_-])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![A-Za-z0-9_-])", self.prompt)))
        devices = self._devices()
        if ids:
            if len(ids) > 1:
                if action == "get" or len(ids) > 8:
                    raise ToolError("MONITOR_CLARIFY", "변경할 감시를 1~8개로 좁혀 주세요.")
                owned = [self.jobs.get(jid, self.authorization) for jid in ids]
                if devices and not {row["device_id"] for row in owned} <= devices:
                    raise ToolError("MONITOR_CLARIFY", "Job과 지정한 장치가 일치하지 않습니다.")
                self.context.pending_action, self.context.pending_ids = action, tuple(ids)
                raise ToolError("CONFIRMATION_REQUIRED", "다음 감시의 변경을 확인해 주세요: " + ", ".join(ids))
            if requested is not None and str(requested) != ids[0]:
                raise ToolError("MONITOR_CLARIFY", "변경할 Job ID를 하나만 지정해 주세요.")
            target = ids[0].lower()
            row = self.jobs.get(target, self.authorization)
            if devices and devices != {row["device_id"]}:
                raise ToolError("MONITOR_CLARIFY", "Job과 장치가 일치하지 않습니다.")
            return target
        if re.search(r"그\s*감시|방금|아까", self.prompt) and not re.search(r"모두|모든|전부|전체|여러", self.prompt):
            target = self.context.last_created if re.search(r"방금|아까", self.prompt) else self.context.last_job
            if target is None or requested is not None and str(requested) != target:
                raise ToolError("MONITOR_CLARIFY", "이 대화에서 확인한 감시가 없습니다. Job ID를 지정해 주세요.")
            row = self.jobs.get(target, self.authorization)
            if devices and devices != {row["device_id"]}:
                raise ToolError("MONITOR_CLARIFY", "장치와 대화의 감시가 다릅니다.")
            return target
        if len(devices) > 1:
            raise ToolError("MONITOR_CLARIFY", "대상 장치를 하나로 지정해 주세요.")
        bulk = bool(re.search(r"모두|모든|전부|전체|여러", self.prompt))
        if not devices and not bulk:
            raise ToolError("MONITOR_CLARIFY", "대상 감시를 확인할 수 없습니다. 장치 또는 Job ID를 지정해 주세요.")
        device = next(iter(devices)) if devices else None
        statuses = ["active", "paused"] if action == "cancel" else ["active" if action == "pause" else "paused"] if action == "resume" or action == "pause" else [None]
        candidates = [row for status in statuses for row in self.jobs.list(self.authorization, device_id=device, status=status, limit=200)]
        if bulk and action != "get":
            if not 1 <= len(candidates) <= 8:
                raise ToolError("MONITOR_CLARIFY", "확인할 감시를 1~8개로 좁혀 주세요.")
            self.context.pending_action, self.context.pending_ids = action, tuple(row["job_id"] for row in candidates)
            raise ToolError("CONFIRMATION_REQUIRED", "다음 감시의 변경을 확인해 주세요: " + ", ".join(self.context.pending_ids))
        if len(candidates) != 1 or requested is not None and str(requested) != candidates[0]["job_id"]:
            raise ToolError("MONITOR_CLARIFY", "감시가 없거나 여러 개입니다. Job ID를 하나로 지정해 주세요.")
        return candidates[0]["job_id"]

    def execute(self, name: str, values: dict) -> dict:
        try:
            self.jobs.owner(self.authorization)
            if self.kind is None and name == "list_monitor_alerts" and "알림" in self.prompt:
                self.kind = "read"  # The native model chose actual alert history, not a write.
            if not self.active:
                raise ToolError("TOOL_NOT_ALLOWED", "현재 사용자 요청은 감시 관리 요청이 아닙니다.")
            if name not in MONITOR_TOOL_SCHEMAS:
                raise ToolError("TOOL_NOT_ALLOWED", "허용되지 않은 감시 도구입니다.")
            args = MONITOR_TOOL_SCHEMAS[name][0].model_validate(values)
            if name == "create_monitor_job":
                result = self._create(args)
            elif name == 'delete_monitor_jobs':
                result = self._delete()
            elif name == "list_monitor_jobs":
                items = self.jobs.list(self.authorization, **args.model_dump(exclude={"limit"}), limit=args.limit + 1)
                result = {"jobs": items[:args.limit], "count": min(len(items), args.limit), "truncated": len(items) > args.limit,
                          "next_offset": args.offset + args.limit if len(items) > args.limit else None}
            elif name == "list_monitor_alerts":
                data = args.model_dump()
                data["before_id"] = str(args.before_id) if args.before_id is not None else None
                result = self.alerts.list(self.authorization, **data)
            else:
                action = {"get_monitor_job": "get", "pause_monitor_job": "pause", "resume_monitor_job": "resume", "cancel_monitor_job": "cancel"}[name]
                target = self._target(action, args.job_id)
                row = self.jobs.get(target, self.authorization) if action == "get" else self.jobs.transition(
                    target, {"pause": "paused", "resume": "active", "cancel": "cancelled"}[action], self.authorization)
                self.context.last_job = row["job_id"]
                result = self._receipt(row)
            key = "jobs" if "jobs" in result else "alerts" if "alerts" in result else None
            if key:
                while result[key] and len(json.dumps(result, ensure_ascii=False).encode()) > config.LOCAL_LLM_MAX_CONTEXT_BYTES // 3:
                    result[key].pop()
                    result["truncated" if key == "jobs" else "has_more"] = True
                if not result[key] and (result.get("truncated") or result.get("has_more")):
                    raise ToolError("TOO_MUCH_DATA", "한 건의 감시 자료도 현재 입력 한도를 넘습니다. 서버 한도/조회 범위를 확인해 주세요.")
                if key == "jobs":
                    result["count"] = len(result[key])
                    result["next_offset"] = args.offset + result["count"] if result["truncated"] else None
                    self.context.last_job = result[key][0]["job_id"] if len(result[key]) == 1 and not result["truncated"] else None
                elif result["has_more"]:
                    result["next_before_id"] = result[key][-1]["alert_id"]
            self.results.append((name, result))
            return result
        except (ValidationError, ValueError):
            self.last_error = "감시 도구 인자와 기간·간격·장치를 확인해 주세요."
            raise ToolError("INVALID_ARGUMENT", self.last_error) from None
        except HTTPException as exc:
            self.last_error = exc.detail.get("message", "감시 요청을 처리하지 못했습니다.")
            raise ToolError(exc.detail["error_code"], self.last_error) from None
        except ToolError as exc:
            self.last_error = exc.message
            raise

    def answer(self, model_text: str = "") -> str:
        if self.kind == 'delete':
            outcomes = [row for name, row in self.results if name == 'delete_monitor_jobs']
            if outcomes:
                result = outcomes[-1]
                if result['operation'] == 'deleted':
                    return (f"감시 목록에서 {result['count']}건을 삭제했습니다."
                            f" 실행 중·일시정지 감시 {result['stopped_count']}건은 종료했습니다.\n기존 알림·보고·분석 이력은 유지됩니다.")
                if result['operation'] == 'empty':
                    return '삭제할 감시가 없습니다.'
                device = result.get('device_id')
                label = (f'{device}의 만료된 감시' if device else '만료된 감시') if result['scope'] == 'expired' \
                    else (f'{device}의 모든 감시' if device else '등록된 모든 감시')
                return (f"{label} {result['count']}건을 목록에서 삭제할까요?"
                        f" 실행 중·일시정지 감시 {result['stopped_count']}건은 종료됩니다.\n"
                        "기존 알림·보고·분석 이력은 유지됩니다. 확인하려면 2분 안에 '네, 삭제해줘'라고 답해 주세요.")
            return '감시 목록을 삭제하지 않았습니다. ' + (self.last_error or '실제 삭제 도구가 실행되지 않았습니다.')
        writes = [(name, row) for name, row in self.results if name in {
            "create_monitor_job", "pause_monitor_job", "resume_monitor_job", "cancel_monitor_job"}]
        if writes:
            labels = {"create_monitor_job": "등록", "pause_monitor_job": "일시정지", "resume_monitor_job": "재개", "cancel_monitor_job": "취소"}
            receipts = {(name, row["job_id"]): row for name, row in writes}
            text = "\n\n".join(f"감시 {labels[name]} 결과: {row['status']}\nJob {jid} · 장치 {row['device']}\n조건: {row['condition']}\n방식: {row['mode']} · 만료: {row['expires_at']}"
                for (name, jid), row in receipts.items())
            if self.incomplete_bulk:
                remaining = set(self.bulk_ids) - {row["job_id"] for _, row in writes}
                text += "\n확인한 목록 중 다음 감시는 처리되지 않았습니다: " + ", ".join(sorted(remaining))
            if self.last_error:
                text += "\n추가 요청 미완료: " + self.last_error
            return text + "\n알림은 서버에 저장되며 열린 관리자 웹에 표시됩니다. 상시 관찰과 현장 안전을 보장하지 않습니다."
        if self.context.pending_ids:
            label = {"cancel": "취소", "pause": "일시정지", "resume": "재개"}[self.context.pending_action]
            rows = [self.jobs.get(jid, self.authorization) for jid in self.context.pending_ids]
            return f"다음 {len(rows)}개 감시를 {label}할까요?\n" + "\n".join(
                f"Job {row['job_id']} · {row['device_id']} · {row['condition_text']} · {row['status']}" for row in rows) + "\n확인하려면 '네'라고 답해 주세요."
        if self.kind == "create":
            return "감시가 등록되지 않았습니다. " + (self.last_error or "대상 장치와 감시 기간을 확인해 주세요. 실제 등록 도구가 실행되어야 합니다.")
        if self.kind in ("pause", "resume", "cancel"):
            return "감시 상태가 변경되지 않았습니다. " + (self.last_error or "변경할 Job ID를 지정해 주세요.")
        if self.results:
            lines = []
            for name, result in self.results:
                if name == "list_monitor_jobs":
                    lines.append(f"감시 조회 {result['count']}건" + (" (추가 페이지 있음)" if result["truncated"] else ""))
                    lines.extend(f"Job {r['job_id']} · {r['device_id']} · {r['status']} · {r['condition_text']} · 만료 {r['expires_at']}" for r in result["jobs"])
                elif name == "list_monitor_alerts":
                    lines.append(f"감시 알림 조회 {len(result['alerts'])}건 · 미확인 총 {result['unread_count']}건")
                    lines.extend(f"Job {a['job_id']} · {a['device_id']} · 관찰 {a['observed_at']} · 근거 {a['evidence']}" for a in result["alerts"])
                else:
                    lines.append(f"Job {result['job_id']} · {result['device']} · {result['status']} · {result['condition']} · 만료 {result['expires_at']}")
            return "\n".join(lines)
        return self.last_error or "실제 감시 조회가 수행되지 않았습니다. 조회할 감시나 알림을 지정해 주세요."

    @property
    def incomplete_bulk(self) -> bool:
        changed = {row["job_id"] for name, row in self.results if name in {
            "pause_monitor_job", "resume_monitor_job", "cancel_monitor_job"}}
        return bool(self.bulk_ids and changed and set(self.bulk_ids) - changed)
