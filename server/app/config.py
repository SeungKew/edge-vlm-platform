"""M1 server settings (env-driven). SRV-006: admin auth on by default."""
from __future__ import annotations

import os


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


DB_PATH = os.getenv("EDGE_VLM_DB_PATH", "./data/edge_vlm.db")
ADMIN_USERNAME = os.getenv("EDGE_VLM_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("EDGE_VLM_ADMIN_PASSWORD", "change-me")
REQUIRE_ADMIN_AUTH = os.getenv("EDGE_VLM_REQUIRE_ADMIN_AUTH", "true").lower() not in (
    "0",
    "false",
    "no",
)
HELLO_TIMEOUT_SEC = _int("EDGE_VLM_HELLO_TIMEOUT_SEC", 5)
QUERY_TIMEOUT_DEFAULT_SEC = _int("EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC", 60)
MAX_MESSAGE_BYTES = _int("EDGE_VLM_MAX_MESSAGE_BYTES", 65536)
HEARTBEAT_INTERVAL_SEC = 30
