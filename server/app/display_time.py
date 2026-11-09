"""사용자 표시용 시간 변환. 원본/저장/전송 시각은 수정하지 않는다."""
from __future__ import annotations

from datetime import datetime
import re
from zoneinfo import ZoneInfo


def format_local_time(value: object, timezone_name: str = 'Asia/Seoul') -> str:
    """Render an aware instant with its local offset; do not infer missing zones."""
    if not isinstance(value, str):
        return '미확인'
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            return '미확인'
        local = parsed.astimezone(ZoneInfo(timezone_name))
        return local.strftime('%Y-%m-%d %H:%M:%S %z') + f' ({timezone_name})'
    except (ValueError, OverflowError):
        return '미확인'


def localize_iso_text(text: str, timezone_name: str = 'Asia/Seoul') -> str:
    """Localize explicit ISO instants in display text, leaving ambiguous prose alone."""
    def replace(match: re.Match[str]) -> str:
        value = format_local_time(match.group(), timezone_name)
        return match.group() if value == '미확인' else value

    return re.sub(r'(?<![\w])\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?'
                  r'(?:Z|[+-]\d{2}:?\d{2})(?![\w:+-])', replace, text, flags=re.ASCII)
