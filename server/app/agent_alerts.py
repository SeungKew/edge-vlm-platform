"""E-35 alert-history request grammar; quoted panel names are targets, not instructions."""
from __future__ import annotations

import re

from .agent_language import QUOTES

_PANEL_NAME = r'(?:최근\s*)?감시\s*알림(?:\s*(?:내역|이력|기록|목록))?'
_ALL = r'(?:모든|전체|모두|전부|다)'
_DELETE_ACTION = (r'(?:(?:삭제|제거)(?:\s*(?:해|헤)(?:\s*(?:줘|주세요|줄래|주실래))?)?'
                  r'|(?:지워|없애)(?:\s*(?:줘|주세요|줄래|주실래))?)')


def alert_instruction_text(prompt: str) -> str:
    """Preserve only quoted panel labels, never quoted commands or SMS content."""
    def panel(match: re.Match[str]) -> str:
        label = next((group for group in match.groups() if group is not None), '')
        return label.strip() if re.fullmatch(_PANEL_NAME, label.strip()) else ' '

    command = QUOTES.sub(panel, prompt)
    command = re.sub(r'`([^`\n]*)`', panel, command)
    return command.strip()


def is_all_alert_delete(command: str) -> bool:
    """Check target, explicit whole scope and action independently of particles/endings."""
    target = (r'(?:(?:최근|' + _ALL + r')\s*)*감시\s*알림(?:들)?(?:을|를|은|는|의)?'
              r'(?:\s*(?:에|에서)\s*(?:있는|표시된|나오는))?'
              r'(?:\s*(?:' + _ALL + r'|내역|이력|기록|목록|항목|리스트)(?:들)?(?:을|를|은|는)?)*')
    # Only scope/list words may connect the target and action. Filters and other
    # operations must not silently become a request to delete every alert.
    return bool(re.fullmatch(target + r'\s*(?:좀\s*)?' + _DELETE_ACTION + r'\s*[.!?。]?', command)
                and re.search(_ALL, command))
