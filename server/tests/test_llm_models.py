"""Validate model discovery with the installed SDK and synthetic HTTP responses."""
from __future__ import annotations

import json

import httpx
import pytest
from openai import AsyncOpenAI, AuthenticationError

from server.app import analysis, config


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type", ["application/json", "text/plain", None])
@pytest.mark.parametrize("ids,expected", [
    (["Qwen3.6-35B"], True), (["other-model", "Qwen3.6-35B"], True),
    (["Qwen3.6-35B-Q4_K_M.gguf"], False), ([], False),
])
async def test_model_discovery_exact_id(
    monkeypatch: pytest.MonkeyPatch, content_type: str | None, ids: list[str], expected: bool,
) -> None:
    monkeypatch.setattr(config, "LOCAL_LLM_MODEL", "Qwen3.6-35B")

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        assert request.headers["authorization"] == "Bearer synthetic-key"
        return httpx.Response(200, content=json.dumps({"data": [{"id": id_} for id_ in ids]}),
                              headers={"content-type": content_type} if content_type else {})

    async with AsyncOpenAI(api_key="synthetic-key", base_url="http://local.test/v1", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))) as client:
        assert await analysis.model_available(client) is expected


@pytest.mark.asyncio
async def test_model_discovery_preserves_auth_failure() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "private-upstream-secret"}})

    async with AsyncOpenAI(api_key="synthetic-key", base_url="http://local.test/v1", max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle))) as client:
        with pytest.raises(AuthenticationError):
            await analysis.model_available(client)
