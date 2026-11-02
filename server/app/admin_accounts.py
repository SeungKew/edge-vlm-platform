"""E-28: 기존 소유자 범위를 공유하는 추가 관리자 자격증명."""
from __future__ import annotations

import hashlib
import secrets
import unicodedata

from . import config
from .db import Database, _lock


# 비용/형식은 서버가 고정한다. DB 값으로 임의의 해시 비용을 지정하지 않는다.
_SCRYPT_N = 16384
_DUMMY_SALT = bytes(16)


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=_SCRYPT_N, r=8, p=1, dklen=32)


def _validate(username: str, password: str) -> None:
    if (not 1 <= len(username) <= 64 or username != username.strip()
            or any(unicodedata.category(char).startswith('C') for char in username)):
        raise ValueError('계정명은 앞뒤 공백과 제어문자 없는 1~64자로 입력하세요.')
    if username == config.ADMIN_USERNAME:
        raise ValueError('환경변수 관리자와 같은 계정명은 사용할 수 없습니다.')
    if not 1 <= len(password) <= 1024:
        raise ValueError('비밀번호는 1~1024자로 입력하세요.')


def _hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    return 'scrypt$' + salt.hex() + '$' + _derive(password, salt).hex()


def create_account(store: Database, username: str, password: str) -> None:
    _validate(username, password)
    encoded = _hash(password)
    with _lock, store.conn:
        # 중복은 기존 비밀번호를 덮어쓰지 않는다.
        if store.conn.execute('SELECT 1 FROM admin_accounts WHERE username=?', (username,)).fetchone():
            raise ValueError('이미 등록된 계정명입니다.')
        store.conn.execute('INSERT INTO admin_accounts(username,password_hash) VALUES (?,?)', (username, encoded))


def reset_password(store: Database, username: str, password: str) -> None:
    _validate(username, password)
    encoded = _hash(password)
    with _lock, store.conn:
        result = store.conn.execute('UPDATE admin_accounts SET password_hash=? WHERE username=?', (encoded, username))
        if result.rowcount != 1:
            raise ValueError('등록되지 않은 계정명입니다.')


def verify_account(store: Database, username: str, password: str) -> bool:
    if not 1 <= len(password) <= 1024 or not 1 <= len(username) <= 64:
        return False
    with _lock:
        row = store.conn.execute('SELECT password_hash FROM admin_accounts WHERE username=?', (username,)).fetchone()
    # 미등록 이름도 같은 해시 비용을 사용한다.
    salt, expected = _DUMMY_SALT, bytes(32)
    valid = False
    if row is not None:
        try:
            scheme, salt_hex, digest_hex = row['password_hash'].split('$')
            salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
            valid = scheme == 'scrypt' and len(salt) == 16 and len(expected) == 32
        except (ValueError, TypeError):
            pass
    if not valid:
        salt, expected = _DUMMY_SALT, bytes(32)
    matches = secrets.compare_digest(_derive(password, salt), expected)
    return valid and matches
