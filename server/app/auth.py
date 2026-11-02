"""SRV-006/E-28: env 및 DB 관리자 로그인, 공통 권한과 메모리 토큰."""
from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from . import config
from .db import Database
from .admin_accounts import verify_account

_tokens: set[str] = set()


def login(username: str, password: str, store: Database | None = None) -> str:
    # env 이름이 충돌하면 DB 비밀번호로 우회할 수 없다.
    if secrets.compare_digest(username.encode(), config.ADMIN_USERNAME.encode()):
        valid = secrets.compare_digest(password.encode(), config.ADMIN_PASSWORD.encode())
    else:
        valid = store is not None and verify_account(store, username, password)
    if not valid:
        raise HTTPException(status_code=401, detail={"error_code": "UNAUTHORIZED", "message": "Invalid credentials"})
    tok = secrets.token_urlsafe(32)
    _tokens.add(tok)
    return tok


def logout(authorization: str | None) -> None:
    if authorization and authorization.startswith("Bearer "):
        _tokens.discard(authorization[7:])


async def require_admin(authorization: str | None = Header(default=None)) -> None:
    validate_admin(authorization)


def validate_admin(authorization: str | None) -> None:
    """REST/도구 공통 인증. 모든 관리자 계정은 같은 접근 범위를 사용한다."""
    if not config.REQUIRE_ADMIN_AUTH:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail={"error_code": "UNAUTHORIZED", "message": "Admin auth required"})
    if authorization[7:] not in _tokens:
        raise HTTPException(status_code=403, detail={"error_code": "FORBIDDEN", "message": "Invalid admin token"})
