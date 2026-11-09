"""E-29: 세부 기간이 없는 오늘/어제 조회의 로컬 달력 경계."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone


# 일반 기간 해석은 모델에 남긴다. 이 보정은 명확한 하루 조회에만 적용한다.
_OTHER_PERIOD = re.compile(
    r'내일|모레|그제|전날|다음\s*날|지난|최근|이전|이후|부터|까지|동안|'
    r'오전|오후|새벽|아침|점심|저녁|밤|정오|자정|현재|지금|실시간|시간|'
    r'\d+\s*(?:시|분|초|일|월|년|주)|\d{1,2}:\d{2}|\d{4}[-/.]\d|'
    r'(?:한|두|세|네|반)\s*(?:시간|분|초|달|주)|한낮')

_RECENT_SUMMARY = re.compile(
    r'(?:(?P<recent>최근|지난)\s*)?(?P<amount>[1-9][0-9]{0,3}|한|두|세|네|반)\s*'
    r'(?P<unit>시간|분|초)\s*(?:동안|간)?\s*'
    r'(?P<past>(?:(?:(?:일어난|있었던|발생한)\s*)?(?:일|내역|기록|사건|상황|변화))(?:을|를)?)?\s*'
    r'(?:(?:간단히|짧게)\s*)?(?:요약|정리)\s*해\s*(?:줘(?:요)?|주세요|줄래(?:요)?)\s*[.!?]?')


def explicit_recent_summary(prompt: str, now: datetime) -> tuple[str, str] | None:
    """Only a complete, positive elapsed-period history summary; other language stays with the model."""
    match = _RECENT_SUMMARY.fullmatch(prompt.strip())
    if match is None or not (match['recent'] or match['past']):
        return None
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('시간대가 있는 기준 시각이 필요합니다.')
    amounts = {'한': 1, '두': 2, '세': 3, '네': 4, '반': 0.5}
    amount = amounts[match['amount']] if match['amount'] in amounts else int(match['amount'])
    seconds = int(amount * {'시간': 3600, '분': 60, '초': 1}[match['unit']])
    if seconds < 1 or seconds > 31 * 86400:
        return None
    start = (now.astimezone(timezone.utc) - timedelta(seconds=seconds)).astimezone(now.tzinfo)
    return start.isoformat(), now.isoformat()


def explicit_calendar_day(prompt: str, now: datetime) -> tuple[str, str] | None:
    """호스트 시간대 대신 호출자가 전달한 요청 시간대의 자정을 사용한다."""
    text = re.sub(r'''["“][^"”]*["”]|['‘][^'’]*['’]''', ' ', prompt)
    days = set(re.findall(r'오늘(?!날)|어제', text))
    if len(days) != 1 or _OTHER_PERIOD.search(text):
        return None
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('시간대가 있는 기준 시각이 필요합니다.')
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if days == {'어제'}:
        start -= timedelta(days=1)
    return start.isoformat(), (start + timedelta(days=1)).isoformat()
