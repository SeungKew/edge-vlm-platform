"""E-32: 세션에 묶인 제한된 미리보기로 보고·이벤트를 수동 정리한다."""
from __future__ import annotations

import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict

from . import auth, config
from .db import Database


class CleanupConfirmation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_id: UUID


@dataclass
class CleanupPlan:
    principal: str
    cutoff: str
    max_id: int
    keep_days: int
    expires: float
    result: dict | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HistoryCleanup:
    def __init__(self) -> None:
        self.plans: OrderedDict[str, CleanupPlan] = OrderedDict()

    def _principal(self, authorization: str | None) -> str:
        auth.validate_admin(authorization)
        value = authorization if config.REQUIRE_ADMIN_AUTH else 'local-dev'
        return hashlib.sha256((value or '').encode()).hexdigest()

    def _prune(self) -> None:
        for key in list(self.plans):
            if self.plans[key].expires <= monotonic():
                del self.plans[key]

    def preview(self, store: Database, keep_days: int, authorization: str | None) -> dict:
        principal = self._principal(authorization)
        if isinstance(keep_days, bool) or not isinstance(keep_days, int) or not 1 <= keep_days <= 3650:
            raise HTTPException(422, detail={'error_code': 'INVALID_PAYLOAD', 'message': '보관 일수는 1~3650일의 정수가 필요합니다.'})
        self._prune()
        cutoff = (utcnow() - timedelta(days=keep_days)).isoformat()
        counts = store.preview_message_cleanup(cutoff)
        plan_id = str(uuid4())
        while len(self.plans) >= 100:
            self.plans.popitem(last=False)
        self.plans[plan_id] = CleanupPlan(principal, cutoff, counts['max_id'], keep_days, monotonic() + 120)
        total = counts['reports'] + counts['events']
        return {'preview_id': plan_id, 'keep_days': keep_days, 'cutoff': cutoff, 'expires_in_sec': 120,
                'delete_reports': counts['reports'], 'delete_events': counts['events'], 'delete_total': total,
                'remaining_messages': counts['total'] - total}

    def confirm(self, store: Database, preview_id: str, authorization: str | None) -> dict:
        principal = self._principal(authorization)
        self._prune()
        plan = self.plans.get(preview_id)
        if plan is None or plan.principal != principal:
            raise HTTPException(409, detail={'error_code': 'INVALID_PAYLOAD',
                'message': '삭제 미리보기가 만료되었거나 현재 로그인과 다릅니다. 대상을 다시 확인하세요.'})
        if plan.result is None:
            result = store.cleanup_old_messages(plan.cutoff, plan.max_id)
            plan.result = {**result, 'keep_days': plan.keep_days, 'cutoff': plan.cutoff}
        return plan.result
