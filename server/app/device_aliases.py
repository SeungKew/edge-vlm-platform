"""Registered phone-number aliases shared by Agent target resolvers."""
from __future__ import annotations

import re

_KIND = r'(?:스마트폰|현장|장치|기기|폰)'
_NUMBER = r'[1-9][0-9]{0,3}'
NUMBERED_ALIAS = re.compile(
    rf'(?<![A-Za-z0-9_가-힣])(?:({_NUMBER})\s*번\s*{_KIND}|{_KIND}\s*({_NUMBER})(?:\s*번)?)(?![A-Za-z0-9_])')


def numbered_devices(prompt: str, devices: list[dict]) -> set[str]:
    numbers = {match[1] or match[2] for match in NUMBERED_ALIAS.finditer(prompt)}
    return {row['device_id'] for row in devices for number in numbers
            if re.fullmatch('phone0*' + number, row['device_id'])}


def is_numbered_alias(text: str) -> bool:
    return NUMBERED_ALIAS.fullmatch(text.strip()) is not None


def has_device_reference(text: str) -> bool:
    return bool(NUMBERED_ALIAS.search(text) or re.search(r'\bphone[A-Za-z0-9_-]+', text))


def numbered_labels(device_id: str) -> set[str]:
    match = re.fullmatch(r'phone0*([1-9][0-9]{0,3})', device_id)
    if match is None:
        return set()
    number = match[1]
    return {label for kind in ('현장', '장치', '기기', '스마트폰', '폰')
            for label in (f'{number} 번 {kind}', f'{kind} {number}번', f'{kind} {number}')}
