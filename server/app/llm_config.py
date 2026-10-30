"""Validated JSON configuration sections; secrets are environment references only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.json"


class LlmSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    api_type: Literal["openai_compatible"] = "openai_compatible"
    base_url: str = Field(min_length=1)
    model: str = Field(min_length=1, max_length=200)
    api_key_env: str = Field(default="LOCAL_LLM_API_KEY", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    timeout_sec: int = Field(default=300, gt=0)
    max_tokens: int = Field(default=4096, gt=0)
    period_max_tokens: int = Field(default=512, gt=0)
    max_context_bytes: int = Field(default=96000, gt=0)
    json_mode: bool = True
    extra_body: dict = Field(default_factory=dict)

    @field_validator("base_url")
    @classmethod
    def local_endpoint(cls, value: str) -> str:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        _ = parsed.port  # also rejects malformed port numbers
        if (parsed.scheme not in ("http", "https") or not host
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or host == "openai.com" or host.endswith(".openai.com")):
            raise ValueError("A local OpenAI-compatible endpoint is required")
        return value

    @field_validator("extra_body")
    @classmethod
    def no_reserved_overrides(cls, value: dict) -> dict:
        if value.keys() & {"model", "messages", "stream", "max_tokens", "response_format", "api_key",
                           "tools", "tool_choice", "parallel_tool_calls"}:
            raise ValueError("Server options must not override core request fields")
        return value


class ProjectSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    server: dict = Field(default_factory=dict)
    llm: LlmSettings


def load_llm_settings(path: str | Path = DEFAULT_CONFIG_PATH) -> LlmSettings:
    return ProjectSettings.model_validate(json.loads(Path(path).read_text(encoding="utf-8"))).llm


class ServerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    heartbeat_interval_sec: int = Field(default=30, gt=0)


def load_server_settings(path: str | Path = DEFAULT_CONFIG_PATH) -> ServerSettings:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return ServerSettings.model_validate(data.get("server", {}))
