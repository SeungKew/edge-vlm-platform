"""M1 server settings (env-driven). SRV-006: admin auth on by default."""
from __future__ import annotations

import os

from .llm_config import DEFAULT_CONFIG_PATH, load_llm_settings, load_server_settings
from .runtime_settings import DEFAULT_RUNTIME_PATH, load_runtime_settings, render_prompt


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

# E-21: startup snapshot; file/validation errors are fatal rather than silently ignored.
RUNTIME_CONFIG_PATH = os.getenv("EDGE_VLM_RUNTIME_CONFIG_PATH", str(DEFAULT_RUNTIME_PATH))
_runtime = load_runtime_settings(RUNTIME_CONFIG_PATH)
PROMPTS = _runtime.prompts
PROMPT_HASHES = _runtime.hashes
_policy = _runtime.settings
MONITOR_DEFAULT_CONFIRMATIONS = _policy.monitoring.defaults.confirmations
MONITOR_DEFAULT_COOLDOWN_SEC = _policy.monitoring.defaults.cooldown_seconds
MONITOR_MAX_CONCURRENT = _policy.scheduler.max_concurrent_total
MONITOR_QUERY_TIMEOUT_SEC = max(1, min(120, _int("EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC", _policy.scheduler.query_timeout_seconds)))
SMS_MAX_PER_HOUR = _policy.sms.max_per_device_per_hour
SMS_MAX_PER_DAY = _policy.sms.max_per_device_per_day
SMS_DEVICE_SELECTION = _policy.sms.device_selection

# Legacy explicit environment values still override the JSON defaults.
MONITOR_MIN_INTERVAL_SEC = max(1, _int("EDGE_VLM_MONITOR_MIN_INTERVAL_SEC", _policy.monitoring.limits.min_interval_seconds))
MONITOR_MAX_INTERVAL_SEC = max(MONITOR_MIN_INTERVAL_SEC, _int("EDGE_VLM_MONITOR_MAX_INTERVAL_SEC", _policy.monitoring.limits.max_interval_seconds))
MONITOR_MAX_DURATION_SEC = max(1, _int("EDGE_VLM_MONITOR_MAX_DURATION_SEC", _policy.monitoring.limits.max_duration_seconds))
MONITOR_DEFAULT_DURATION_SEC = max(1, _int("EDGE_VLM_MONITOR_DEFAULT_DURATION_SEC", _policy.monitoring.defaults.duration_seconds))

# E-09/E-10/E-11: bounded Agent requests; env is read once at startup.
AGENT_MAX_ITERATIONS = max(1, min(32, _int("EDGE_VLM_AGENT_MAX_ITERATIONS", _policy.agent.max_iterations)))
AGENT_MAX_TOOL_CALLS = max(1, min(64, _int("EDGE_VLM_AGENT_MAX_TOOL_CALLS", _policy.agent.max_tool_calls)))
AGENT_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_TIMEOUT_SEC", _policy.agent.timeout_seconds))
AGENT_LLM_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_LLM_TIMEOUT_SEC", _policy.agent.llm_timeout_seconds))
AGENT_TOOL_TIMEOUT_SEC = max(1, _int("EDGE_VLM_AGENT_TOOL_TIMEOUT_SEC", _policy.agent.tool_timeout_seconds))
AGENT_VISUAL_TIMEOUT_SEC = max(1, min(120, _int("EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC", _policy.agent.visual_timeout_seconds)))
AGENT_MAX_VISUAL_CALLS = max(1, min(32, _int("EDGE_VLM_AGENT_MAX_VISUAL_CALLS", _policy.agent.max_visual_calls)))


def prompt_text(role: str, **values: str) -> str:
    return render_prompt(role, PROMPTS[role], **values)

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
