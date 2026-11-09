"""E-21 validated operational policy and cached, role-specific prompt files."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RUNTIME_PATH = ROOT / "runtime-config.json"
PROMPT_VARIABLES = {"agent_system": {"now", "timezone"}, "period_parser": {"now", "timezone"},
                    "history_analysis": set(), "monitor_evaluator": set(), "agent_request": set()}


class SettingsModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MonitorDefaults(SettingsModel):
    duration_seconds: int = Field(default=86400, ge=1)
    confirmations: int = Field(default=2, ge=1, le=100)
    cooldown_seconds: int = Field(default=300, ge=0, le=86400)


class MonitorLimits(SettingsModel):
    min_interval_seconds: int = Field(default=30, ge=1)
    max_interval_seconds: int = Field(default=3600, ge=1)
    max_duration_seconds: int = Field(default=86400, ge=1)

    @model_validator(mode="after")
    def ordered(self) -> MonitorLimits:
        if self.min_interval_seconds > self.max_interval_seconds:
            raise ValueError("Minimum interval exceeds maximum")
        return self


class MonitoringSettings(SettingsModel):
    defaults: MonitorDefaults = Field(default_factory=MonitorDefaults)
    limits: MonitorLimits = Field(default_factory=MonitorLimits)


class SchedulerSettings(SettingsModel):
    max_concurrent_per_device: int = Field(default=1, ge=1, le=1)
    max_concurrent_total: int = Field(default=4, ge=1, le=64)
    query_timeout_seconds: int = Field(default=60, ge=1, le=120)


class AgentSettings(SettingsModel):
    max_iterations: int = Field(default=6, ge=1, le=32)
    max_tool_calls: int = Field(default=12, ge=1, le=64)
    timeout_seconds: int = Field(default=120, ge=1)
    llm_timeout_seconds: int = Field(default=60, ge=1)
    tool_timeout_seconds: int = Field(default=5, ge=1)
    visual_timeout_seconds: int = Field(default=60, ge=1, le=120)
    max_visual_calls: int = Field(default=2, ge=1, le=32)


class SmsSettings(SettingsModel):
    max_per_device_per_hour: int = Field(default=5, ge=1)
    max_per_device_per_day: int = Field(default=20, ge=1)
    device_selection: Literal["name_then_id", "device_id"] = "name_then_id"

    @model_validator(mode="after")
    def ordered(self) -> SmsSettings:
        if self.max_per_device_per_hour > self.max_per_device_per_day:
            raise ValueError("Hourly limit exceeds daily limit")
        return self


class PromptPaths(SettingsModel):
    agent_request: str = Field(default=str(ROOT / "prompts/agent_request.md"), min_length=1)
    agent_system: str = Field(default=str(ROOT / "prompts/agent_system.md"), min_length=1)
    history_analysis: str = Field(default=str(ROOT / "prompts/history_analysis.md"), min_length=1)
    period_parser: str = Field(default=str(ROOT / "prompts/period_parser.md"), min_length=1)
    monitor_evaluator: str = Field(default=str(ROOT / "prompts/monitor_evaluator.md"), min_length=1)


class RuntimeSettings(SettingsModel):
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    scheduler: SchedulerSettings = Field(default_factory=SchedulerSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    sms: SmsSettings = Field(default_factory=SmsSettings)
    prompts: PromptPaths = Field(default_factory=PromptPaths)


@dataclass(frozen=True)
class RuntimeBundle:
    settings: RuntimeSettings
    prompts: dict[str, str]
    hashes: dict[str, str]


def render_prompt(role: str, text: str, **values: str) -> str:
    """Only server-supplied named placeholders; JSON braces are never formatted."""
    expected = PROMPT_VARIABLES[role]
    found = set(re.findall(r"\{\{(.*?)\}\}", text, re.S))
    remaining = re.sub(r"\{\{.*?\}\}", "", text, flags=re.S)
    if found != expected or set(values) != expected or "{{" in remaining:
        raise ValueError("Invalid prompt template variables")
    return re.sub(r"\{\{(.*?)\}\}", lambda match: values[match[1]], text)


def load_runtime_settings(path: str | Path = DEFAULT_RUNTIME_PATH) -> RuntimeBundle:
    """Read once at startup. Errors never echo settings, prompt contents or secrets."""
    try:
        file = Path(path).resolve()
        settings = RuntimeSettings.model_validate(json.loads(file.read_text(encoding="utf-8")))
        prompts: dict[str, str] = {}
        hashes: dict[str, str] = {}
        for role, value in settings.prompts.model_dump().items():
            prompt_path = Path(value)
            if not prompt_path.is_absolute():
                prompt_path = file.parent / prompt_path
            if prompt_path.stat().st_size > 65536:
                raise ValueError("Prompt file too large")
            text = prompt_path.read_text(encoding="utf-8").strip()
            if not text:
                raise ValueError("Empty prompt")
            render_prompt(role, text, **{variable: "validation" for variable in PROMPT_VARIABLES[role]})
            prompts[role] = text
            hashes[role] = hashlib.sha256(text.encode("utf-8")).hexdigest()
        return RuntimeBundle(settings, prompts, hashes)
    except (OSError, UnicodeError, ValueError, TypeError):
        raise ValueError("Invalid runtime configuration or prompt files; check JSON types, limits, paths and template variables.") from None
