"""M1 server settings (env-driven). SRV-006: admin auth on by default."""
from __future__ import annotations

import os

from .llm_config import DEFAULT_CONFIG_PATH, load_llm_settings, load_server_settings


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

# J1: import-time policy; invalid environment values use safe defaults.
MONITOR_MIN_INTERVAL_SEC = max(1, _int("EDGE_VLM_MONITOR_MIN_INTERVAL_SEC", 30))
MONITOR_MAX_INTERVAL_SEC = max(MONITOR_MIN_INTERVAL_SEC, _int("EDGE_VLM_MONITOR_MAX_INTERVAL_SEC", 3600))
MONITOR_MAX_DURATION_SEC = max(1, _int("EDGE_VLM_MONITOR_MAX_DURATION_SEC", 86400))

# E-09/E-10/E-11: bounded Agent requests; env is read once at startup.
AGENT_MAX_ITERATIONS = max(1, min(32, _int("EDGE_VLM_AGENT_MAX_ITERATIONS", 6)))
AGENT_MAX_TOOL_CALLS = max(1, min(64, _int("EDGE_VLM_AGENT_MAX_TOOL_CALLS", 12)))
AGENT_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_TIMEOUT_SEC", 120))
AGENT_LLM_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_LLM_TIMEOUT_SEC", 60))
AGENT_TOOL_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_TOOL_TIMEOUT_SEC", 5))
AGENT_VISUAL_TIMEOUT_SEC = max(1, min(120, _int("EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC", 60)))
AGENT_MAX_VISUAL_CALLS = max(1, min(32, _int("EDGE_VLM_AGENT_MAX_VISUAL_CALLS", 2)))

# E-06: JSON contains connection settings and a key reference, never the key itself.
LLM_CONFIG_PATH = os.getenv("EDGE_VLM_CONFIG_PATH", str(DEFAULT_CONFIG_PATH))
try:
    HEARTBEAT_INTERVAL_SEC = load_server_settings(LLM_CONFIG_PATH).heartbeat_interval_sec
except (OSError, ValueError):
    HEARTBEAT_INTERVAL_SEC = 30  # protocol default for missing/invalid settings

try:
    _llm = load_llm_settings(LLM_CONFIG_PATH)
    LOCAL_LLM_CONFIG_ERROR = False
except (OSError, ValueError):
    # Keep device/server features available. Analysis returns a sanitized 503.
    _llm = None
    LOCAL_LLM_CONFIG_ERROR = True

LOCAL_LLM_BASE_URL = os.getenv("LOCAL_LLM_BASE_URL", _llm.base_url if _llm else "")
LOCAL_LLM_MODEL = _llm.model if _llm else ""
LOCAL_LLM_API_KEY = os.getenv(_llm.api_key_env, "") if _llm else ""
LOCAL_LLM_TIMEOUT_SEC = max(1, _int("LOCAL_LLM_TIMEOUT_SEC", _llm.timeout_sec if _llm else 300))
LOCAL_LLM_MAX_TOKENS = _llm.max_tokens if _llm else 4096
LOCAL_LLM_PERIOD_MAX_TOKENS = _llm.period_max_tokens if _llm else 512
LOCAL_LLM_MAX_CONTEXT_BYTES = _llm.max_context_bytes if _llm else 96000
LOCAL_LLM_JSON_MODE = _llm.json_mode if _llm else True
LOCAL_LLM_EXTRA_BODY = _llm.extra_body if _llm else {}
