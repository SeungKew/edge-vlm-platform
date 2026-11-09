"""E-21 external policy and prompt files; isolated files and synthetic services."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from server.app.runtime_settings import load_runtime_settings, render_prompt


def write_runtime(tmp_path: Path, **changes: object) -> Path:
    path = tmp_path / "runtime.json"
    path.write_text(json.dumps(changes), encoding="utf-8")
    return path


def test_shipped_defaults_and_cwd_independence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    bundle = load_runtime_settings()
    assert bundle.settings.monitoring.defaults.confirmations == 2
    assert bundle.settings.monitoring.defaults.cooldown_seconds == 300
    assert bundle.settings.scheduler.max_concurrent_total == 4
    assert bundle.settings.sms.max_per_device_per_hour == 5
    assert set(bundle.prompts) == {"agent_system", "history_analysis", "period_parser", "monitor_evaluator", "agent_request"}
    assert all(len(value) == 64 for value in bundle.hashes.values())


def test_custom_prompt_relative_paths_render_and_restart_snapshot(tmp_path: Path) -> None:
    source = tmp_path / "agent.md"
    source.write_text('custom {{now}} / {{timezone}} / {"match":"true"}', encoding="utf-8")
    path = write_runtime(tmp_path, prompts={"agent_system": "agent.md"})
    bundle = load_runtime_settings(path)
    assert render_prompt("agent_system", bundle.prompts["agent_system"], now="TIME", timezone="SEOUL") == 'custom TIME / SEOUL / {"match":"true"}'
    original_hash = bundle.hashes["agent_system"]
    source.write_text("changed {{now}} {{timezone}}", encoding="utf-8")
    assert bundle.prompts["agent_system"].startswith("custom")
    assert load_runtime_settings(path).hashes["agent_system"] != original_hash


@pytest.mark.parametrize("data", [
    {"monitoring": {"defaults": {"confirmations": 0}}},
    {"monitoring": {"defaults": {"confirmations": True}}},
    {"monitoring": {"defaults": {"cooldown_seconds": "300"}}},
    {"monitoring": {"limits": {"min_interval_seconds": 90, "max_interval_seconds": 30}}},
    {"scheduler": {"query_timeout_seconds": 121}},
    {"scheduler": {"max_concurrent_per_device": 2}},
    {"sms": {"max_per_device_per_hour": 10, "max_per_device_per_day": 5}},
    {"sms": {"device_selection": "random"}},
    {"sms": {"disable_auth": True}},
    {"api_key": "never-print-this-secret"},
])
def test_invalid_policies_fail_without_values(tmp_path: Path, data: dict) -> None:
    with pytest.raises(ValueError) as exc:
        load_runtime_settings(write_runtime(tmp_path, **data))
    assert "never-print-this-secret" not in str(exc.value)


@pytest.mark.parametrize("content", ["", "  ", "unknown {{secret}}", "{{now}}", "{{now}} {{timezone}} {{broken", "x" * 65537])
def test_bad_prompt_rejected(tmp_path: Path, content: str) -> None:
    (tmp_path / "bad.md").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_runtime_settings(write_runtime(tmp_path, prompts={"agent_system": "bad.md"}))


def test_missing_and_invalid_files_fail(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_runtime_settings(tmp_path / "missing.json")
    path = tmp_path / "invalid.json"
    path.write_text("{invalid", encoding="utf-8")
    with pytest.raises(ValueError):
        load_runtime_settings(path)
    with pytest.raises(ValueError):
        load_runtime_settings(write_runtime(tmp_path, prompts={"history_analysis": "missing.md"}))
