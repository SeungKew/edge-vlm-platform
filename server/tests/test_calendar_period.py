"""E-29: 로컬 자정·DST와 세부 기간 보존."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from server.app.calendar_period import explicit_calendar_day


@pytest.mark.parametrize('instant,day', [('2026-11-01T14:59:59+00:00', '2026-11-01'), ('2026-11-01T15:00:00+00:00', '2026-11-02')])
def test_seoul_day_rolls_over_at_utc_15(instant: str, day: str) -> None:
    now = datetime.fromisoformat(instant).astimezone(ZoneInfo('Asia/Seoul'))
    assert explicit_calendar_day('오늘 특이사항 50자 내로 요약해', now)[0] == day + 'T00:00:00+09:00'


def test_yesterday_and_dst_calendar_boundaries() -> None:
    now = datetime(2026, 11, 2, 12, tzinfo=ZoneInfo('America/New_York'))
    start, end = explicit_calendar_day('어제 경보 요약해', now)
    assert start == '2026-11-01T00:00:00-04:00'
    assert end == '2026-11-02T00:00:00-05:00'
    assert (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() == 25 * 3600


@pytest.mark.parametrize('prompt', [
    '어제 오후 3~6시 변화', '오늘부터 이틀간', '어제와 오늘 비교', '최근 24시간 요약',
    '오늘 오전 요약', '오늘 09:00 이후', '오늘 30분간', '오늘 3시간 기록',
    '"오늘"이라는 문구가 있는 기록', '오늘 2026-11-01 기록과 비교', '기간 없이 요약',
    '오늘날 감시 기술을 설명해줘', '오늘 자정까지',
])
def test_specific_or_ambiguous_period_is_not_rewritten(prompt: str) -> None:
    assert explicit_calendar_day(prompt, datetime(2026, 11, 2, tzinfo=timezone.utc)) is None


def test_naive_clock_is_rejected() -> None:
    with pytest.raises(ValueError):
        explicit_calendar_day('오늘 요약', datetime(2026, 11, 2))
