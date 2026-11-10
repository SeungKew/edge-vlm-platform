"""사용자 표시용 시간 변환. 원본/저장/전송 시각은 수정하지 않는다."""
from __future__ import annotations

from datetime import datetime
import re
from zoneinfo import ZoneInfo


def format_local_time(value: object, timezone_name: str = 'Asia/Seoul') -> str:
    """Render an aware instant as a local clock without a zone suffix."""
    if not isinstance(value, str):
        return '미확인'
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            return '미확인'
        local = parsed.astimezone(ZoneInfo(timezone_name))
        return local.strftime('%Y-%m-%d %H:%M:%S')
    except (ValueError, OverflowError):
        return '미확인'


def localize_iso_text(text: str, timezone_name: str = 'Asia/Seoul') -> str:
    """Localize explicit ISO instants in display text, leaving ambiguous prose alone."""
    def replace(match: re.Match[str]) -> str:
        stamp = match['date'] + 'T' + match['clock'] + match['offset']
        value = format_local_time(stamp, timezone_name)
        return match.group() if value == '미확인' else value

    return re.sub(r'(?<![\w])(?P<date>\d{4}-\d{2}-\d{2})[T ]'
                  r'(?P<clock>\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)[ \t]*'
                  r'(?P<offset>Z|[+-]\d{2}:?\d{2})'
                  r'(?:[ \t]*\((?:UTC|GMT|[A-Za-z_+-]+(?:/[A-Za-z0-9_+.-]+)+)\))?'
                  r'(?![\w:+-])', replace, text, flags=re.ASCII)
