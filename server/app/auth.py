"""Admin auth (SRV-006 M1 minimum): single admin user -> in-memory bearer tokens."""
from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from . import config

_tokens: set[str] = set()


def login(username: str, password: str) -> str:
    if not (
        secrets.compare_digest(username, config.ADMIN_USERNAME)
        and secrets.compare_digest(password, config.ADMIN_PASSWORD)
    ):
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
    """Shared REST/internal-tool guard; single admin has access to all devices."""
    if not config.REQUIRE_ADMIN_AUTH:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail={"error_code": "UNAUTHORIZED", "message": "Admin auth required"})
    if authorization[7:] not in _tokens:
        raise HTTPException(status_code=403, detail={"error_code": "FORBIDDEN", "message": "Invalid admin token"})
