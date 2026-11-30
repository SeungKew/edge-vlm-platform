"""E-06: JSON configuration, secret references and safe configuration errors."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest


def load_config_module() -> ModuleType:
    from server.app import config
    spec = importlib.util.spec_from_file_location("server.app._isolated_config", config.__file__)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_settings(tmp_path: Path, **changes: object) -> Path:
    settings = {"api_type": "openai_compatible", "base_url": "http://localhost:9010/v1",
        "model": "another-local-model", "api_key_env": "TEST_LLM_KEY", "timeout_sec": 120,
        "max_tokens": 2048, "period_max_tokens": 256, "max_context_bytes": 48000,
        "json_mode": False, "extra_body": {}}
    settings.update(changes)
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"llm": settings}), encoding="utf-8")
    return path


def test_load_alternative_model_and_key_reference(tmp_path, monkeypatch) -> None:
    path = write_settings(tmp_path)
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    monkeypatch.setenv("TEST_LLM_KEY", "synthetic-secret")
    monkeypatch.delenv("LOCAL_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LOCAL_LLM_TIMEOUT_SEC", raising=False)
    module = load_config_module()
    assert not module.LOCAL_LLM_CONFIG_ERROR
    assert module.LOCAL_LLM_BASE_URL == "http://localhost:9010/v1"
    assert module.LOCAL_LLM_MODEL == "another-local-model"
    assert module.LOCAL_LLM_API_KEY == "synthetic-secret"
    assert module.LOCAL_LLM_TIMEOUT_SEC == 120
    assert module.LOCAL_LLM_MAX_TOKENS == 2048
    assert module.LOCAL_LLM_PERIOD_MAX_TOKENS == 256
    assert module.LOCAL_LLM_MAX_CONTEXT_BYTES == 48000
    assert module.LOCAL_LLM_JSON_MODE is False
    assert module.LOCAL_LLM_EXTRA_BODY == {}


def test_default_config_is_independent_of_cwd(tmp_path, monkeypatch) -> None:
    expected = json.loads((Path(__file__).resolve().parents[2] / "config.json").read_text(encoding="utf-8"))["llm"]
    write_settings(tmp_path).rename(tmp_path / "config.json")
    monkeypatch.delenv("EDGE_VLM_CONFIG_PATH", raising=False)
    monkeypatch.chdir(tmp_path)
    module = load_config_module()
    assert not module.LOCAL_LLM_CONFIG_ERROR
    assert module.LOCAL_LLM_MODEL == expected["model"]


def test_legacy_environment_overrides(tmp_path, monkeypatch) -> None:
    path = write_settings(tmp_path)
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    monkeypatch.setenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:9020/v1")
    monkeypatch.setenv("LOCAL_LLM_TIMEOUT_SEC", "60")
    module = load_config_module()
    assert module.LOCAL_LLM_BASE_URL == "http://127.0.0.1:9020/v1"
    assert module.LOCAL_LLM_TIMEOUT_SEC == 60


@pytest.mark.parametrize("changes", [{"model": ""}, {"timeout_sec": 0}, {"timeout_sec": True},
    {"timeout_sec": "120"}, {"max_tokens": -1}, {"json_mode": "false"},
    {"api_type": "unsupported"}, {"base_url": "https://api.openai.com/v1"},
    {"api_key": "never-serialize-secrets"}, {"extra_body": {"model": "hidden-override"}}])
def test_invalid_json_settings_fail_safely(tmp_path, monkeypatch, changes) -> None:
    path = write_settings(tmp_path, **changes)
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    module = load_config_module()
    assert module.LOCAL_LLM_CONFIG_ERROR


@pytest.mark.parametrize("contents", ["{broken", "[]", "{}", '{"llm":null}'])
def test_malformed_config_does_not_break_server_config(tmp_path, monkeypatch, contents) -> None:
    path = tmp_path / "bad.json"
    path.write_text(contents, encoding="utf-8")
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    module = load_config_module()
    assert module.LOCAL_LLM_CONFIG_ERROR
    assert module.DB_PATH


def test_missing_config_does_not_silently_use_default(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(tmp_path / "missing.json"))
    module = load_config_module()
    assert module.LOCAL_LLM_CONFIG_ERROR


def test_json_only_contains_key_reference(tmp_path, monkeypatch) -> None:
    path = write_settings(tmp_path)
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    monkeypatch.delenv("TEST_LLM_KEY", raising=False)
    module = load_config_module()
    assert module.LOCAL_LLM_API_KEY == ""
    assert "synthetic-secret" not in path.read_text()


@pytest.mark.parametrize("value,iterations,calls,seconds", [
    ("4", 4, 4, 4), ("bad", 6, 12, 120), ("0", 1, 1, 1), ("100", 32, 64, 100),
])
def test_agent_environment_bounds(monkeypatch, value: str, iterations: int, calls: int, seconds: int) -> None:
    for suffix in ("MAX_ITERATIONS", "MAX_TOOL_CALLS", "TIMEOUT_SEC", "LLM_TIMEOUT_SEC", "TOOL_TIMEOUT_SEC"):
        monkeypatch.setenv("EDGE_VLM_AGENT_" + suffix, value)
    module = load_config_module()
    assert module.AGENT_MAX_ITERATIONS == iterations
    assert module.AGENT_MAX_TOOL_CALLS == calls
    assert module.AGENT_TIMEOUT_SEC == seconds
    assert module.AGENT_LLM_TIMEOUT_SEC == (60 if value == "bad" else seconds)
    assert module.AGENT_TOOL_TIMEOUT_SEC == (5 if value == "bad" else seconds)


@pytest.mark.parametrize("field", ["tools", "tool_choice", "parallel_tool_calls"])
def test_extra_body_cannot_override_agent_controls(tmp_path, monkeypatch, field: str) -> None:
    path = write_settings(tmp_path, extra_body={field: "model-controlled"})
    monkeypatch.setenv("EDGE_VLM_CONFIG_PATH", str(path))
    assert load_config_module().LOCAL_LLM_CONFIG_ERROR


@pytest.mark.parametrize("value,seconds,calls", [("bad", 60, 2), ("0", 1, 1), ("200", 120, 32), ("3", 3, 3)])
def test_visual_environment_bounds(monkeypatch, value: str, seconds: int, calls: int) -> None:
    monkeypatch.setenv("EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC", value)
    monkeypatch.setenv("EDGE_VLM_AGENT_MAX_VISUAL_CALLS", value)
    module = load_config_module()
    assert module.AGENT_VISUAL_TIMEOUT_SEC == seconds
    assert module.AGENT_MAX_VISUAL_CALLS == calls
